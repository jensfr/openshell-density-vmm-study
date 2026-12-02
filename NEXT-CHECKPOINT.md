# Next checkpoint experiment

Current status, 2 December 2026: the [Firecracker third-checkpoint control](THIRD-CHECKPOINT.md)
passed all six new lifecycles. Median third complete checkpoints were
5.491 seconds warm and 7.997 seconds cold entry. QEMU's earlier retained-RAM
series measured 5.644/8.053 seconds under the same guest, device and cache
sequence. These are separate series, not a new interleaved paired comparison.
Both paths capture Full RAM; both third cold saves cost more than second saves
whose reference hashing warmed the original RAM file cache.

Next, test sparse/random reads and concurrent restore/checkpoint activity.
Count whole-worker memory, file cache and I/O, then test a real OpenShell agent
action. Qualify retained-file failure handling and format compatibility before
integrating the host helper into an OpenShell driver. A new comparable Cloud
Hypervisor series remains open. Incremental RAM snapshots are separate work.

## Earlier experiment record

Update, 1 December 2026: the [six-pair QEMU/Firecracker series](SPLIT-FIRECRACKER.md)
passed. Warm median first replies were 0.627/0.596 seconds; complete second
checkpoints were 7.630/5.617 seconds. Source processes exited at 1.945/2.353
seconds. The next candidate is to avoid copying RAM again by testing a
normalized page array at its saved file offset. It is not yet implemented
or qualified. Keep the current converter as the control.

Update, 1 December 2026: an [offline mapped-RAM split](OFFLINE-SPLIT.md)
passes the full lifecycle without the temporary conversion VM. A warm pair
measured the second complete checkpoint at 7.466 seconds with the split and
8.455 seconds with conversion. These are individual pilots. The split still
writes a full RAM generation. [Reflink checks](REFLINK.md) passed on host
XFS and failed on the ext4 snapshot filesystem.

Update, 1 December 2026: [mapped-RAM regression checks](MAPPED-RAM-BITMAP.md)
reproduced RHEL's writer failure and a related reader failure. Both have
existing upstream fixes; our upstream build passes the small save/load test.
The subsequent [full workload and stream control](MAPPED-WORKLOAD.md) also
passed, as did the [two-patch RHEL scratch build](DOWNSTREAM-BUILD.md).
The RPMs are now [installed on virtlab2400](DOWNSTREAM-INSTALL.md), with
three post-install migration checks passing. All retain the temporary-QEMU conversion. Removing it is the next
correctness gate; a save-time improvement has not yet been established.

The warm second-save pair subsequently measured QEMU at 8.565 seconds and
Firecracker Full at 5.514 seconds. Both passed the changed-memory checks.
These are single pilots. A reference clone reads the original RAM first,
warming the file cache for both second saves. The results below describe
the earlier baseline.

27 November 2026. Proposed follow-up to the successful
[file-mapping pilots](QEMU-FILE-MAPPING-RESULTS.md).

The latest data does not show that QEMU is generally slower at saving.
Its first complete checkpoint took 4.39 seconds, versus Firecracker's
5.75 to 5.90 seconds. QEMU's second checkpoint took 8.43 to 9.01 seconds,
but the current Firecracker control did not measure a second save.

The QEMU source starts with writable shared RAM. Once restored, it uses
private memory, so new writes do not change the original saved RAM file.
Our runner captures those writes in a full migration stream, then loads
that stream into a temporary paused QEMU to make the next flat RAM file.
That conversion is a prototype choice. Firecracker's Full save writes a
flat RAM file directly.

| Work in the second QEMU checkpoint | Warm, s | Cold entry, s |
|---|---:|---:|
| Full RAM migration stream | 1.536 | 2.137 |
| Load that stream into temporary QEMU | 1.771 | 1.725 |
| Two disk copies | 0.608 | 0.614 |
| Final file sync | 1.141 | 1.202 |
| Integrity sealing | 2.646 | 2.603 |
| Complete checkpoint, including remaining phases | 8.426 | 9.013 |

The complete timer also includes freezing the container, stopping the VM,
starting and ending processes, device-state save and publication. Do not
compare individual QEMU and Firecracker API timings as if they covered the
same work: Firecracker's snapshot API includes file sync.

## Test order

1. Completed: the [upstream q35 smoke test](QEMU-Q35.md)
   and [packaged RHEL 9.8 q35 test](RHEL-Q35-RESULTS.md) both passed.
   The package needed no experimental QEMU patch in these two lifecycles.
   Continue with q35 before requiring microvm packaging. Keep future
   machine/firmware changes separate from save-path changes.
2. Add Firecracker's second Full save after the same small private writes
   and zeroed pages, before reading all original application RAM. Restore
   it in a new process and verify changed and untouched data. Keep Full
   snapshots on both sides. Diff is a separate comparison.
3. Test a direct QEMU RAM/device export as a small correctness experiment.
   It must recreate a flat RAM file and matching CPU/device state without
   the temporary VM. Keep container freezing, device quiescence, source
   teardown, private clones, zero-page and unread-data checks.
4. Measure complete checkpoint publication again, with the same disk capture,
   flushing and integrity rules. Retain the old conversion as a control.
5. Test sparse/random reads and shared-snapshot capacity. Count all worker
   memory and cache, then test a real OpenShell agent action.

## Existing APIs to investigate

QMP `xen-save-devices-state` reaches a non-iterable save path, which
synchronizes CPU state and omits RAM. The inspected handler has no Xen
check. Its intended use and skipped iterable migration callbacks mean it
is only a candidate for a private KVM experiment. Review device quiescence
and restore semantics before depending on it.

`pmemsave` exports guest physical bytes, not the RAM file's byte layout.
Address holes and BIOS aliases prevent treating a blind physical dump as
the saved RAM block. It also uses small reads. `dump-guest-memory` exports
ELF and would need layout-aware extraction. Neither command alone saves
matching CPU/device state. A direct `/proc/PID/mem` experiment would need
ptrace access and is not a proposed product API.

Another design could give every VM a private writable file made with a
filesystem reflink, then map it shared. That would keep `x-ignore-shared`
usable at every save. It also changes writeback and page-cache sharing,
so it needs its own storage and capacity experiment.

Do not map arbitrary `mapped-ram` page arrays directly. A zero-page bitmap
entry can leave old bytes in the file. Any exporter must preserve zero
pages, private writes and bytes the restored VM has not yet read.

## What removing conversion cannot solve

Integrity sealing alone currently costs about 2.6 seconds on both backends.
Removing the temporary VM cannot make the complete durable checkpoint
sub-second under the current pipeline. Report the time to stop/capture and
the time to publish a complete checkpoint separately. Keep the durability
and integrity contract visible when evaluating other storage designs.

Source references: `qapi/migration.json:xen-save-devices-state`,
`migration/savevm.c:qmp_xen_save_devices_state`,
`migration/savevm.c:qemu_savevm_state_complete_precopy_non_iterable`,
`system/physmem-qmp-cmds.c:qmp_pmemsave`, and `hw/i386/microvm.c` at QEMU
source base `a7ae6d28cc50d93ca12fdc82f5cbbaeee04285b4`.
Measurements: `tools/qemu-prototype/results/file-mapping-20261127/summary.json`.
No speed claim is made for the untested export alternatives.


Update, 2 December 2026: the corrected QEMU/Firecracker memory-density
comparison is complete. It passed 108 groups across three runs per condition.
At eight VMs, QEMU checkpoint medians were 26.765 s cold and 31.133 s warm;
Firecracker measured 36.927 s cold and 36.365 s warm. Cgroup memory after
access was close when both backends used equivalent disk-path cleanup. See
[MEMORY-DENSITY-DATA.md](MEMORY-DENSITY-DATA.md) for the comparison CSVs and
limits.

The next test is concurrent restore of distinct saved snapshots. After that,
measure a real OpenShell agent action through its request path. Keep the
shared-template results separate from independent-agent capacity claims.
