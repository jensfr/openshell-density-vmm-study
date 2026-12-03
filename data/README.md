# Data catalogue

This directory contains measurements, not VM images. QEMU, Firecracker and
Cloud Hypervisor (CH) are the host programs that ran the VMs. A guest is the
operating system inside a VM. The Python runners controlled the guest's Rust
kata-agent directly to start and check test containers; they did not send
OpenShell requests.

A checkpoint is the saved VM memory, virtual-device state and disk files.
Restore starts a new hypervisor process and continues that state. A test
sequence can also change data, save and restore again, then start two copies
with private writable memory and disks. The JSON sometimes calls this sequence
`lifecycle` and calls the copies `clones`.

An aggregate summarizes several runs. A series is a named group of runs with
one setup. A pair is one QEMU and one Firecracker run under the same
conditions. A median or p50 is the middle timing; p95 is a time by which at
least 95% of selected measured runs finished. Warm snapshot files were in the
host's RAM cache. Cold-entry files were removed from that cache and checked
before restore. The whole host cache was not emptied.

`progress.json` contains the three plotted first-response p95 values per
backend and cache condition. `create_progress_chart.py` reads the existing
aggregate files to regenerate it and the graph. See [the graph page](../PROGRESS.md)
for its separate early-baseline context and regeneration commands.

The aggregate JSON files are unmodified outputs from the private runners. They
contain host-side timings, sizes, resource counters, sample counts and
exclusions. `runs.jsonl` contains the individual host-side timings and status
for the reported repeated series. It has 1,553 records: 1,520 accepted and 33
excluded because the host CPU was less than 70% idle during the run. That
host-load rule keeps busy-host timings out of the performance comparison; it
is separate from checking restored application state. The export includes
operation and phase durations, but no guest response bodies, RAM, disk
contents, credentials or guest logs. All timing fields use seconds unless a
key states another unit. The reports round values to three decimal places.

`resume-profile.json` is a separate experiment with 162 unprofiled runs: 40
control/pilot runs, 60 warm validation runs and 62 cold validation runs. All
application-state tests passed. One cold Firecracker timing failed the
host-load rule, leaving 161 accepted runs. The latest comparison uses 30
complete accepted pairs per condition; the accepted partner of the excluded
run remains in the records but is absent from `paired_comparisons`.

The file also contains two diagnostic profiles, a repeated-save and two-copy
check, and the Firecracker API-only check of the disk-write cache setting.
Diagnostic profiles add tracing to find a cause and are not used as
performance samples. It does not add records to `runs.jsonl`. Records include
SHA-256 content hashes that identify the test files, time spent in each
operation, devices, the number of file pages in host cache, and timestamps for
hypervisor commands and agent requests (RPCs). Run `python3
data/check_resume_profile.py` to check counts, selected pairs, cache
conditions, timestamps and aggregates. See [the report](../RESUME-PROFILE.md).

The file labels preserve the runners' technical names. `File` means a memory
file mapped by Linux; `Uffd` uses userfaultfd, a Linux interface that lets a
separate loader supply missing RAM pages. `Diff` saves changed pages after a
full base snapshot. `mapped RAM` puts RAM at known positions in a file;
`multifd4` transfers with four parallel data channels. See
[Method](../METHOD.md) for cache and timer definitions.

| File prefix | Source series | Meaning |
|---|---|---|
| `matched-fast-` | `matched-fast-20261125` | Earlier 1 GiB same-disk QEMU, Firecracker and CH warm/cold comparison. |
| `first-use-` | `analysis-first-use-20261125` | Earlier 1 GiB OCI warm/cold comparison. |
| `matched-small-oci.json` | `match30a` | 30-round 512 MiB direct Kata OCI comparison. |
| `qemu-formats.json` | `qm30b` | 30 rounds each of QEMU stream, mapped RAM and multifd4. |
| `earlier-oci.json` | `oci30a` | Earlier 30-round direct Kata OCI comparison. |
| `verified-cache.json` | `verified-cache-20261125` | Verified local cache hit series. |
| `firecracker-diff-` | `firecracker-diff-20261125` | Packed Diff and layered userfaultfd warm/cold series. |
| `qemu-rpc-diagnosis.json` | `rpco1`, `rpco2`, `rpco5`, `rpcfast`, `rpcpr1`, `rpcdl1` | Small QEMU cold-restore controls for the first agent-RPC stall. |
| `qemu-reset-order.json` | `vst02` | Three QEMU event-path traces around the first agent RPC. |
| `qemu-guest-agent-trace.json` | `agt06` to `agt10` | Nine traced QEMU save/restore tests and one host-disk failure, with per-attempt read times and counts of requests handled by kata-agent. |
| `qemu-guest-vsock-trace.json` | `vsk01` to `vsk03` | Ten debug-kernel save/restore tests with packet/reset order, accept events and per-attempt RPC times. Diagnosis only. |
| `qemu-vsock-reset-gate.json` | `vgate01` to `vgate03` | Eleven debug-kernel restores with the private QEMU gate, including one saved source connection. Diagnosis only. |
| `qemu-prime-cold.json` | `prm35b` | 35 paired cold-entry QEMU/Firecracker runs with an empty vsock connection before QEMU's first agent RPC. |
| `qemu-early-full-cold.json` | `efr35` | 35 paired cold-entry runs with QEMU's full 1 GiB read before its background RAM wait. |
| `qemu-reset-gate-warm.json`, `qemu-reset-gate-cold.json` | `gtw30`, `gtc30` | 30 pairs per cache condition using the private QEMU reset gate, no priming and direct full read. All 120 runs accepted. |

`matched-fast-warm.json` contains one excluded Firecracker run. The cold file
has none. CH's results are in separate `matched-fast-ch-*` files because CH
did not run in the same rotation. The Firecracker faster-poll cold series has
one exclusion for host load in `firecracker-diff-fp30c.json`; the short
follow-up accepted three more runs. See [Results](../RESULTS.md) for the
reported combined count.

The complete raw records on `virtlab2400` include hypervisor command/reply
logs (QMP for QEMU, HTTP APIs for the others), guest logs and VM snapshots.
Some contain guest data. Those files are not copied here. `export_runs.py`
records the exact fields taken from the per-run files.
`export_rpc_diagnosis.py` does the same for the RPC controls. Run `python3
data/check_runs.py` to verify counts and headline p95 values against the
aggregates. The source reports in the Substrate prototype working tree record
the test commands, file-content hashes and evidence locations. The published
aggregate files preserve every aggregate currently present in that working
tree, plus the first-use warm and cold summaries from the test host. One-off
checks without a repeated series appear in [Results](../RESULTS.md) with their
sample counts and limits.

vsock is the host-to-guest channel used for agent requests. An empty
connection before the first request is called priming. The reset-gate patch
holds new traffic until the tested guest returns a reset-event buffer. See
[the investigation](../RPC-TRACE.md) for the assumption and open tests.

`export_guest_vsock_trace.py` reads the separate raw guest-kernel trace
archive. It exports event order on the guest monotonic clock, a time counter
that does not jump with wall-clock changes, and asset hashes. It omits RPC
bodies and replaces kernel memory addresses with labels. An address label can
recur for a new socket after the previous socket closes. These ten records are
separate from the 1,553 performance-series records above. The eleven gate
diagnostics are also separate. Pass `--series-prefix vgate` to export them
from `raw-correctness.tar.gz`. The exporter omits RPC bodies and maps source
and restored socket addresses to shared labels for the held connection
control.

The `gtw30` and `gtc30` run records include file-content hashes, VM size,
cache mode, QEMU RPC attempts and the QMP `cont` duration, the time for QEMU's
resume command. The checker verifies shared guest files across all 120
records and zero first-RPC retries in the 60 QEMU restores. The standard-kernel
save/restore sequence and both benchmark series are backed up under
`/Users/jfreiman/tmp/openshell-density-vmm-study/vsock-reset-gate-20261126/`.
The raw archives contain logs and timing records, not guest RAM or disks.

## Matched-device timing and memory follow-up

`matched-devices.json` contains 142 separate records: 122 timing attempts
and 20 memory runs. Timing tables use 30 complete accepted pairs per cache;
one warm QEMU run missed the 70% host-idle rule and an extra pair replaced
it. The unpaired successful Firecracker run remains in the file. All 142
application-state checks passed.

Both VMs have one NIC, no balloon, and guest flush support enabled. The memory
pilot has five pairs per cache and delays the full 1 GiB check by 30 seconds.
Its full-response timers include that deliberate wait and must not be used
as ordinary latency results. PSS, cgroup charges and file residency overlap
and must remain separate. Actual sample times and collection costs are kept.

From this repository's root, run:

```sh
python3 data/check_matched_devices.py
```

The checker recomputes timing and memory statistics, checks the pair counts,
cache state, shared guest assets and the link between individual runs and
memory summaries. These records are separate from the earlier 1,553 and
162-record datasets. The [report](../MATCHED-DEVICES.md) explains the method,
results and limits. Raw code, commands, logs and sampler setup failures are
backed up on the laptop; guest RAM and disk images are not published.

## Deferred QEMU loading pilot

`deferred-load.json` contains four separate lifecycles: warm/cold snapshot
files with deferred/normal background RAM loading. Each lifecycle restores
four times and performs two full RAM validations through growing prefixes.
A private QEMU patch and a newer probe are used in both modes. These records
are separate from the earlier latency and memory datasets.

Run `python3 data/check_deferred_load.py` from the repository root to check
the exported counters. The raw exporter checked RAM hashes, cache state,
matched devices, guest assets and zero memory-limit/swap events. The raw
archives and exact runner versions are backed up on the laptop. The
[report](../DEFERRED-LOAD.md) explains timers and limitations.

## QEMU demand-loading diagnosis, 27 November 2026

`qemu-demand-profile.json` contains six QEMU controls: warm/cold-entry files
with the previous binary, the diagnostic binary with counters off, and the
same binary with counters on. All six passed 12 checked prefix reads each.
The data separates first reads from immediate repeats after loading. Its
handler time includes the file-read and copy times; those fields must not be
added. Thread CPU times can overlap.

`qemu-demand-perf.json` contains two separate CPU profiles. Both passed, with
5,410 and 5,530 samples and zero reported lost samples. It includes selected
function shares from the recorded stacks. These inclusive shares overlap,
exclude guest execution and do not measure time while a thread sleeps. The
profiled run times stay outside the six control runs. Neither file adds rows
to `runs.jsonl` or replaces the QEMU/Firecracker p95 comparison.

The [report](../QEMU-DEMAND-PROFILE.md) explains the setup and limits.
`export_demand_profile.py` exports these files from the validated control
summary and the private perf archive. Raw stack bytes, guest replies and
kernel addresses stay in the laptop backup.

## QEMU file-mapping pilot, 27 November 2026

`file-mapping.json` contains four successful pilots, one per warm/cold-entry
condition for QEMU VM templates and Firecracker File. It preserves phase
timings, prefix-read times, process RAM, runner memory and file-cache counts.
QEMU also completed separate-copy checks and a second file-mapped checkpoint.
The Firecracker controls measure one Full checkpoint and restore each.

These are single runs, not p95 values. First-response time excludes the later
30-second idle observation. Each memory-read sequence sums growing prefixes
and hashes 2,752 MiB in total; it is not another restore timer. Process PSS
and file cache overlap with runner memory and must not be added to it.

Run `python3 data/check_file_mapping.py` from the report repository to check
the exported data and print the table. Raw validation also checked matching
devices, cache preparation, QEMU's private mappings and completed migration.
The excluded first QEMU attempt failed a runner configuration check during
the second checkpoint conversion. Its archive checksum is retained. These
records do not add rows to the older timing datasets. See
[the report](../QEMU-FILE-MAPPING-RESULTS.md) for what passed and what remains.

## RHEL source availability

`rhel-file-mapping.json` records 14 local RHEL dist-git refs, their upstream
QEMU bases, the read-only RAM-file option in each base, and the RPM device
configuration and firmware removal. This is source and packaging evidence,
not an installed-RPM test or a support commitment. The [RHEL note](../RHEL-QEMU.md)
explains the distinction and proposed product work.

## q35 machine smoke test

`q35-file-mapping.json` contains four new successful full lifecycles with the
same QEMU binary and guest assets: warm/cold-entry q35 and fresh microvm
controls. Machine, firmware, PCI versus MMIO transport and platform devices
differ. These are single pilots and add no rows to earlier timing datasets.
The earlier Firecracker controls did not run in this rotation.

Run `python3 data/check_q35_file_mapping.py` to check the numeric export and
print the table. Raw validation also checked command lines, PCI devices,
private memory mappings, complete migration, guest data and process cleanup.
See [the report](../QEMU-Q35.md) for limits and the next RHEL package test.

## Separate saved states, 3 December 2026

`distinct-comparison.csv` gives medians, minimums, maximums and sample counts
for QEMU and Firecracker in the 1-, 4- and 8-VM groups. Each backend's
`distinct-*-groups.csv` has the 18 individual group records. The `summary.json`
files record the matching guest contract. Compressed CSVs preserve the sampled
cgroup memory, storage I/O, phase timing, events and guest page maps. Read the
[experiment report](../DISTINCT-SNAPSHOTS.md) before comparing these results
with the earlier shared-template data. The full raw-record archive and runner
are backed up on the test laptop; VM snapshot images were omitted.

`distinct-first-last-replies.csv` derives the first and last verified reply
from every group in the distinct-snapshot event records.
`reflink-lab-pilots.json` has phase times for two single-VM XFS lab runs.
Neither file is a p95 result or a durable-checkpoint measurement.
