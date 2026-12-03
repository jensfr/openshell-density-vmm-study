# The integrity cost after repeated QEMU restores

3 December 2026. One q35 VM ran a Kata-agent container with 1 GiB of checked application RAM. We repeated save, source-process shutdown, fresh-process restore and guest-state checks through ten checkpoints. Each run kept the same device profile and a 32 GiB test-container limit. These are single sequences, not p95 results.

| Later saves, cycles 2–10, median | Warm files | Cold-entry files |
| --- | ---: | ---: |
| Fast XFS reflink lab, no sync or hash | 0.608 s | 0.544 s |
| File sync, SHA-256 and directory sync | 3.394 s | 3.439 s |
| Of that: full-file SHA-256 | 2.651 s | 2.710 s |
| Of that: file sync | 0.153 s | 0.156 s |

The second row also writes a manifest, renames the checkpoint directory and syncs its parent. Both ten-cycle runs passed full guest RAM, zero-page and independent-clone checks. Neither hit a memory limit, OOM or CPU throttle event. The fast and sync-and-hash numbers came from separate runs. The [per-cycle save phases](data/integrity-lab.csv) show the spread.

**This is still an untrusted lab checkpoint.** Its hash list and manifest live beside writable snapshot files. A caller would need to pin the manifest digest in trusted metadata. Even then, a full hash checked before VM startup reads the entire RAM and disk files. It also does not stop a writer from changing an XFS file after the check. An immutable, authenticated backing store must protect reads while the VM runs.

We tested that preflight cost in two three-generation sequences. Both restored and checked the guest state. The first complete verification took 2.553 s with warm files and 3.180 s with cold-entry files. Five verification phases per condition had medians of 2.653 s and 2.949 s. In the cold sequence, a second clone used cache populated by the first, so the five phases are not independent cold trials. [Every verification phase](data/restore-verification.csv) is recorded. A damaged reflink copy failed verification; the original passed again. This test proves detection before VM startup, not protection from later writes.

On the tested XFS mount, enabling fs-verity on a disposable file returned `ENOTTY`. This is a host-specific result. A controlled exception after directory rename but before parent sync left no final or partial checkpoint and no VM process. It did not simulate power loss. A product restore must ignore any checkpoint without a trusted receipt, even when a directory survived a crash.

The next design choice is a backing store that checks pages as they are read. A full preflight hash gives up the cold lazy-restore benefit. We need to test a protected source and its writable RAM-clone path together, then repeat the complete save and restore comparison.
