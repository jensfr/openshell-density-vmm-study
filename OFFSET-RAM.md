# Reuse the saved RAM region instead of copying it

1 December 2026. Keeping QEMU's saved RAM region instead of copying it
reduced the complete second checkpoint by 21% warm and 22% cold-entry in
six fresh pairs. All twelve corrected runs passed three checkpoints,
private-write checks, zero-page checks and full 1 GiB application checks.
The same RHEL scratch QEMU binary ran both methods.

Warm median second saves fell from 7.263 to 5.763 seconds. Cold-entry
medians fell from 8.157 to 6.366 seconds. These are three pairs per cache
condition, not p95 results or a sandbox-capacity measurement.

## What changed

The previous host converter copied populated RAM pages from QEMU's completed
migration file into a new flat file. The new path keeps the migration file
and maps just its RAM region, using `memory-backend-file`'s existing `offset`
property. An offset is the byte position where that RAM region starts.
The observed offset is 1 MiB; the helper reads it from each file's header.

QEMU still completes normal migration, and its source process still exits.
The host helper then creates the small CPU/device-state companion file,
checks all pages marked as zero, and corrects any stale bytes in those
slots. It renames the existing migration file to `ram.bin`. It does not copy
populated RAM pages into another file. The final file sync, fs-verity
integrity sealing and checkpoint-publication rules remain the same.

Restore maps the RAM region privately from its recorded offset in the
read-only snapshot file. Guest writes remain private. This uses the existing
Linux file-mapping restore path, with no external pager or QEMU background
RAM loader. No new QEMU patch was added for this experiment. It uses the
same two-fix RHEL scratch binary as the previous comparison.

The helper remains new host-controller software. A future OpenShell density
driver would call it from its QEMU-controlling component. It is not part of
QEMU, Kata-agent or the workload. The bundle uses a new private format label,
`qemu-mapped-ram-offset-v1`, and records `ram_file_offset` in its manifest.
This is an experimental layout tied to the pinned QEMU format and machine.

## Why zero-page handling is required

QEMU's mapped-RAM bitmap defines which page slots contain data. A clear bit
means a zero page, even if the unused slot contains old bytes. QEMU's normal
snapshot loader handles that rule. A plain file mapping cannot read the
bitmap, so the host helper must make those slots zero before publishing.

The 64 MiB installed-binary probe deliberately placed stale bytes in a slot
whose bitmap bit was clear. An unsafe mapping exposed those bytes through
QEMU's guest-physical-memory read interface. After normalization, a new VM
read zero there, and the full RAM hash matched. Source processes were
terminated before restores. The probe does not boot a guest OS.

Unit tests also check that populated pages, firmware data, file length and
inode stay unchanged and that already-zero ranges are not rewritten.
Wrong-machine and truncated RAM-layout input is rejected before mutation.

## Full workload and repeated-save checks

The full workload uses the same one-vCPU, 1536 MiB RHEL q35 VM, guest assets,
1024 MiB application and direct Rust kata-agent calls as the
[previous comparison](SPLIT-FIRECRACKER.md). There is one NIC,
no balloon and guest disk flushes are honored. No OpenShell request or Kata
shim participates.

An earlier two-generation pilot preserved private RAM changes, a cleared MiB, open-file contents,
independent copies and all 1 GiB of application RAM after the second restore.
Its second complete checkpoint took 5.856 seconds. It copied zero RAM bytes
into a new file. It scanned 389,341,184 bytes of
zero-page ranges and needed no writes to them in that pilot. Preparing the
retained layout took 0.286 seconds.

The repeated experiment compares this path with fresh copying controls.
Each run adds a third save: restore generation two, make new private changes,
save before requesting a full application-RAM read, and verify generation
three. Both methods run the same extra checks. Three warm pairs and three
cold-entry pairs completed, with method order alternated. The full workload
uses an extracted copy of the installed RPM's executable and matching RHEL
libraries inside the common test container. Its executable hash is unchanged.
Generation two is the save after the first restore and private changes;
generation three is the next save and restore.

## Repeated measurements

Medians in seconds, three runs per cell:

| Measurement | Retain RAM, warm | Copy RAM, warm | Retain RAM, cold entry | Copy RAM, cold entry |
|---|---:|---:|---:|---:|
| Second complete checkpoint | 5.763 | 7.263 | 6.366 | 8.157 |
| Restore second checkpoint to checked reply | 0.586 | 0.574 | 1.629 | 1.639 |
| Third complete checkpoint | 5.644 | 6.853 | 8.053 | 9.413 |
| Restore third checkpoint to checked reply | 0.577 | 0.572 | 1.682 | 1.730 |

Second-save warm ranges were 5.718–5.787 seconds retained and 7.109–7.477
copied. Cold-entry ranges were 6.278–6.405 and 8.103–8.232 seconds.
Restore times remain close in this small sample. First-save
and initial-restore paths are unchanged by this experiment.

The second save follows a reference clone's full application read on both
methods. The third save differs: after building the reference hash, the
test evicts the second snapshot's files before loading the saving VM in
the cold-entry case. That VM requests at most 2 MiB of application data
before saving again. This QEMU Full migration save then reads the remaining RAM.
This exposes a larger cold-input cost than the second-save test. The
8.053-second result must not be hidden behind the faster second-save number.

Cold entry means evicted and checked snapshot file pages. It is not a
global cache drop or a completely cold block device; the loop image's
backing-file cache can remain warm. All runs passed resource validation.
Host CPU idle was 91.0–95.0%, with no CPU-quota throttling, memory-limit
events or overlapping test workloads.

## Why the complete save improved

Warm phase medians, seconds. Component medians do not sum exactly to the
median complete time.

| Second-save phase | Retain RAM | Copy RAM |
|---|---:|---:|
| QEMU migration save | 1.689 | 1.654 |
| Normalize zero slots / copy populated RAM | 0.268 | 0.955 |
| Delete temporary full migration file | None | 0.170 |
| Final file sync | 0.653 | 1.286 |
| Integrity sealing | 2.588 | 2.678 |

The QEMU capture itself did not get faster. Keeping its output removes
the full RAM copy and temporary-file deletion. The final sync also costs
less in these runs. Source-process exit stays near 1.9 seconds warm and
2.5 seconds cold entry on both methods. File-cache memory can remain after
process exit; neither that milestone nor low process PSS proves capacity.

This remains a Full RAM snapshot. It does not introduce RAM deltas, remove
integrity sealing or make the complete durable save sub-second. The memory
sampler's 30-second window runs after the first, flat-file restore. It is
not a separate sustained-memory measurement of the new retained layout.

## Comparison with Firecracker

The preceding [matched QEMU/Firecracker series](SPLIT-FIRECRACKER.md)
measured Firecracker's second complete save at 5.617 seconds warm and
6.223 seconds cold entry. The new QEMU values, 5.763/6.366, are close to
those references for this workload. Firecracker was not rerun in the new
paired series; the fresh paired control is QEMU's copying path.

There is no equivalent Firecracker third-cold-save measurement here.
Do not claim equal performance for all repeated cold saves. A matched
Firecracker test with that same unread-RAM cache sequence remains open.

## A test-clock error found by the third checkpoint

The first extended run passed its full RAM hash but failed a clock assertion.
The test combined a reference clone's full RAM hash with that clone's clock.
The actual source VM had been restored later and had a different elapsed-time
history. Its monotonic clock, the VM's elapsed-time clock, was 12.047 seconds; the reference clone's was
14.245 seconds. Those are separate VM timelines.

We replayed the exact preserved snapshot with read-only, pinned fs-verity
files. It restored at 12.579 seconds, ahead of its source, and all 1 GiB
matched. The old assertion failed; the assertion using the actual source
clock passed. The fix keeps source clocks, counters and file state, taking
only the full RAM hash from the reference clone. Clock checks remain strict.

Failed sample replies are now recorded before assertions so that a failure
does not discard the evidence needed to diagnose it. The failed run and
replay remain separate from the repeated timing series. This was a test
expectation error, not evidence of a QEMU or Kata clock regression.

## Records

The records and source archives are under
`tools/qemu-prototype/results/offset-ram-20261201/`. The native probe,
two-generation pilot, clock failure, replay and corrected repeated series
have separate outputs. `summary.json` preserves every accepted run, paired
differences, medians and ranges. `summarize_offset_series.py` validates and
regenerates those statistics. Failed samples are not included. The failed
snapshot filesystem image remains on the host for replay; the raw archive
contains its records, not that large filesystem image.

The successful series uses `runner-v5`, `comparison-v2` and the `yow`,
`ycw`, `yoc`, `ycc` run names. Earlier source archives and the clock replay
are retained. No production OpenShell code has been changed.
