# QEMU resume API and disk cache profile

Private experiment, 26 November 2026. This continues the
[vsock reset-gate comparison](RPC-TRACE.md#private-qemu-gate-experiment).

## Question and method

A slow QMP `cont` reply alone does not identify the cause of the delay.
The runner now measures both resume requests separately from the first agent
RPC. QEMU sends `cont`; Firecracker loads with `resume_vm=false`, patches the
private disk path, then sends `PATCH /vm {"state":"Resumed"}`.

`rtw10` ran ten alternating warm pairs without QEMU tracing or a host
profiler. All 20 lifecycles passed the workload, cache, resource and 70%
host-idle checks. The guest, probe and disk were the same as the earlier
matched series: one vCPU, 1.5 GiB VM RAM and a 1 GiB retained OCI working set.
QEMU used the existing private reset-gate binary; Firecracker used v1.18.0.

Milliseconds, median / p95:

| Interval | QEMU | Firecracker |
|---|---:|---:|
| Resume API call | 179.650 / 194.586 | 1.017 / 1.418 |
| Following agent RPC wait | 24.895 / 27.057 | 19.548 / 21.141 |

The first checked response took 0.742 s at median for QEMU and 0.452 s for
Firecracker. The resume request accounts for part of that difference. The
RPC wait includes probe startup, transport and any retry. The API timer
includes the management socket and client logging. Matching QMP replies by
request ID gives 179.478 ms at median, so client logging does not explain
the roughly 180 ms interval.

## What the profiler found

[`qemu-resume-stages.patch`](qemu-resume-stages.patch) adds trace points around block activation, VM
preparation, device notifications and vCPU restart. This diagnostic binary
uses the same QEMU source and reset gate. Its SHA-256 is
`7ad5c71f008293dde6fc66afb15095e9392f762c7d8152deeadf72c8a7e40a17`.
The original reset-gate binary remains unchanged.

The host has strace 6.12. A handshake attaches it to the fresh test VMM before
snapshot loading and detaches after agent reconnection. The host PID must
refer to the expected executable inode. No host-wide tracing setting changes.
Read/write buffers are not dumped. These are diagnostic runs; attachment and
tracing overhead make their end-to-end times unsuitable for the comparison.
`perf` was not available on this host. Syscall durations and QEMU trace points
answered this question without installing packages. CPU sampling is the next
tool if the remaining interval contains CPU work; it cannot alone explain
time waiting for storage or another thread.

In the successful default-cache profile `rst05`, block activation took
192.381 ms. Two main-thread kernel calls account for 190.672 ms:

| Cache-discard call | Time |
|---|---:|
| Base image, `POSIX_FADV_DONTNEED` | 29.472 ms |
| Private writable disk, `POSIX_FADV_DONTNEED` | 161.200 ms |

QEMU calls `migration_block_activate()`, then `bdrv_activate_all()`.
The file driver's `raw_co_invalidate_cache()` discards cached pages when
`drop-cache` is enabled, its default on Linux. This prevents stale disk data
on a migration destination using buffered I/O. The driver and QAPI describe
this behavior in `block/file-posix.c` and `qapi/block-core.json`.

## Controlled configuration change

The test now has an optional `QEMU_PRIVATE_DISK_CACHE=1` profile. On restore,
it sets `drop-cache=false` on both file nodes:

```json
{"driver":"file","filename":"...","drop-cache":false}
```

This setting uses the test's unchanged base image and newly copied private
writable disk. It must not be generalized to a mutable disk shared with an
external writer. A product implementation must enforce those file-lifetime
and immutability conditions. This is an existing QEMU option, separate from
the experimental vsock reset-gate patch.

This is the host Linux page cache, shared by file inode and offset across
processes. It is not a per-process or per-CPU cache. A bind mount of the same
file shares that cache; a new file copy has its own inode. Cgroups account for
pages but do not create private page caches. Linux can still reclaim these
pages with `drop-cache=false`. Guest fsync and checkpoint sealing remain active.
The unsafe case is a destination that retains old cached data while another
host changes the same shared disk. Ordinary buffered writes to the same inode
on one host normally share a coherent cache; another process alone does not
imply stale pages. The prototype excludes external writers entirely.

In the successful controlled profile `rsc01`, both cache-discard calls
disappeared. Block activation took 1.341 ms. The profiled resume API call
fell from 258.241 ms to 72.221 ms. Remaining device-notification and tracing
costs are still inside that call.

The runner records the cache policy, actual QEMU arguments, API timestamps,
asset hashes and scripts. The summarizer checks both file nodes against that
policy and refuses to combine different tracing or disk-cache profiles.

## Unprofiled warm pilot and lifecycle

`rcw05` ran five alternating warm QEMU/Firecracker pairs with the private-disk
cache profile. All ten runs passed, with no host-idle exclusions and no QEMU
first-RPC retry. The binary was the unchanged reset-gate build, without the
extra QEMU trace points enabled. Guest assets match the default-cache control.

Seconds, median / p95:

| Operation | QEMU, private disk cache | Firecracker File |
|---|---:|---:|
| Resume API call | 0.024811 / 0.025495 | 0.001021 / 0.001088 |
| First checked response | 0.581 / 0.603 | 0.452 / 0.463 |
| Durable checkpoint | 5.217 / 5.446 | 5.268 / 5.422 |

These five-pair pilot values do not replace the earlier 30-pair headline
series. Compared with the default-cache ten-pair control, the QEMU median
resume API fell from 180 ms to 25 ms and the first response from 0.742 s to
0.581 s. Firecracker's median first response stayed at about 0.452 s. There
is still a warm-restore gap after removing the cache-discard work.

The configurations also differ in devices. QEMU starts a virtio NIC, balloon
and virtio console. The Firecracker runner configures block, vsock and
entropy devices, with no NIC or balloon. Neither test sends workload network
traffic. The remaining gap includes process startup, migration setup and
device setup; it cannot be assigned to an intrinsic VMM cost. After the
repeat, compare profiles with a NIC on both backends and record the remaining
device differences. Keep this as a separate experiment with new snapshots.

`resume-trace-20261126/life-cache` used the normal guest and the same cache
setting with cold-entry snapshots. Restore, another checkpoint after changing
64 MiB, and two independent clones passed. The test checked full 1 GiB RAM
state, private-disk writes, clone independence and unchanged source disks.
It is a lifecycle check, separate from the sealed-checkpoint performance
series. Completed test RAM and disk files were removed; manifests and logs
remain.

## Unprofiled cold pilot

`rcc05` ran five alternating cold-entry pairs with the same private-disk
cache setting. All ten runs passed, with no exclusions and no QEMU first-RPC
retry. The cache check found zero resident pages in every snapshot member
before restore. The guest assets and VMM binaries match the warm pilot.

Seconds, median / p95:

| Operation | QEMU, private disk cache | Firecracker File |
|---|---:|---:|
| Resume API call | 0.023226 / 0.026735 | 0.001000 / 0.001730 |
| First checked response | 1.332 / 1.407 | 1.435 / 1.497 |
| Durable checkpoint | 5.074 / 5.280 | 5.286 / 5.398 |

These five pairs show that the new setting also works with cold snapshot
files in this test. They do not establish a cold-performance advantage.
Both VMMs still exceed one second at the first-response boundary. The larger
validation below supersedes the pilot values for comparison.

The three restores in `life-cache` each have one successful
`GetGuestDetails` attempt, with no failed attempt. That check permits retries;
the log confirms none occurred. Time repair and entropy reseeding RPCs also
returned successfully. This does not qualify clone identity or transport
isolation for production.

## Thirty-pair warm and cold validation

`rcw30` completed 30 warm pairs. All 60 runs passed the host-idle gate.
`rcc30` completed 30 cold pairs functionally, but its sixth Firecracker run
failed the 70% host-idle gate. `rcc31` supplied one more valid cold pair.
The cold comparison uses only the 30 complete accepted pairs. The unpaired
accepted QEMU run stays in the data but is absent from this table. Across
both conditions, 122 lifecycles passed, 121 met the performance filter and
120 form the paired comparison. No QEMU first agent RPC retried in any of
these runs. Guest assets, binaries and cache profiles match the pilots.

Seconds, median / p95, 30 complete pairs per condition:

| Cache | Backend | Durable checkpoint | First checked response | Full 1 GiB checked response |
|---|---|---:|---:|---:|
| Warm | QEMU, private disk cache | 5.213 / 5.370 | 0.585 / 0.614 | 2.814 / 2.925 |
| Warm | Firecracker File | 5.200 / 5.296 | 0.455 / 0.498 | 2.391 / 2.468 |
| Cold entry | QEMU, private disk cache | 5.074 / 5.333 | 1.382 / 1.577 | 3.809 / 4.007 |
| Cold entry | Firecracker File | 5.220 / 5.384 | 1.452 / 1.616 | 4.505 / 4.696 |

QEMU's resume API took 20.424 / 26.451 ms warm and 21.556 / 27.371 ms cold.
Firecracker's request took 0.996 / 1.967 ms warm and 1.047 / 1.818 ms cold.
The warm paired first-response gap remains. Cold first-response p95 values
are close, while QEMU finishes the full cold read sooner in this profile.
This does not establish equal memory density, device cost or guest flush
semantics. CH was not rerun.

## Firecracker cache controls

Neither of the two Firecracker syscall traces (`rst05`, `rsc01`) contains a
`fadvise64` call from state load through agent reconnection. The tested
Firecracker path therefore retains the disk cache that QEMU normally drops.

A configuration-only API check of the same Firecracker binary returned
`cache_type=Unsafe` when the option was omitted, as it is in the benchmark.
Setting `cache_type=Writeback` returned `Writeback`. This check did not boot
a guest. The cache type controls guest flush support, separately from
restore-time cache invalidation. The benchmark explicitly syncs and seals
checkpoint files after source teardown, but it does not establish matching
running-guest fsync behavior. Add a Writeback control and match essential
devices before drawing a product-level backend conclusion.

## Reproduce the profile

On the private host, use the isolated `resume-trace-20261126/runner` directory
and the diagnostic QEMU build. The source hash pin in that runner must match
the binary. Run as root:

```sh
python3 -B resume-trace-20261126/runner/profile_resume.py \
  "$PWD" NEWNAME --qemu resume-trace-20261126/build/qemu-system-x86_64 --stages
```

To check the private-disk cache setting, use the matching isolated runner
with `QEMU_PRIVATE_DISK_CACHE=1`. Every series name must be new. The profiler
runs one QEMU/Firecracker pair. It verifies executable identity, waits for
attachment, and releases the runner only after detachment.

Analyze the saved QEMU run locally:

```sh
python3 tools/qemu-prototype/analyze_resume_profile.py PATH/TO/SERIES/r01qemu
```

Machine-readable controls, pilots and validation runs are in
[`data/resume-profile.json`](data/resume-profile.json). It includes all
162 attempts, the host-idle exclusion, selected pairs and the cache-policy
check. The helpers live in `tools/qemu-prototype` in the private prototype
working tree; host commands require that prepared environment.

The next gates are device/guest-flush controls, memory after a small request
and idle time, lifecycle/isolation qualification, durable-suspend attribution
and a private OpenShell density slice. See [Decision](DECISION.md) and
[Lessons learned](LESSONS-LEARNED.md).
