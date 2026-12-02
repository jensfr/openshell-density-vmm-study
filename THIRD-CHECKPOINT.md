# Firecracker third checkpoint after a brief wake-up

2 December 2026. Six Firecracker lifecycles passed, three with warm snapshot
files and three with cold-entry files. Each lifecycle saved and restored the VM
three times. The third cold complete checkpoint took a median 7.997 seconds.
QEMU's earlier retained-RAM series measured 8.053 seconds for the same sequence.
The slower third cold save is present on both Full-snapshot paths.

These are new Firecracker runs compared with earlier QEMU measurements, not a
fresh interleaved QEMU/Firecracker series. The guest assets, runtime image,
virtual CPU count, RAM, device profile and publication rules match. Three runs
per condition support medians and ranges, not tail-latency or capacity claims.

## What the test does

The application holds 1 GiB inside a VM with one virtual CPU and 1536 MiB RAM.
Both backends have one network card, no balloon, and guest disk flushes enabled.
The runner talks directly to Rust kata-agent. There is no Kata shim, Agent
Sandbox or OpenShell integration.

The third checkpoint tests an application that wakes briefly and sleeps again:

1. Restore the second snapshot into a reference VM. Change 2 MiB, including
   zeroing 1 MiB, write a file, and calculate the expected full-memory hash.
2. End that reference VM. Warm or evict the three named snapshot files. Check
   file-page residency with `mincore` before starting the saving VM.
3. Start a fresh VM from the second snapshot. Apply the same small changes.
   Application requests verify at most 2 MiB before saving. They do not read
   the full 1 GiB. Linux readahead and guest kernel activity can read more.
4. Freeze the application through kata-agent, pause Firecracker and create a
   **Full** snapshot with `sync_snapshot_files=true`. Destroy that VM process.
5. Copy the workload disk, flush the files, enable fs-verity and publish the
   completed snapshot directory. The full checkpoint timer covers all steps
   from freezing through publication.
6. Restore the third snapshot into another fresh process. Verify zero pages,
   all 1 GiB of application memory, disk changes, counters, source clocks and
   workload freezing during repair. Verify the original snapshot is unchanged.

A separate reference VM supplies only the expected full RAM hash. Clock,
file and counter expectations come from the VM that actually saves. The
reference hash is calculated **before** cold-file eviction, so it cannot warm
RAM for the third saving VM afterward.

Cold entry means zero resident pages in the three named snapshot files. It does
not mean the physical storage device or the loop backing-file cache is cold.
The test does not drop the global host cache.

## Results

Seconds, medians of three runs per cell. QEMU uses the retained mapped-RAM
path; Firecracker uses native File restore and Full snapshots.

| Measurement | QEMU warm, earlier | Firecracker warm, new | QEMU cold entry, earlier | Firecracker cold entry, new |
|---|---:|---:|---:|---:|
| Second complete checkpoint | 5.763 | 5.517 | 6.366 | 6.255 |
| Third complete checkpoint | 5.644 | 5.491 | 8.053 | 7.997 |
| Restore second snapshot to checked reply | 0.586 | 0.547 | 1.629 | 1.728 |
| Restore third snapshot to checked reply | 0.577 | 0.554 | 1.682 | 1.841 |

Firecracker's third checkpoint ranged from 5.473 to 5.526 seconds warm and
7.972 to 8.006 seconds cold entry. All six passed the state, API, device,
private-memory mapping, cache and resource checks.

The second save is a different cache case. Its reference clone reads original
application RAM before the candidate saves, warming that file cache. The third
cold save evicts the named files after reference hashing and starts a new saving
VM. Both paths then capture Full RAM, including pages the application did not
request after restore.

| Third-save phase, median seconds | QEMU warm | Firecracker warm | QEMU cold entry | Firecracker cold entry |
|---|---:|---:|---:|---:|
| QEMU/Firecracker save API | 1.653 | 2.059 | 4.062 | 4.557 |
| Source process gone, elapsed from checkpoint start | 1.852 | 2.228 | 4.222 | 4.714 |
| Remaining work after source exit | 3.834 | 3.277 | 3.843 | 3.283 |
| Integrity sealing within that remaining work | 2.588 | 2.577 | 2.589 | 2.580 |

Phase medians are calculated separately and need not sum to the total median.
The save API timings cover different work: Firecracker includes its snapshot
file sync. Compare complete checkpoints when judging end-to-end save time.

Host CPU idle was 93.7–95.0%. The runner had four CPUs and a 16 GiB memory cap.
There were no memory-limit events, swap or CPU-quota throttling. Whole-run peak
memory was 13.75–14.34 GiB, including file cache, snapshots and reference clones.
It is not a per-VM memory or density measurement. The run finished with no test
VMs, containers or loop mounts left behind. QEMU packages and binary did not
change.

## What this shows

The missing Firecracker control now exists. The measured complete checkpoint
and checked-response times are close under this workload and these conditions.
There is no evidence here of a large QEMU penalty for a third cold Full save.

Both still take about eight seconds to publish a complete third cold checkpoint.
Lazy restore does not make a later Full save incremental. Avoiding capture of
unchanged cold RAM requires a separate changed-page and snapshot-dependency
experiment. Neither this test nor the earlier QEMU series establishes production
capacity, failure recovery or performance for a real OpenShell agent action.

Next, measure sparse/random application reads and concurrent restore/checkpoint
activity. Count whole-worker memory, file cache and I/O. Then test an actual
agent action and qualify the private driver's failure and compatibility paths.
A comparable new Cloud Hypervisor series remains open.

## Evidence and reproduction

Raw records and exact uploaded source:
`tools/qemu-prototype/results/third-checkpoint-20261202/`.
The final archive is `third-checkpoint-final-20261202.tar.gz`; all nested run
archive hashes were checked after copying to the laptop. `runner-v1.tar.gz`
contains the source executed on the host. `summary.json` contains validated
per-run data and medians. `comparison-contract.json` records the matching guest
and runtime checks against the [earlier QEMU series](OFFSET-RAM.md).

On the existing private host setup, choose a new short run name:

```sh
root=/var/home/core/qemu-lifecycle-20261121
sudo unshare --mount --propagation private bash \
  "$root/third-checkpoint-20261202/runner-v1/run-third-checkpoint.sh" \
  "$root" ftc04 cold-entry
```

The launcher requires the existing pinned assets and runtime image. It rejects
active test VMs or containers. It writes raw logs under `$root/ftc04` and a
record archive under `$root/third-checkpoint-20261202`. A successful run removes
its disposable snapshot filesystem only after archiving its records. A failed
run keeps that image for diagnosis.
