# Lessons learned from the suspend/resume experiments

Private working notes, 27 November 2026, for future slides and writing.

We ran test applications in real VMs. Each VM used the Rust kata-agent, a
service that starts and controls containers inside the VM. The host-side test
runner saved memory and disk state, ended the original VM process, started a
new one and checked that the application could continue. Saving that state is
a **checkpoint**; loading it again is **restore**.

The tests did not use the Kata shim, the runtime component normally called by
Kubernetes, or send an OpenShell request. Read [the measurement
history](RESULTS.md#how-qemu-closed-the-first-response-gap) for the steps from
the small first prototype to the latest comparison.
[Method](METHOD.md#terms-used-in-this-study) explains the shared terms.

## 1. A two-second stall was a connection race

After QEMU restored a VM, the first management request to kata-agent often
waited two seconds without a reply. Retrying on a new connection answered
quickly. Extending the first deadline to five seconds did not solve it. That
made a lost connection more likely than simply slow RAM loading.

The connection uses **vsock**, a channel between host and guest that does not
need an IP network card. QEMU tells the guest to reset old vsock connections
after loading a snapshot. Guest-kernel event logs showed that the guest
sometimes handled this reset after a new connection had arrived. The reset
then closed the new connection too. This is a **race**: the result depends on
which event the guest processes first.

In the original cold test, 22 of 35 first requests hit the two-second
deadline. An experimental QEMU patch held new data until the tested Linux
guest returned the memory buffer used for the reset event. In that driver, the
return followed reset processing. Thirty warm and thirty cold QEMU restores
then answered the first request without retry.

The patch still needs isolation, cancellation and other-guest tests. Returning
that buffer is not a defined virtio guarantee that reset has finished. The
patch is a private experiment, not an upstream or supported fix.

**Lesson:** Record connection, request and reset events before blaming a long
restore time on RAM loading. Sending an event does not prove the guest has
finished handling it.

Evidence: [request investigation](RPC-TRACE.md), [experimental
patch](qemu-vsock-reset-gate.patch) and [individual runs](data/runs.jsonl).

## 2. The next delay came from disk-cache policy

Removing the connection failure left a warm-restore gap. We timed the
hypervisor's resume command separately from the guest request. Across ten
pairs, QEMU's `cont` command took 180 ms at the median, the middle result;
Firecracker's resume command took about 1 ms.

QEMU event logs placed 192 ms in reactivating disks. Host `strace`, which
records kernel calls and their durations, placed 191 ms in two requests to
discard cached disk pages. The call name is `POSIX_FADV_DONTNEED`. We used
these tools for diagnosis, not `perf` CPU sampling. Tracing changes timing, so
those runs stayed out of the performance tables.

QEMU normally discards that disk cache when activating restored disks, to
avoid stale data after migration. Its existing file option `drop-cache=false`
keeps the cache. That is suitable for this test's unchanged base image and
private writable disk copies, with no external writer.

With that option, both discard calls disappeared. In the later untraced
30-pair warm comparison, QEMU's median `cont` took 20 ms. Its first small
checked response took 585 ms median and 614 ms p95. Firecracker took 455 ms
and 498 ms. Here, p95 means at least 95% of the selected runs finished by that
time. The change reduced the warm gap; it did not remove it.

Neither of the two inspected Firecracker traces discarded disk cache between
loading state and reconnecting to the agent.

**Lesson:** Check which work each configuration performs. An existing setting
can remove a delay without adding a new optimization to the code.

Evidence: [resume-command investigation](RESUME-PROFILE.md), [timings and
profiles](data/resume-profile.json) and [QEMU trace-point
patch](qemu-resume-stages.patch).

## 3. Keeping the cache requires a storage contract

The cache here is the **host Linux page cache**, file contents kept in host
RAM. Processes reading the same file share its cached pages. Linux identifies
the underlying file by its inode and each page by its position within it. A
bind mount, another path to the same file, shares that cache. A new file copy
has its own inode. The cache is not private to a process or CPU. Linux can
still reclaim it under memory pressure with `drop-cache=false`.

Keeping cached disk pages is valid for our unchanged base and freshly copied
private writable disk. It is unsafe if another host changes a shared disk
while the restoring host still caches the old contents. Normal buffered writes
through the same host cache are a different case: they share that cache's
coherent view. Our test excludes external writers entirely.

**Lesson:** State the storage rules beside the faster number. Do not turn a
setting for private files into a general migration default. Guest requests to
finish disk writes and the runner's checkpoint-file writes remain separate
operations to test.

## 4. One number cannot describe resume or density

The resume-command reply, the agent connection and the application's first
response are different milestones. Our first checked response verifies 64 KiB
of a 1 GiB memory workload in a 1.5 GiB VM. It does not complete a model or
tool request. The full checkpoint timer also includes ending the old VM
process, disk copies, file writes and integrity checks. It remains around five
seconds.

QEMU loads the remaining RAM in the background. Firecracker File loads pages
as the guest uses them. Reading every page immediately after restore hides how
much RAM a mostly idle sandbox would retain. The later pilot delays that
read and exposes the memory difference described below. A capacity claim
still needs concurrent restores and whole-worker accounting.

Reading a whole saved file to hash it also warms the host cache. The later
tests recorded cached pages and used Linux fs-verity file-integrity checks
instead of rereading every byte before restore.

**Lesson:** Explain where each timer starts and ends. Measure memory use
separately from response time.

Evidence: [method](METHOD.md), [results](RESULTS.md) and [local-cache
measurements](data/verified-cache.json).

## 5. Equal workload does not mean equal device or durability policy

The earlier resume-profile test had a NIC and balloon on QEMU but neither
on Firecracker. Firecracker also used its default `cache_type=Unsafe`, which
does not advertise guest disk-flush support. A flush asks storage to finish
writes that the guest needs to preserve. Syncing and sealing checkpoint files
after the original VM ends does not equal running-guest flush support.

The follow-up used new snapshots with a NIC on each VM, no balloon and
Firecracker `Writeback` against QEMU `cache.no-flush=false`. It checked the
NIC before saving and after restoring. Thirty accepted pairs per cache
condition put warm first-response p95 at 0.612 s for QEMU and 0.588 s for
Firecracker. Cold p95 was 1.535 s and 1.787 s. No network traffic ran; consoles
and host-to-guest connection implementations still differ. Changing several
settings together does not isolate any single device's cost.

**Lesson:** Match required devices and disk-write behavior before assigning
the remaining delay to the hypervisor. Keep the older results with their
original profile. See [the follow-up](MATCHED-DEVICES.md).

## 6. Early execution does not mean unused RAM stays unloaded

We delayed the full 1 GiB application check until 30 seconds after the first
small response. QEMU's warm process PSS grew from about 401 MiB in the first
observation window to 1,196 MiB at 30 seconds. Firecracker stayed near 63 MiB
at 30 seconds. Five cold pairs confirmed about the same final counts, with
QEMU background loading complete by the five-second sample. All later full
state checks passed. PSS counts resident process pages and divides shared pages
among their users. Most QEMU PSS was private anonymous RAM.

The source explains the result: QEMU Fast Snapshot Load starts a background
thread that loads pending pages so incoming migration can finish. Firecracker
File maps the saved RAM file and loads pages as the guest uses them. Removing
QEMU's loader alone would leave migration unfinished and change later saves,
cleanup and the time snapshot files must stay available.

The sampler itself needed fixes. It first looked up a file absent from the
QEMU snapshot, then a redundant clock check compared a saved response timestamp
with host time 30 seconds later. The corrected clock check runs at receipt.
The failed attempts stay outside the final pilot, with their raw records
preserved. Each sample takes about a tenth of a second, so the first sample
is an observation window, not an instantaneous reading.

**Lesson:** Measure memory before a test reads every saved page. Similar
response times do not imply similar memory use. Process PSS excludes other
file cache and worker costs; measure concurrent restores before making a
sandbox-capacity claim.

## 7. Leaving RAM unloaded moves cost to later work

A private patch delayed QEMU's background loader and kept its demand-fault
handler active. With the same binary, guest and disk, switching background
loading off kept process PSS near 48 MiB after 30 seconds instead of about
1,196 MiB. Four lifecycles passed across warm/cold files and both modes.
The deferred path saved again before reading all application RAM, restored
that new snapshot, and verified the full original 1 GiB.

The next full save first loaded the missing pages, adding 0.89 seconds warm
or 2.80 seconds cold. Reading all RAM in growing checked sections took about
20 to 23 seconds, versus 4.4 seconds with normal loading. The timer includes
repeated prefix reads. These are four pilot lifecycles, not a new p95
comparison with Firecracker.

The first large request hit a deadline in the guest test application. Guest
stderr and its exit status separated that error from a QEMU crash. A slow
hash also exposed a clock-check mistake: the guest recorded its timestamp
before hashing, so the test must check it against the request interval.

**Lesson:** Low resident RAM has a cost when the application later reads
unused state. Test the next checkpoint too. Keep the snapshot available
while the VM needs it, and count the whole worker before claiming density.
The [report and data](DEFERRED-LOAD.md) retain the method and limits.

## 8. Demand loading has a cost even when the file is cached

We added counters inside QEMU and compared first reads with immediate repeats
of the same memory ranges. We also ran the previous binary and disabled the
counters in the diagnostic binary. All six save/restore tests passed.

Checking the saved 1 GiB through growing prefixes caused about 263,000
separate 4 KiB reads. In the warm diagnostic run, reading the file took
0.77 seconds and the userfaultfd copy calls took 1.98 seconds. The whole
page-handler section, which includes both, took 3.18 seconds. The application
requests took 23.19 seconds; their already-loaded repeats took 3.82 seconds.
The QEMU fault thread recorded about one voluntary context switch per page.
These counts point to the repeated fault cycle as work to reduce.
Two separate perf runs found the QEMU page-copy path and KVM halt/run checks
in the host CPU stacks. Both passed, with no reported lost samples. They
record CPU activity and exclude guest execution; they do not attribute every
second of elapsed time.

The next QEMU experiment uses existing private file mappings, after a
[source and mailing-list review](QEMU-FILE-MAPPING.md) found documented VM
template support. The [later pilots](QEMU-FILE-MAPPING-RESULTS.md) passed
using Linux file paging. First-read sequences took 4.55 seconds warm and
5.43 cold-entry, near Firecracker's 4.25/4.88 seconds with the same guest.
The older UFFD controls used a different probe build. Bounded UFFD read-ahead
remains an unmeasured fallback. See [the profile](QEMU-DEMAND-PROFILE.md).

The cold run also showed why process RAM is not a worker footprint. QEMU
used about 48 MiB, and 55 MiB of the VM-state file was cached before the large
scan. The runner still had about 1,650 MiB charged, mostly file cache. The
loop filesystem adds a second cache layer. Keep these counts separate.

**Lesson:** Count the small operations as well as timing them. Test the
memory cost of reducing their number, and keep the whole-worker budget in
view.

## 9. Search existing features before designing another loader

The QEMU archive contains a 2019 Kata-template patch, a 2023 discussion
that explicitly references Firecracker, and a 2025 suggestion to restore
through private file mappings. QEMU's current VM-template documentation
describes the required memory settings. We had inspected the newer Fast
Snapshot Load path and had not tested this older alternative.

The later warm/cold pilots used this existing backend. They passed private
writes, cleared pages, separate copies and another file-mapped generation.
No new RAM loader patch was needed. Process RAM stayed near 77/78 MiB after
30 seconds. That leaves a save problem: creating the next flat RAM file via
a temporary paused QEMU took the complete second save to 8.43/9.01 seconds.
The runner also retained several GiB of cache. This is a working lifecycle,
not a capacity result.

The first attempt failed because the temporary destination still ignored
shared RAM while loading a full stream. Changing that runner setting fixed
it. Keep this separate from the QEMU vsock defect and its private patch.

**Lesson:** Separate a missing feature from a feature our test does not use.
Follow both the source and its review history before choosing a patch.

## 10. A second save is a different operation

The file-mapping pilot's first QEMU save took 4.39 seconds, versus 5.75 to
5.90 seconds for Firecracker. The second QEMU save took 8.43 to 9.01 seconds.
That did not prove QEMU saves more slowly: the Firecracker control had no
second save, and QEMU's runner added a full temporary-VM conversion.

A restored VM's private writes do not update its original RAM file. We used
a full stream and a temporary paused QEMU to capture those writes in a new
flat file. Loading that stream alone cost about 1.75 seconds. That is a
cost to remove from our implementation, not evidence of an unavoidable
QEMU limit. Integrity sealing still cost about 2.6 seconds on both backends.

**Lesson:** Compare the same generation and complete operation. Identify
conversion work in the test runner before attributing it to the hypervisor.
Removing conversion does not make the current durable pipeline sub-second.
See [the next experiment](NEXT-CHECKPOINT.md).

## 11. Existing code and a supported product are separate checks

The RHEL source bases already have the read-only file-mapping mechanism:
QEMU 8.2 in RHEL 9.4, and QEMU 9.1 in RHEL 10.0. The RPM's x86 device
configuration excludes microvm and removes qboot firmware. The control
capability `x-ignore-shared` also remains experimental.

**Lesson:** Ask for the missing product configuration and lifecycle. Do
not describe existing lazy RAM loading as a new feature the team must build.
The [RHEL note](RHEL-QEMU.md) records the source and packaging evidence.

## 12. Measure the larger machine before rejecting it

The same QEMU binary already contained q35. We changed the machine,
firmware and virtio transport while keeping the guest and workload fixed.
Both warm/cold q35 lifecycles passed. First responses were 0.599/1.562
seconds, versus 0.570/1.392 with fresh microvm controls. Q35 process RAM was
about 3 MiB higher after 30 seconds.

The cold difference was 170 ms, but 121 ms occurred while copying the disk
before QEMU started. One run does not establish a fixed q35 penalty. The
result gives us a reason to test RHEL's existing q35 configuration before
asking for another supported machine profile.

**Lesson:** A larger feature set does not tell us the cost of the devices
actually instantiated. Keep binary and guest fixed, then measure the machine
change. See [the smoke test](QEMU-Q35.md).

## 13. Test the shipped package, and name the mechanism

The installed RHEL 9.8 QEMU package passed the same lifecycle using its own
q35 machine, firmware and libraries. First replies took 0.655/1.437 seconds
warm/cold-entry. All ten restored copies answered their first agent RPC
without retry. No QEMU patch was applied to that package. The small sample
does not establish that the earlier reset race is absent.

This test uses the older VM-template/private-file-mapping feature. It does
not show that the recently merged Fast Snapshot Load patches reached RHEL.
Both can load RAM on access, but they use different code paths.

**Lesson:** A working capability does not identify the implementation that
provided it. Record the package, machine, firmware and exact memory path.
See [the RHEL package test](RHEL-Q35-RESULTS.md).

## 14. Keep normal migration when removing a prototype conversion

The second QEMU checkpoint used a temporary paused QEMU to turn a full
migration snapshot into a flat RAM file. An offline converter now performs
that step and preserves normal migration's CPU/device state. Both paths
passed the full changed-memory, zero-page and independent-copy checks. One
warm pair measured 7.466 seconds with the converter versus 8.455 seconds
with the temporary VM. It still captures full RAM; integrity sealing takes
about 2.7 seconds. See [the experiment](OFFLINE-SPLIT.md).

The saved bitmap matters: a page marked zero must become zero, even when
its unused file slot contains stale bytes. A unit test checks that exact
case. Removing the temporary VM does not justify mapping an arbitrary
migration-file page array directly.

## 15. Test the filesystem that actually holds the snapshots

Host XFS accepted `cp --reflink=always`, and a clone write left the source
unchanged. Our ext4 snapshot filesystem returned `Operation not supported`.
The host's filesystem feature therefore does not establish support inside
the snapshot test mount. See [the reflink check](REFLINK.md).

Reflink is one way to share unchanged disk blocks. Base images plus changed
block/page layers are another. QEMU's disk dirty bitmaps do not export RAM
deltas. A RAM-layer design must record zero pages and retain its dependencies.

## 16. Process exit and complete checkpoint are different milestones

The [six-pair comparison](SPLIT-FIRECRACKER.md) kept the guest, runtime,
devices and durability rules fixed. Warm median first responses were
0.627/0.596 seconds for QEMU/Firecracker. QEMU's source process exited
earlier, at 1.945 seconds versus 2.353, but its second checkpoint finished
later, at 7.630 versus 5.617 seconds. The remaining work includes the host
converter, file flushing and integrity sealing.

Report both milestones and keep the publication contract unchanged.
Process exit alone neither makes the snapshot durable nor evicts its
file cache. A save API comparison also needs care: Firecracker syncs its
snapshot files inside that API; our QEMU path syncs the final output later.

## 17. Retain the RAM region, but honor its zero bitmap

The [offset experiment](OFFSET-RAM.md) uses QEMU's existing file-offset
mapping instead of copying RAM into another file. The helper still checks
zero-page slots and prepares CPU/device state. An installed-QEMU negative
control exposed stale bytes when it skipped that step; normalization fixed
the data. Six paired repetitions reduced second-save medians by 21% warm
and 22% cold-entry. No new QEMU patch was needed for the offset mechanism.

Do not generalize the second-save number to every cold save. Its reference
clone warmed application RAM first. The third cold-entry save evicts those
files before loading the saving VM; it took 8.053 seconds. The later
[Firecracker control](THIRD-CHECKPOINT.md) measured 7.997 seconds.

## 18. A reference clone can supply a hash, not another VM's clock

The added third checkpoint caught a test error. A reference clone's full
RAM hash was valid, but its 14.245-second clock was not the saving VM's
12.047-second clock. Replaying the exact preserved snapshot produced
12.579 seconds and the correct full hash. The old expectation failed;
the source-clock expectation passed. This was a test fix, not a QEMU or
Kata clock fix. Keep clock checks strict, use the source VM's timeline and
record failed sample replies before assertions discard them.

## 19. Lazy restore does not make a Full checkpoint incremental

The [third-checkpoint control](THIRD-CHECKPOINT.md) starts a fresh VM after
warming or evicting the saved files. It reads at most 2 MiB through application
requests, then saves again. Six Firecracker lifecycles passed. Third complete
saves measured 5.491/7.997 seconds warm/cold-entry, close to QEMU's earlier
5.644/8.053 seconds with the same guest and cache rules. These are separate
series, not fresh interleaved pairs.

The apparently slower QEMU third cold save was not a fair comparison with a
Firecracker second save whose reference hash had warmed the input RAM file.
Running the missing Firecracker sequence exposed the same cold Full-save cost.
Count pages the saving VM actually requested, prepare cache after reference
hashing, and compare the same generation and publication boundary. Incremental
RAM capture and whole-worker capacity remain separate tests.

## Short version for slides

The [1 December mapped-RAM diagnosis](MAPPED-RAM-BITMAP.md) found an
existing upstream fix for the exact `Bad address` bitmap-write error.
Adding reload to the small reproducer exposed a second, already-fixed
header-parsing bug. The RHEL controls reproduced both failures; our newer
upstream build saved and reloaded both cases. A successful save alone is
not enough. Check existing fixes and test the resulting snapshot before
changing the memory format or writing another patch.

- Guest event logs explained a two-second request timeout: a restore reset
  closed a newly created connection. An experimental QEMU patch removed the
  observed retries; wider correctness tests remain open.
- QEMU event logs plus `strace` found about 190 ms spent discarding disk cache.
  An existing option for our private files reduced median `cont` from 180
  to 20 ms in untraced controls and validation.
- With matched NIC/flush settings, warm first-response p95 was 612 ms for
  QEMU and 588 ms for Firecracker; cold p95 was 1.535 s and 1.787 s.
- QEMU's original background loader reached about 1,196 MiB process PSS.
  Existing file mapping kept it near 77/78 MiB in later warm/cold pilots,
  versus Firecracker's 63/63 MiB. Repeated restore passed, but QEMU's second
  save took 8.43/9.01 seconds. Whole-worker capacity remains unmeasured.
