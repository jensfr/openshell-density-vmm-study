# QEMU file-mapped restore: source and archive research

27 November 2026. Source and public mailing-list research. No new VM runs
or performance results belong to this note. The later
[warm/cold lifecycle pilots](QEMU-FILE-MAPPING-RESULTS.md) passed, including
a second file-mapped generation. The sections below retain the pre-test
reasoning and experiment design.

Test QEMU's existing VM-template path before writing another RAM loader.
It uses the same basic mechanism as Firecracker File restore: map a saved
RAM file privately and let Linux load pages when accessed. Guest writes
create private copies, leaving the saved file unchanged. Linux can also
read nearby file pages ahead of demand.

This avoids handing each missing page to QEMU's userfaultfd handler for a
read and copy. It still has kernel page faults, disk reads and copy-on-write
costs. At this review stage we had not measured it with our guest.

## What the archive search found

| Date | Discussion | What it establishes |
|---|---|---|
| June 2019 | Peng Tao, [allow private destination RAM with x-ignore-shared](https://www.mail-archive.com/qemu-devel@nongnu.org/msg624138.html) | QEMU added a shared-source, private-destination RAM path for Kata VM templates. The example saves CPU/device state separately and starts multiple new VMs from one RAM file. |
| July 2023 | Thiner Logoer and David Hildenbrand, [read-only files for private mappings](https://www.mail-archive.com/qemu-devel@nongnu.org/msg978354.html) | The author explicitly cites Firecracker's snapshot model and reports a QEMU experiment using separate RAM and guest-state files. The review discusses file permissions and memory discard. |
| September 2023 | David Hildenbrand, [memory-backend-file improvements and VM templating](https://www.mail-archive.com/qemu-devel@nongnu.org/msg986509.html) | Adds the `rom` option so a read-only file can supply writable private guest RAM. The resulting VM-template documentation is in our QEMU checkout. |
| May 2025 | Peter Xu, [reply about repeated snapshot restore](https://www.mail-archive.com/qemu-devel@nongnu.org/msg1113922.html) | Suggests `x-ignore-shared` plus `MAP_PRIVATE` for repeatedly starting from a saved RAM file. This was advice for a fuzzing use case, not a measured OpenShell result. |
| June to August 2026 | Aadeshveer Singh, [Fast Snapshot Load](https://www.mail-archive.com/qemu-devel@nongnu.org/msg1216201.html) | Describes the separate UFFD path we tested: demand faults plus a background thread that eventually loads all RAM. |

The Fast Snapshot Load review also addresses our repeat-checkpoint problem.
Fabiano Rosas [asked what happens when another save starts before loading
finishes](https://www.mail-archive.com/qemu-devel@nongnu.org/msg1202918.html).
Aadeshveer [answered that it is rejected while incoming migration remains
active](https://www.mail-archive.com/qemu-devel@nongnu.org/msg1203604.html).
Peter Xu [asked the documentation to avoid calling all loading
on-demand](https://www.mail-archive.com/qemu-devel@nongnu.org/msg1210258.html),
because the background thread is eager.

A [November 2026 follow-up](https://www.mail-archive.com/qemu-devel@nongnu.org/msg1243173.html)
proposes moving the postcopy-active state transition to the callback that
starts the VM. This is related lifecycle work, not evidence that private
file mapping or our vsock reset repair is covered by that patch. Its merge
status was not checked in this research.

Searches covered `fast snapshot load`, `mapped-ram` with `mmap`, snapshot
with `MAP_PRIVATE`, Firecracker with snapshot, lazy with mmap, and the
template patch titles. The Mail Archive supplied the messages; Patchew
confirmed the Fast Snapshot Load series. Lore returned HTTP 403. This is
a targeted search, not proof that no other proposal exists. Archive copies
are retained under `tools/qemu-prototype/research/qemu-devel-file-mapping-20261127/`.

## What QEMU already supports

QEMU commit `a7ae6d28cc50d93ca12fdc82f5cbbaeee04285b4` contains
[`docs/system/vm-templating.rst`](https://www.qemu.org/docs/master/system/vm-templating.html).
Its template configuration gives us this starting point:

- Source: `memory-backend-file,share=on`, so guest writes reach its RAM file.
- Restored VM: `share=off,readonly=on,rom=off,prealloc=off`. The file stays
  read-only; the VM can write private copies of its pages without loading
  the whole file at startup.
- CPU/device state: save and restore separately with migration and
  `x-ignore-shared`. The file-backed main RAM is already in the RAM file.

`readonly=on` alone is insufficient: without `rom=off`, QEMU treats the
mapping as read-only guest memory. Keep the RAMBlock identity and machine
configuration consistent. The current `microvm` machine accepts a memory
backend; this investigation does not require changing to q35.

Commit `b17fbbe55cba95ad323b27c2f9f3e22eb6364d4b` added private destination
RAM support in 2019. `migrate_ram_is_ignored()` still tests whether RAM is
shared, but that does not mean the destination must also be shared. The
incoming parser permits this transition. Checking only the outgoing
predicate would miss an existing QEMU feature.

This template mechanism is distinct from Fast Snapshot Load. Our current
`mapped-ram` snapshots contain a bitmap and page array; enabling that format
does not cause QEMU to map the array as guest RAM. The ordinary loader copies
it, and Fast Snapshot Load uses UFFD. CPR shares some building blocks but
does not by itself establish our repeated, durable checkpoint contract.

## What remains to prove

The first template can hold RAM in a shared writable file. Once restored
with private mappings, new guest writes no longer update that file. Keeping
the original RAM file and saving only devices again would lose those writes.

A normal full migration save includes private RAM because it is not an
ignored shared block. Test that as the first correctness control. It can
fault in unread pages and produces a normal migration snapshot, so it does
not alone give us another directly mappable RAM file. Repeated file-mapped
restore needs a defined way to produce the next RAM file and matching
CPU/device state, with its complete save and sealing cost measured.

Do not directly map arbitrary `mapped-ram` page arrays. In `save_zero_page()`,
a zero page clears a bitmap bit without necessarily overwriting older file
bytes. An exporter must write zeros or create holes for those entries.
Device initialization can also write RAM before incoming state is loaded;
verify that our boot configuration does not leave changed bytes in a restored
private mapping. A loader change is justified only if these tests find a
gap in the existing path.

The [discard review](https://www.mail-archive.com/qemu-devel@nongnu.org/msg970662.html)
and current template documentation identify other limits: vhost-user needs
shared writable RAM; balloon discard, free-page reporting, virtio-mem and
postcopy live migration conflict with this template configuration. Keep our
current block disk, one NIC and no-balloon profile. Pin immutable snapshot
files for the VM's lifetime. Include file I/O failures and failed-restore
cleanup in qualification.

## Next experiment

1. Adapt the existing runner to the documented shared-source/private-restore
   path. Keep microvm, qboot, KVM, kata-agent and the measured device profile.
   Disable postcopy for this lane. Retain the experimental vsock reset gate
   so a transport change does not confound the memory comparison.
2. Freeze workload containers, stop and quiesce the VM, save CPU/device state
   with `x-ignore-shared`, and preserve RAM and private disk contents together.
   Flush the files and end the source process. Seal all files, then publish.
   Record source file writeback too; storing RAM in a file can move work
   earlier in the lifecycle. A tmpfs-only run is not a durable cold test.
3. Restore a new QEMU with the RAM file mapped privately. Repair guest time
   and entropy before thawing workloads. Check a small response, then idle
   memory, sequential reads, sparse reads and random reads. Keep two clones
   alive together, change their data independently and verify the base file
   stays unchanged.
4. Save again after private writes, including nonzero-to-zero changes, while
   some original pages remain unread. Restore that full checkpoint and check
   both changed and untouched data. Then qualify a second generation that
   also restores through a file mapping. Do not count an eager second restore
   as proof of a repeated lazy lifecycle.
5. Compare with Firecracker File under the same warm/cold rules. Measure
   first response, later requests, full save, storage I/O and whole-worker
   memory. Count or remove the loop filesystem's second cache layer. Run
   correctness pilots before 30-pair timing and concurrent-VM capacity tests.

Keep bounded 16/64 KiB read-ahead for QEMU's UFFD path as a fallback experiment.
It is no longer the first change to test. Neither this research nor the
23-second diagnostic request sequence establishes a new resume time or a
QEMU/Firecracker capacity comparison.
