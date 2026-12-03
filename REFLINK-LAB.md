# QEMU RAM reflink lab, before integrity and durability

3 December 2026. A one-VM q35 test gave every restore a separate writable XFS
reflink of the saved RAM file. Linux copy-on-write kept unchanged disk blocks
shared. The runner used QEMU's `x-ignore-shared` migration capability to save
CPU and device state without exporting the 1.5 GiB of shared guest RAM again.
This is a lab-only path. Its checkpoint directory is not a trusted or durable
product checkpoint.

One warm and one cold-entry run passed. Each run made three checkpoints and
restored the second and third generations in fresh QEMU processes. A Rust
kata-agent controlled the same 1 GiB OCI test workload used in the prior
comparison. The test changed 2 MiB of application RAM, zeroed 1 MiB, wrote a
private guest file, and then verified all 1 GiB. Two independently restored
clones did not overwrite each other. SHA-256 comparisons found both earlier
RAM, disk and VM-state files unchanged after the later clone saved. Each
VM-state migration file was about 5.58 MB; the RAM file remained a 1.5 GiB
logical file with shared XFS extents.

| Single lab run | Warm | Cold entry |
| --- | ---: | ---: |
| Second save, freezer through disk copy | 0.570 s | 0.570 s |
| Third save, freezer through disk copy | 0.542 s | 0.562 s |
| QEMU migration of CPU/device state | 0.061 s | 0.062 s |

**Do not compare 0.56 s with the previous 8.05 s complete cold checkpoint.**
This lab did not sync and seal RAM, CPU/device state and disk with fs-verity.
It did not test power-loss recovery or snapshot publication. The previous
checkpoint included those steps and used an ext4 snapshot filesystem. The
lab used XFS directly. This test proves the save/restore and isolation path,
not a production suspend time or density gain.

The next check is the retained-RAM format with a nonzero file offset. Then
measure sync, integrity, publication, storage blocks and host file cache under
the same conditions. XFS needs an integrity design before a fair comparison
with the old ext4 checkpoint path. A multi-VM run must use distinct saved
states, not one shared RAM template.

The checked source archive SHA-256 is
`ad9d4b902674769791cb67a9c8c9d3ca2f2a8e2dd74fc81fb84b9e100929bf30`.
The warm/cold record archive SHA-256 values are
`0a7342a290cc8d67ce8f0975eeb1fa6074c1fa33773a4f5b276ac2df4f8f78ef`
and `0990091d2bd091f1484554bc10bbd956ed2f5d3c68f908216c7aac1f9dc0fdd4`.
Raw archives and the XFS extent listing are backed up locally. The derived
per-phase values are in `data/reflink-lab-pilots.json`.
