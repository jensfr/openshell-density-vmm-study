# Lessons learned from the suspend/resume experiments

Private working notes, 26 November 2026. These notes collect findings for
future slides and writing. The tests used real amd64 VMs and the Rust
kata-agent with a synthetic OCI workload. They did not use the Kata shim or
drive an OpenShell request. Follow the linked reports for test limits.

For the measurement history, read
[how QEMU closed the first-response gap](RESULTS.md#how-qemu-closed-the-first-response-gap).
It starts with the small eager-restore prototype and separates demand paging,
the experimental reset repair, the runner sequencing correction and the
private-disk cache setting.

## 1. A two-second stall was a connection race

The first QEMU agent RPC often waited two seconds. A new connection then
answered quickly. Extending the deadline to five seconds did not solve it.
Host connect/write/read timings placed the wait before agent dispatch.
Guest-kernel traces then showed the reset and connection events in order:
the guest processed the restore-time vsock reset after a new connection
arrived, and reset that connection too.

The original cold series had 22 two-second deadlines in 35 QEMU restores.
A private QEMU gate held new data until Linux returned the reset-event
buffer. Thirty warm and thirty cold QEMU restores then answered their first
RPC without retry. The gate is experimental: it depends on the tested Linux
event-buffer ordering and still needs isolation, failure and host coverage.
It is not a Kata-shim fix, and it is not an upstream QEMU fix.

**Lesson:** A retry deadline can dominate the headline. Trace connection,
request and guest reset ordering before treating that time as RAM-load cost.
Host event delivery alone did not prove guest event completion.

Evidence: [RPC trace](RPC-TRACE.md), [private patch](qemu-vsock-reset-gate.patch)
and [individual runs](data/runs.jsonl).

## 2. The next delay came from disk-cache policy

After the reset repair, QEMU still had a warm-restore gap. We measured the
resume management request separately from agent reconnection. A ten-pair
warm control measured QEMU `cont` at 180 ms median and Firecracker's resume
request at about 1 ms.

QEMU stage traces placed 192 ms in block activation. Host `strace` placed
191 ms in two `POSIX_FADV_DONTNEED` calls, one for each disk. This was syscall
tracing with QEMU trace points, not `perf` CPU sampling. Diagnostic timings
were kept out of the unprofiled performance comparison.

QEMU's file option `drop-cache` defaults to true for migration. With
`drop-cache=false`, those calls disappeared. The unprofiled 30-pair warm
repeat measured QEMU `cont` at 20 ms median. First checked response was
585 ms median and 614 ms p95, versus Firecracker's 455 ms and 498 ms.
The change reduced the gap; it did not remove it.

Both inspected Firecracker traces had no disk-cache-discard call between
snapshot load and the first agent RPC. QEMU's setting therefore removes
work that this Firecracker path did not perform.

**Lesson:** Compare the work each backend performs. An existing configuration
option can matter more than a new code optimization.

Evidence: [resume profile](RESUME-PROFILE.md),
[timings and parsed profiles](data/resume-profile.json) and
[diagnostic trace patch](qemu-resume-stages.patch).

## 3. Keeping the cache requires a storage contract

The option controls the host Linux page cache. That cache is shared by file
inode and offset across processes. It is not per-process or per-CPU. Bind
mounts of the same file share it; separate file copies have separate inodes.
Cgroup accounting does not create private page caches. Linux may still
reclaim these pages under memory pressure.

Our base image stays unchanged and each restore gets a fresh private writable
disk copy. Those conditions permit keeping the cache. A destination with old
cached pages of a shared disk changed by another host needs invalidation.
The option does not make concurrent disk writers safe. Ordinary buffered
writes through the same host cache are a different case from an external
writer outside that cache's coherence.

**Lesson:** Keep the storage conditions next to the performance result.
Do not turn a valid private-file setting into a general migration default.
Guest flush policy and checkpoint durability remain separate checks.

## 4. One number cannot describe resume or density

A resume API reply, agent reconnection, a small checked guest response and a
full RAM check are different boundaries. The fast response checked 64 KiB
of a 1 GiB retained workload in a 1.5 GiB VM. It was not a completed agent
action. Durable checkpoint also included source teardown, disk capture,
sync, integrity sealing and publication; it remained around five seconds.

QEMU continued loading RAM in the background. Firecracker File faulted pages
as used. The full RAM scan deliberately touched every workload page. It
cannot establish memory cost after one small request followed by idle time.
Full-file integrity hashing can also warm a snapshot before a supposedly
cold restore. The tests record file residency and use sealed-file checks.

**Lesson:** Name each timer and observe cache residency. Measure memory after
a small request and idle time before claiming a density benefit.

Evidence: [method](METHOD.md), [results](RESULTS.md) and
[verified-cache data](data/verified-cache.json).

## 5. Equal workload does not mean equal device or durability policy

The compared paths used the same guest assets and OCI disk, but QEMU had a
NIC, balloon and virtio console. The Firecracker runner had block, vsock and
entropy devices, with no NIC or balloon. The transports differed too:
QEMU used kernel AF_VSOCK and Firecracker used a hybrid Unix/vsock socket.

**Lesson:** Record actual devices, cache and flush policies. Test a networked
profile on both backends before assigning the remaining warm gap to an
intrinsic VMM cost. Snapshot publication durability does not by itself prove
that running guests have equal flush behavior.

The tested Firecracker binary's configuration API returned `Unsafe` when
`cache_type` was omitted, as it is in our runner. An explicit `Writeback`
request returned `Writeback`. That was a configuration check without a guest
boot. The next comparison needs a Writeback control. Both existing checkpoint
paths still sync and seal their files after source teardown.

The final cold comparison has 30 complete accepted pairs: first response was
1.382 s median / 1.577 s p95 for QEMU, versus 1.452 s / 1.616 s for Firecracker.
One cold run failed the host-idle filter and an extra pair replaced it. The
excluded run and its accepted partner remain in the data. This close p95
result does not settle density or the open device/flush differences.

## Short version for slides

- Guest traces turned a two-second RPC timeout into a reset-order bug with
  a reproducer and an experimental repair.
- QEMU traces plus `strace` found roughly 190 ms of disk-cache invalidation.
  A suitable existing file option reduced unprofiled `cont` from 180 to 20 ms.
- QEMU's warm first response reached 585 ms median across 30 pairs.
  Firecracker remained faster at 455 ms in the tested profiles.
- Fast response is only one result. Memory density, device parity, storage
  semantics and a real OpenShell agent action still need their own tests.
