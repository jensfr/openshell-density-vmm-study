# Ten repeated QEMU checkpoints

3 December 2026. A single q35 VM ran a Kata-agent container with 1 GiB of checked application RAM. The runner saved it, stopped the source QEMU process, restored in a new process, changed and cleared pages, then saved again. It repeated this through ten checkpoints. It also checked parent snapshots and independent writable clones. All three sequences passed those correctness checks.

The experiment used XFS reflinks for saved RAM. A later checkpoint retained the prior RAM file and saved CPU/device state plus a private disk. Its fast timing excludes file fsync, a full integrity hash, sealing and trusted publication. These are **lab save times**, not a suspend latency for OpenShell or a production checkpoint.

| One ten-checkpoint sequence | Warm, 16 GiB limit | Warm, 32 GiB limit | Cold entry, 32 GiB limit |
| --- | ---: | ---: | ---: |
| First save, including full RAM | 1.964 s | 1.981 s | 1.934 s |
| Later saves, cycles 2–10, median | 0.595 s | 0.608 s | 0.544 s |
| Later saves, range | 0.506–0.984 s | 0.541–0.630 s | 0.522–0.598 s |
| Cgroup memory peak | 16.00 GiB | 21.86 GiB | 20.34 GiB |
| `memory.max` events | 1 | 0 | 0 |
| OOM or CPU throttle events | 0 | 0 | 0 |

The 16 GiB run hit its cgroup limit even after the runner deleted temporary RAM clones. File cache held most of its memory at the end. The 32 GiB runs avoided the limit. At their last samples, the cgroup held 20.11 GiB of file cache in the warm run and 18.60 GiB in the cold-entry run. These are test-container totals, including cached snapshot and disk files, not the VM process alone.

Cold entry means the named snapshot files had no resident pages in the Linux host file cache before each restore. One disk-file eviction took a second attempt; the runner recorded the retry and verified zero resident pages. The host stayed up, and lower storage caches were not cleared. Warm and cold here each have one sequence. Their timing difference is not a latency distribution.

[Every save time](data/reflink-ten-cycle.csv) is included. The full raw archives and the runner source are SHA-256 checked on the test laptop. They include host details, so they are kept outside this public repository. Next, measure a durable, integrity-checked publication path on the same filesystem before making a suspend-time claim.

The later [sync, hash and restore-verification experiment](INTEGRITY-LAB.md) measures the missing work separately.
