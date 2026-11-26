# QEMU RAM loading on demand

The private QEMU experiment can keep unused application RAM unloaded while
the VM runs. Its first complete warm lifecycle kept about 48 MiB of process
RAM after 30 seconds, then passed another save/restore and the full original
1 GiB hash. This result uses a private patch. It does not measure OpenShell
worker capacity.

All four lifecycles passed, warm and cold with each loading mode. Keep this
pilot separate from the earlier 30-pair timing comparison. The new test uses a
newer probe in its own OCI disk. QEMU, its devices, the VM size and the Kata
agent image are pinned. Both loading modes use the same new probe and disk.

## What changed

QEMU Fast Snapshot Load normally starts the VM early, then loads all saved
RAM in the background. The earlier test reached about 1,196 MiB of process
RAM after 30 seconds. Firecracker's tested file mapping stayed near 63 MiB.

The private patch delays QEMU's background loader. Linux userfaultfd tells
QEMU when the guest touches an absent memory page, and QEMU reads that page
from the snapshot. Incoming migration remains active and the snapshot files
stay open. Before another checkpoint, the runner pauses the containers,
stops the VM, starts the background loader and waits for all pages. It then
saves a complete new snapshot and ends the source process.

The extra loading time counts as part of that next save. This experiment
does not save directly from pages that remain unloaded.

## Results

One complete lifecycle per row, four restores in each. These are individual
observations, not medians or p95 results. The response and PSS columns use
the first restore. PSS is proportional set size, which counts resident
process pages and divides shared pages among their users.

| QEMU loading mode | Snapshot files | First response, s | PSS after 30 s, MiB | First complete save, s | Second complete save, s | Drain within second save, s | RAM scan after second restore, s |
|---|---|---:|---:|---:|---:|---:|---:|
| Deferred background loading | Warm | 0.684 | 48.4 | 5.338 | 6.126 | 0.886 | 19.801 |
| Deferred background loading | Cold entry | 1.670 | 48.1 | 5.477 | 8.153 | 2.797 | 22.080 |
| Normal background loading | Warm | 0.557 | 1196.2 | 5.505 | 5.255 | 0.004 | 4.431 |
| Normal background loading | Cold entry | 1.341 | 1196.3 | 5.513 | 5.362 | 0.004 | 4.488 |

Normal loading continues in the background while the guest runs. The drain
command in that mode only confirms completion and disables incoming
postcopy; RAM has already loaded. With deferred loading, the drain first
loads the missing pages. The second save includes that time. The retry after
terminating a deferred VM also passed the full scan, in 22.810 seconds warm
and 22.865 seconds cold.

Warm means the snapshot files were cached in host RAM. Cold entry means their
file pages were evicted and checked before each restore. It does not mean
that every host or storage cache was cold. The tests used an otherwise idle
Podman test environment. Host CPU idle was checked in the records.

PSS excludes some worker and file-cache costs. Peak runner memory charges
were 10.34 to 11.15 GiB, including two snapshots, private disks, caches and
the loop-backed test filesystem. Each runner had a 16 GiB limit. No
memory-limit event, OOM kill or swap occurred. Do not add PSS to cgroup
charges or derive a sandbox-capacity ratio from this pilot.

The full validation reads growing prefixes of 64, 128, 256, 512, 768 and
1,024 MiB. Each hash matches its reference from before the first save.
The last request checks the original full 1 GiB hash. The scan timer includes
repeated reads of earlier prefixes. It is not the single-request timer from
the older Firecracker comparison.

## What the lifecycle checked

- The VM answered while background loading remained deferred for 30 seconds.
- The runner changed a file and memory counter, saved again before reading
  all saved application RAM, and ended that VM process.
- A new process restored that second snapshot. The updated file, counter,
  open file descriptor and all original application RAM passed their checks.
- A separate restore ended while RAM remained unloaded. Another VM restored
  the same snapshot with the same vsock connection identity and passed the
  full checks. Cleanup required no forced kill.
- The private drain command rejected a running VM and a VM without a deferred
  restore. The runner checked container pause state and time, reseeded the
  guest's random generator while containers remained paused, and checked
  the matched NIC during restore.

These are real KVM VMs with the Rust kata-agent called directly. There is no
Kata shim, Agent Sandbox or OpenShell request in this test.

## Failures retained

The first attempt reached an 8 GiB test container limit. A repeat with 16 GiB
and no limit events exposed the guest's `i/o timeout`: its full-RAM read
finished too late to send a reply within the probe's deadline. QEMU did not
crash. Reading smaller sections made data validation possible and exposed
the cost of faults on previously unused memory.

The guest records its timestamp before hashing RAM. A slow read also
exposed a test clock check that compared this earlier timestamp with reply
receipt. The test now checks the request interval. The short first response
keeps the original clock-freshness check. Raw records retain failed attempts
and runner versions; they are excluded from the tables.

## Meaning for OpenShell density

QEMU can keep its process RAM low with this patch and still save again. The
warm and cold pilots also show a cost: later reads of unused memory take longer, and
the next full save must first load the missing pages. A small first response
does not measure a completed agent action.

Profile the demand-read path before changing its page-loading policy. Then
test bounded read-ahead under the same memory budget. Compare QEMU,
Firecracker File and CH OnDemand with shared snapshots, concurrent VMs and
real agent actions. Keep snapshot leases until dependent VMs finish, and
test missing pages, I/O errors, cancellation and host recovery before worker
integration.

See the [individual pilot records](data/deferred-load.json) and the
[private patch](qemu-deferred-load.patch). The patch adds to the earlier
[vsock reset patch](qemu-vsock-reset-gate.patch), on QEMU commit
`a7ae6d28cc50d93ca12fdc82f5cbbaeee04285b4`.
Binary SHA-256: `439c0eb1c323f12a0364d5ad4e224a4472a0960f27c8e7a2cef560d0cb89a9c8`.

## Recheck the published counters

Run `python3 data/check_deferred_load.py` from this repository. It checks the
exported lifecycle and timer fields. The raw-data exporter checked the RAM
hashes, snapshot cache state, asset pins, NIC/flush profile and memory-limit
records before export. The raw backup contains 460 passed-run record files,
plus failures, exact commands, build logs and immutable runner versions.
No guest RAM or disk files are published.
