# Lessons learned from the suspend/resume experiments

Private working notes, 26 November 2026, for future slides and writing.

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

## Short version for slides

- Guest event logs explained a two-second request timeout: a restore reset
  closed a newly created connection. An experimental QEMU patch removed the
  observed retries; wider correctness tests remain open.
- QEMU event logs plus `strace` found about 190 ms spent discarding disk cache.
  An existing option for our private files reduced median `cont` from 180
  to 20 ms in untraced controls and validation.
- With matched NIC/flush settings, warm first-response p95 was 612 ms for
  QEMU and 588 ms for Firecracker; cold p95 was 1.535 s and 1.787 s.
- Warm process PSS after 30 seconds was about 1,196 MiB for QEMU and 63 MiB
  for Firecracker. Shared-snapshot capacity, security and a real OpenShell
  action still need their own tests.
