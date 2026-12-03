# Eight separate saved states

3 December 2026. The [shared-template test](MEMORY-DENSITY-DATA.md) let eight
VMs restore from one RAM snapshot. This test starts each VM from a fresh boot,
changes every page of its 1 GiB application state with a different tag, and
saves a separate RAM and disk state. It asks how that more realistic layout
changes time and host memory. It is still a synthetic workload, not an
OpenShell request or an agents-per-node measurement.

The test host ran RHCOS 9.8 with OpenShift 4.22 and kernel
5.14.0-687.55.1.el9_8.x86_64. Its Xeon Gold 5512U had 28 cores and 56
threads in one NUMA node. The host had about 249 GiB RAM and no swap. The
Podman runner was limited to CPUs 0–15 and 48 GiB RAM. The host `/var` was
XFS. The snapshot test used an ext4 image file on XFS, mounted through a
direct-I/O loop device to use fs-verity. QEMU was a RHEL 10.1.0 scratch build
with two bitmap fixes; Firecracker was v1.18.0.

The guest had one vCPU, 1.5 GiB of RAM, one network card and one private disk.
Rust kata-agent controlled the container directly. No Kata shim or OpenShell
service ran. Each VM read 1 MiB of scattered pages after restoring, changed
RAM and disk state, then made a complete checkpoint. A new process restored
and checked each resulting checkpoint. The source processes had exited before
the checkpoint timer ended. Each backend ran three groups of 1, 4 and 8 VMs
for warm and cold-entry snapshots, for 18 groups per backend. The two
backends ran in separate batches on the same host. Cold entry evicted the
named snapshot files from the host page cache before each measured group.
It does not mean the physical storage device was cold.

| Eight VMs, median of three runs | QEMU | Firecracker |
| --- | ---: | ---: |
| Cold entry, all checked replies | 12.49 s | 11.86 s |
| Cold entry, all Full checkpoints complete | 32.76 s | 45.56 s |
| Cold entry, cgroup memory after access | 14.66 GiB | 14.44 GiB |
| Warm, all checked replies | 1.09 s | 1.01 s |
| Warm, all Full checkpoints complete | 31.67 s | 38.55 s |
| Warm, cgroup memory after access | 20.47 GiB | 20.36 GiB |

The event timestamps show when the first VM answered, before the last
one. Cold-entry first replies had medians of 9.53 s for QEMU and 10.09 s for
Firecracker. The median gap until the last reply was 3.04 s and 2.09 s.
Most of the group time therefore passed before *any* VM answered. The
current records do not isolate the cause. The 36 individual group records
are in `data/distinct-first-last-replies.csv`.

The cold-entry first-reply ranges overlap: 11.81–12.57 s for QEMU and
11.81–12.59 s for Firecracker. Three runs support a median and min/max, not a
p95 claim. QEMU completed the eight-VM Full checkpoint sooner in these runs.
Firecracker used about 0.22 GiB less cgroup memory at cold entry and 0.11 GiB
less with warm files. These totals include file cache and test machinery.
They do not describe the VM process alone.

Separate saved files changed the memory picture. The earlier eight-VM
shared-template test measured 5.58 GiB for QEMU and 5.51 GiB for Firecracker
after access at cold entry. This test measured 14.66 and 14.44 GiB. File cache
accounted for 14.32 and 14.16 GiB in this test's cold-entry cgroup readings.
The warm cgroup totals were higher because snapshot pages were present before
restore. Growth from the pre-restore baseline was 4.21 GiB for QEMU and
4.19 GiB for Firecracker at eight VMs. The total and baseline growth answer
different questions.

The result files include all 36 group records, resource samples, phase timing,
storage I/O and guest-page maps. The exporter checked eight different guest
nonces, full-RAM hashes and sealed RAM roots for each backend. All checkpoint
restores passed. The laptop backup includes the runner, six raw-record
archives, host details and a SHA-256 manifest. Snapshot images themselves are
not in that archive. Its SHA-256 is
`19055f091d44e14d1dd7bc65bf8e57cd5e191dcd8c9b06de9bc14641598f87dd`.

See `data/distinct-comparison.csv` for the 1-, 4- and 8-VM medians, ranges
and sample counts. The `data/distinct-qemu-*` and `data/distinct-firecracker-*`
files hold the individual observations. The warm and cold tests ran in
separate series. The earlier shared-template figures do not form paired runs
with these results.
