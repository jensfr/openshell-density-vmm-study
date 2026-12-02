# Reflink and incremental snapshots

1 December 2026. Reflink works on virtlab2400's host XFS filesystem.
It does not work on the ext4 filesystem used by our snapshot tests.

| Filesystem tested | `cp --reflink=always` | Check |
|---|---|---|
| Host `/var`, XFS, `reflink=1`, 4096-byte blocks | Passed | Copy matched; changing the clone left the source unchanged |
| Private ext4 test image, verity enabled, 4096-byte blocks | Failed | `Operation not supported` |

The test used new 1 MiB files. It did not change existing snapshots. The
first small ext4 image used the default 1024-byte blocks and failed to
mount. The successful mount used 4096-byte blocks, matching the real
snapshot filesystem; the reflink result above comes from that mount.

## What reflink would change

A reflink creates a separate file that initially shares the source's disk
blocks. The filesystem copies a block when one file changes it. On XFS,
this gives us a candidate for avoiding full disk copies or for giving a
VM its own writable RAM file. It is not yet tested with our VM lifecycle.

The snapshot tests currently use ext4 for fs-verity, which checks file data
against a recorded hash tree as Linux reads it. A move to XFS needs an
explicit integrity design. Copying from ext4 to XFS also cannot use a
same-filesystem reflink. We must measure the complete pipeline.

Disk-block sharing does not by itself establish a memory-density benefit.
Reflink creates a different inode. We must measure its file-cache cost
against the current model, where clones map the same immutable RAM file.

## Incremental snapshots without reflink

Reflink is optional. An incremental snapshot can contain a base image plus
only the changes since that base:

- For disks, evaluate QEMU's qcow2 backing files or block backups with dirty
  bitmaps. A dirty bitmap records which disk blocks changed. Preserve guest
  flushing and container freeze rules when capturing the changes.
- For RAM, record changed pages and explicit zero pages, together with
  matching CPU/device state. Restore must find a page in the newest layer
  that supplies it, then fall back to older layers. Keep all required layers
  until no running VM or snapshot depends on them.

QEMU's block dirty-bitmap API covers disks. It is not an API for exporting
incremental guest RAM. Our current QEMU prototype still captures a full
RAM generation and has no persistent RAM-delta chain. The offline split
experiment removes the temporary conversion VM; it does not add incremental
RAM snapshots.

Finish that correctness and timing comparison before changing storage.
Then test XFS reflink and qcow2 as separate disk-copy experiments, with the
same integrity, durability and memory-accounting rules. A RAM-delta format
needs a separate design and recovery tests.

Records: `tools/qemu-prototype/results/direct-split-20261201/`.
Runners: `probe-reflink.sh` and `run-reflink-probes.sh` under
`tools/qemu-prototype/`.
