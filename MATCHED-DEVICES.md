# Matching devices before comparing memory use

QEMU and Firecracker now have close first-response times in a comparison with
one network card on each VM, no memory balloon, and guest disk flush requests
enabled. They differ in RAM after that response: at 30 seconds, QEMU used
about 1,196 MiB of resident process RAM, versus 63 MiB for Firecracker. These process counts
do not establish whole-worker capacity.

These are real KVM VMs with the Rust kata-agent and an OCI test container.
The runner calls the agent directly. It does not use the Kata shim, Agent
Sandbox or OpenShell. Each VM has one vCPU, 1.5 GiB RAM, the same kernel and
system image, a private 512 MiB container disk, and 1 GiB of known application
data in RAM. The first response checks 64 KiB. A later check reads all 1 GiB.

## Timing with the new profile

Both VMs have one virtio network card. The guest must list it before saving
and after restoring. The host endpoint is a private TAP, a virtual Ethernet
connection, without an IP address or network traffic. Neither VM has a
balloon device, which lets a guest return memory to the host. QEMU uses
`cache.no-flush=false`; Firecracker uses `cache_type=Writeback`. These options
allow the guest to ask storage to finish writes. Power-loss recovery remains
untested.

QEMU still uses the experimental connection-reset patch and the private-disk
cache setting. It has a virtio console; Firecracker uses a serial console.
Their host-to-guest connections and device implementations also differ.

Each cache condition has 30 complete accepted pairs. A pair contains one run
of each VMM. All 122 attempted VMs passed their application-state checks.
One warm QEMU timing failed the host-idle rule, so an extra pair replaced it.
Its successful Firecracker partner remains in the data but is outside this
120-run table. All values are p95 seconds, the time by which at least 95% of
the selected runs completed.

| Saved files | VMM | Complete checkpoint | First small response | Full 1 GiB check |
|---|---|---:|---:|---:|
| Warm | QEMU | 5.348 | 0.612 | 2.875 |
| Warm | Firecracker | 5.206 | 0.588 | 2.660 |
| Cold | QEMU | 5.304 | 1.535 | 4.000 |
| Cold | Firecracker | 5.236 | 1.787 | 4.912 |

Warm means the saved files were cached in host RAM. Cold means those files
were removed from that cache and checked before restore. Other assets stayed
cached. Restore starts before making the private disk copy and starting a new
VMM process. [Method](METHOD.md) defines the full sequence and timer boundaries.

Median first response was 0.587 / 0.545 s warm and 1.433 / 1.600 s cold for
QEMU / Firecracker. No accepted QEMU restore retried its first agent request.
Changing the device and disk settings together does not identify the cost of
each setting. These results describe this profile on this host.

## Why saving still takes about five seconds

The recorded phases put about 2.6–2.7 seconds, roughly half the complete save,
in sealing the saved files with Linux fs-verity integrity checks. Saving VM
state takes about 1.5–1.8 seconds. Disk copies, syncing files and ending the
source process add time too. These are wall-clock phase measurements; they
do not separate CPU work from storage waits within each phase.

Keep integrity work in the complete-save timer. Faster checkpoint storage
and sealing need a separate comparison that preserves the same guarantees.

## Memory test

A separate pilot samples memory after the first small response, then at
0.25, 1, 5 and 30 seconds. No further requests run during the wait. The test
application's small file-writing heartbeat continues. The full 1 GiB check
runs afterward and must pass. This measures a lightly active synthetic
workload, rather than a real agent task or whole-worker capacity.

The source for QEMU Fast Snapshot Load starts a background thread that loads
all remaining pages. Firecracker's tested File mode maps the saved memory
file and loads pages as they are used. The pilot measures the resulting
memory behavior. Disabling QEMU's background thread alone would leave its
migration unfinished and change later checkpoint and file-lifetime rules.
The [source record](data/qemu-source-behavior.json) pins the inspected base
commit and file hashes; the tested build adds the private vsock reset patch.

PSS counts a process's resident RAM and divides shared pages among their
users. The test also records file-cache residency and the whole test
container's memory charges. Those counts overlap and must stay separate.
The scratch filesystem uses a loop-backed ext4 image; its cache and the
source-save cache also affect the container's charges. Use the later test of
concurrent restores from one shared snapshot to measure worker memory under a stated
budget.

## RAM after the first response

Five complete warm pairs and five complete cold pairs passed. Every later
full 1 GiB check passed. The table gives median VMM process PSS in MiB, before
that full read. It counts mapped resident process memory, not whole-node use.

| Observation after first response | QEMU warm | Firecracker warm | QEMU cold | Firecracker cold |
|---|---:|---:|---:|---:|
| First observation window | 401.1 | 49.5 | 187.2 | 49.3 |
| 0.25 seconds | 738.8 | 49.9 | 299.3 | 49.8 |
| 1 second | 1186.9 | 50.5 | 622.5 | 50.3 |
| 5 seconds | 1190.1 | 54.4 | 1190.2 | 54.2 |
| 30 seconds | 1196.3 | 62.5 | 1196.4 | 62.6 |

At 30 seconds, QEMU anonymous PSS was about 1,183 MiB in both cache
conditions. Firecracker anonymous PSS was about 20 MiB; about 43 MiB came
from mapped file pages. QEMU reported completed background loading by the
one-second sample in all warm runs and by the five-second sample in all cold
runs. Its 30-second PSS ranged from 1,196.2 to 1,196.7 MiB across both caches;
Firecracker ranged from 62.2 to 63.3 MiB.

Collection took 0.071–0.142 seconds per sample. The first sample starts near
the response but gathers its counters over that window. Counters collected
within a sample do not describe one exact instant while RAM loads quickly.
Writing the sample record took about 1 ms. Host pressure counters were
unavailable on this kernel and are recorded as missing. No swap, memory-limit
or out-of-memory event occurred in the accepted pilot.

This explains why close response times do not imply equal density. QEMU's
tested mode resumes early, then loads the remaining RAM into private memory.
Firecracker keeps most unused application pages in the saved file. The
process-memory difference is real for this synthetic workload. It does not
prove a ratio of supported sandboxes. Host file cache, shared pages, the
worker, storage and real agent behavior also count. In particular, the
loop-backed scratch filesystem and cache left by the source save affect
cgroup file charges. Keep those charges separate from process PSS.

The next density test restores 1, 2, 4 and 8 copies from one shared immutable
snapshot under a declared host-memory budget. Each copy gets private writable
disks and a separate connection identity. Measure whole-worker memory and
first-response latency, then repeat with a real agent action. Qualify CH
OnDemand before comparing its demand-paged path. QEMU's ownership advantage
remains, but memory capacity is an open selection gate.

The [data file](data/matched-devices.json) keeps the timing and memory runs
separate. Earlier setup attempts stopped on a missing tool, a disk-space
check and sampler bookkeeping errors. Their records remain in the laptop
backup. They are outside the reported comparisons.

The later [deferred-loading experiment](DEFERRED-LOAD.md) uses a private QEMU
patch and a newer probe. It keeps process RAM near 48 MiB and passes another
save/restore, but later full scans and the next save take longer. Keep that
four-lifecycle proof separate from this dataset and its timing statistics.
