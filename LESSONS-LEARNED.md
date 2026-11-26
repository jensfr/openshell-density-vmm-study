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
much RAM a mostly idle sandbox would retain. We must measure one small request
followed by idle time before making a memory-capacity claim.

Reading a whole saved file to hash it also warms the host cache. The later
tests recorded cached pages and used Linux fs-verity file-integrity checks
instead of rereading every byte before restore.

**Lesson:** Explain where each timer starts and ends. Measure memory use
separately from response time.

Evidence: [method](METHOD.md), [results](RESULTS.md) and [local-cache
measurements](data/verified-cache.json).

## 5. Equal workload does not mean equal device or durability policy

QEMU had a virtual network card, memory balloon and console. Firecracker had
disks, vsock and a random-data device, with no network card or balloon. A
balloon lets the guest return RAM to the host. It is optional for saving and
restoring state. QEMU used Linux kernel vsock; Firecracker connected its vsock
channel to a host Unix socket. These differences remain in the numbers, even
though neither workload sent network traffic.

The tested Firecracker API returned `cache_type=Unsafe` when the field was
omitted, as in our runner. That mode does not advertise guest disk-flush
support. The API accepted `Writeback`, which supports guest flushes, but we
have not yet booted and measured that control. A **flush** asks storage to
finish writes that the guest needs to preserve. Both current runners write and
seal checkpoint files after ending the original VM process; that does not make
running-guest flush behavior equal.

The latest cold comparison has 30 complete accepted pairs. QEMU's first
response took 1.382 s median / 1.577 s p95; Firecracker took 1.452 / 1.616 s.
One Firecracker run failed the host-load rule and an extra pair replaced it.
The excluded run and its successful QEMU partner remain in the records.

**Lesson:** Match essential devices and disk-write behavior before assigning
the remaining delay to the hypervisor itself. Close cold times do not yet
prove equal memory capacity or suitability for production.

## Short version for slides

- Guest event logs explained a two-second request timeout: a restore reset
  closed a newly created connection. An experimental QEMU patch removed the
  observed retries; wider correctness tests remain open.
- QEMU event logs plus `strace` found about 190 ms spent discarding disk cache.
  An existing option for our private files reduced median `cont` from 180
  to 20 ms in untraced controls and validation.
- Warm first response reached 585 ms median for QEMU and 455 ms for Firecracker.
  Cold p95 was close, 1.577 s and 1.616 s, in the tested configurations.
- A fast small response does not establish density. Devices, guest flushes,
  memory use, security and a real OpenShell action need their own tests.
