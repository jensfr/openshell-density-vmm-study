# Memory-density data

Updated 2 December 2026. The single-VM access matrix passed 72 groups. The full QEMU/Firecracker comparison then passed 108 groups, with three runs per condition. The VM tests call Rust `kata-agent` directly. They do not use the Kata shim, Agent Sandbox, OpenShell or an Agent Substrate worker.

The guest has one vCPU, 1536 MiB RAM, a 1 GiB synthetic application state, one NIC, no balloon and guest disk flushes enabled. Each concurrent group restores 1, 4 or 8 VMs from one shared immutable RAM template. Each clone gets private memory writes and a private disk. Restore verification runs sequentially after the measured group. This does not represent unrelated agents restoring separate snapshots.

## Full comparison

Every condition ran three times. Snapshot files were either cold or warm before restore. The direct-I/O loop fixture used a sparse ext4 filesystem in a file on XFS. The runner trimmed only that test filesystem between completed groups. QEMU and Firecracker used the same guest assets and virtual device profile.

The 8-VM checkpoint group was faster on QEMU in this series. QEMU medians were 26.765 seconds cold and 31.133 seconds warm. Firecracker medians were 36.927 seconds cold and 36.365 seconds warm. The 1-VM checkpoint group was close, with Firecracker about 0.3 seconds faster. Each timing includes concurrent Full snapshot save, source shutdown and snapshot sealing. It excludes the later sequential restore verification.

Cgroup memory after a 1 MiB scattered read stayed close. At 8 VMs, cold totals were 5.583 GiB for QEMU and 5.509 GiB for Firecracker. Warm totals were 6.350 and 6.318 GiB. The added cgroup memory from before restore was 5.517/5.468 GiB cold and 4.211/4.192 GiB warm. Warm snapshots already occupy host cache before restore, so show the pre-restore baseline and the later increase separately.

At 8 VMs, QEMU's anonymous cgroup memory was higher. Its median was 260 MiB cold and 233 MiB warm, versus 142 MiB and 130 MiB for Firecracker. File-cache totals differed by 8–20 MiB. Guest page maps also showed different resident mappings. These counters overlap and do not measure unique physical pages. Do not add PSS to file-cache bytes or sum guest mappings across clones.

The three-repeat medians and min/max ranges are in `data/memory-density-full-comparison.csv`. `data/memory-density-full-comparison.json` has the same values in JSON. `data/memory-density-full-groups.csv.gz`, `memory-density-full-timeline.csv.gz`, `memory-density-full-events.csv.gz`, `memory-density-full-phases.csv.gz`, `memory-density-full-io.csv.gz` and `memory-density-full-guest-pages.csv.gz` support detailed plots. The exact guest and storage profile is in `data/memory-density-full-config.json`. `data/memory-density-visualization.json` is the compact data source for the interactive comparison and guest-page map.

## Why the first pilot looked different

A single-run pilot showed QEMU using nearly 1 GiB less cgroup file cache than Firecracker. Its Firecracker setup left two full disk files in the runner after the base snapshot was made. Those files remained cached before restore. The measured increase from the pre-restore baseline was already close between backends, but the total looked misleading.

The corrected Firecracker test leaves an empty regular file at the saved disk path. Restore binds each clone's private disk over that path. The actual disk stays in the sealed snapshot. The corrected one-run test passed full restore and clone checks. The 108-group comparison uses this fixture. The earlier archives remain for diagnosis and must not be mixed into the final comparison.

## Limits and next step

These results come from one KVM host and a synthetic workload. They do not establish a maximum agents-per-node number, production p95, independent-snapshot density or an OpenShell request latency. Next, test concurrent restore of distinct snapshots and then one real OpenShell agent action. Keep warm cache, cold cache, pre-restore baseline, cgroup delta, anonymous memory, file cache, guest maps and checkpoint phases separate in any visual.

All raw run archives, source versions and checksums are under `tools/qemu-prototype/results/access-density-20261202/`. A verified laptop copy is under `~/tmp/openshell-density-vmm-study/access-density-20261202/`.
