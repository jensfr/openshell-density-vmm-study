# QEMU and Firecracker: saving a restored VM again

Follow-up: [retained RAM](OFFSET-RAM.md) now avoids the RAM copy. The
results below describe the preceding copying path.

1 December 2026. Six fresh pairs confirm that QEMU remains close to
Firecracker on first response, but its complete second checkpoint takes
about two seconds longer with our current file converter.

QEMU's source process exits about 0.4 seconds earlier. More work remains
after that exit. Process exit is not a durable checkpoint and does not
evict the host file cache.

## What ran

There were three warm pairs and three cold-entry pairs, twelve full
lifecycles in total. Tests ran sequentially, with the backend order
alternated across pairs. Every lifecycle checked private memory/disk
changes in separate copies, a second save before the saving VM reads all
application RAM, explicit zero pages, and all 1 GiB after the next restore.
The original snapshot also had to restore its unchanged data.

Both backends used the same runtime container, guest kernel/system image,
container-disk fixture and application probe. Each VM had one vCPU,
1536 MiB RAM, one NIC, no balloon and working guest disk flushes. The
application held 1024 MiB. It answered the first request by checking 64 KiB.
No network traffic ran. The guest buses and backend implementations differ.

QEMU used our two-fix RHEL scratch build, q35, private file-mapped RAM and
the [offline converter](OFFLINE-SPLIT.md). Firecracker v1.18.0
used File restore and Full snapshots with file syncing enabled. No Diff
snapshot or external pager participated. Rust kata-agent ran the container
and received requests directly. No Kata shim or OpenShell driver was used.

Every complete checkpoint includes freezing, VM capture, source-process
termination, private disk capture, file sync, fs-verity integrity sealing
and publication. The new metric records when source teardown finishes
within that same checkpoint operation. It does not change the completion
contract or acknowledge a partially prepared snapshot.

## Results

All values below are medians in seconds, with three runs per backend and
cache condition. This sample is too small for p95 claims.

| Measurement | QEMU warm | Firecracker warm | QEMU cold entry | Firecracker cold entry |
|---|---:|---:|---:|---:|
| First complete checkpoint | 4.494 | 5.722 | 4.402 | 5.682 |
| First restore to checked response | 0.627 | 0.596 | 1.519 | 1.540 |
| Second checkpoint: source process has exited | 1.945 | 2.353 | 2.533 | 2.923 |
| Second checkpoint: fully published | 7.630 | 5.617 | 8.267 | 6.223 |

Warm second-save ranges were 7.377–7.707 seconds for QEMU and
5.536–5.661 for Firecracker. Cold-entry second-save ranges were
8.226–8.320 and 6.201–6.304 seconds. These are the current whole-lifecycle
costs of our selected implementations, not intrinsic limits of either VMM.

Warm means snapshot file data was cached before restore. Cold entry means
the named files were evicted and checked before restore, including the
second-generation restore. This does not clear the host's global cache or
the loop image's backing-file cache. A reference clone reads the original
application RAM before the second save on both backends, so the second save
is not a fully cold storage test.

All twelve lifecycles passed the state, device, cache and resource checks.
Host CPU idle ranged from 91.8% to 95.2%. CPU-quota throttling, missing
resource records and overlapping test workloads would fail validation.

## Where the remaining save time goes

These warm phase values are medians. They do not sum exactly to the median
complete time, and the table omits some small phases.

| Second-save work, seconds | QEMU | Firecracker |
|---|---:|---:|
| VMM save call | 1.739 | 2.196 |
| Host file conversion | 0.980 | None |
| Disk copy | 0.321 | 0.307 |
| Final file sync | 1.389 | 0.354 |
| Integrity sealing | 2.711 | 2.588 |

Firecracker's save call already syncs its memory/state files. QEMU's save
call and Firecracker's call therefore cover different work; their rows
alone cannot rank the save engines. QEMU then copies RAM into a new file
and still has to flush that output. The comparison points to extra host
file preparation and flushing in our QEMU path. It does not prove that
moving a function into QEMU alone would remove the gap.

The first complete QEMU save remains faster here because its source VM
already uses a shared RAM file. After restore, private writes require a
new RAM generation. The converter is the current way we create it.

## Implication and next test

Resume remains close. Repeated durable saves are the remaining measured
gap. Keep these two claims separate. We have not measured concurrent
sandbox capacity or a real OpenShell action, and this series adds no CH
result.

The converter currently runs as a Python function in the host test
controller. In the proposed OpenShell density compute driver, it belongs
in the QEMU-controlling component. It is not a QEMU or Kata-agent plugin.
A supported QEMU export interface remains an alternative to maintaining
this format-specific code in the driver.

One next experiment is to avoid copying nonzero RAM into a new file.
The pinned RHEL source has `memory-backend-file`'s `offset` property. Test
whether we can retain the saved page array, normalize all zero-bitmap
entries, and map the RAM region at its recorded file offset. This is not
yet tested. Preserve CPU/device state, file integrity, private writes and
the current converter as the control. Mapping arbitrary page arrays
without zero normalization remains unsafe for this design.

## Records and reproduction

Raw records, exact source archives, verified archive checksums and the
validated summary are under
`tools/qemu-prototype/results/split-fc-20261201/`. `order.tsv` records the
sequence. `summary.json` retains each run, paired differences, medians and
ranges. Run `summarize_split_fc_series.py` against that directory to
reproduce validation and the statistics.

The remote launcher is `run-split-fc-series.sh`. It runs each backend's
existing two-generation wrapper with the same runtime image. An initial
launch refused existing output names before starting any VM. Its records
are retained separately. The successful series uses the `aqw`, `afw`,
`aqc` and `afc` names. Successful runs remove only their newly created
disposable snapshot filesystem images after saving the records.
