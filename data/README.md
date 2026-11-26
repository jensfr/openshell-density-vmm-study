# Data catalogue

The aggregate JSON files are unmodified outputs from the private runners.
They contain host-side timings, sizes, resource counters, sample counts and
exclusions. `runs.jsonl` contains the individual host-side timings and status
for the reported repeated series. It has 1,553 records: 1,520 accepted and
33 excluded by the 70% host-idle gate. The export includes operation and phase
durations, but no guest response bodies, RAM, disk contents, credentials or
guest logs. All timing fields use seconds unless a key states another unit.
The reports round values to three decimal places.

`resume-profile.json` is a separate experiment with 162 unprofiled runs:
40 control/pilot runs, 60 warm validation runs and 62 cold validation runs.
All lifecycles passed. One cold Firecracker run failed the host-idle gate,
leaving 161 accepted runs. The latest comparison uses 30 complete accepted
pairs per condition; the accepted partner of the excluded run remains in the
records but is absent from `paired_comparisons`.

The file also contains two diagnostic profiles, a recheckpoint/clone check
and the Firecracker configuration-only cache-policy check. It does not add
records to `runs.jsonl`. Records include asset hashes, operation phases,
devices, cache residency and ordered API/RPC timestamps. Run
`python3 data/check_resume_profile.py` to check counts, selected pairs,
cache conditions, timestamps and aggregates. See [the report](../RESUME-PROFILE.md).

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
| `qemu-guest-agent-trace.json` | `agt06` to `agt10` | Nine traced QEMU lifecycles and one host-disk failure, with per-attempt read times and guest dispatch counts. |
| `qemu-guest-vsock-trace.json` | `vsk01` to `vsk03` | Ten debug-kernel lifecycles with packet/reset order, accept events and per-attempt RPC times. Diagnosis only. |
| `qemu-vsock-reset-gate.json` | `vgate01` to `vgate03` | Eleven debug-kernel restores with the private QEMU gate, including one saved source connection. Diagnosis only. |
| `qemu-prime-cold.json` | `prm35b` | 35 paired cold-entry QEMU/Firecracker runs with an empty vsock connection before QEMU's first agent RPC. |
| `qemu-early-full-cold.json` | `efr35` | 35 paired cold-entry runs with QEMU's full 1 GiB read before its background RAM wait. |
| `qemu-reset-gate-warm.json`, `qemu-reset-gate-cold.json` | `gtw30`, `gtc30` | 30 pairs per cache condition using the private QEMU reset gate, no priming and direct full read. All 120 runs accepted. |

`matched-fast-warm.json` contains one excluded Firecracker run. The cold
file has none. CH's results are in separate `matched-fast-ch-*` files because
CH did not run in the same rotation. The Firecracker faster-poll cold series
has one idle-gate exclusion in `firecracker-diff-fp30c.json`; the short
follow-up accepted three more runs. See [Results](../RESULTS.md) for the
reported combined count.

The complete raw records on `virtlab2400` include QMP/API transcripts, guest
logs and VM snapshots. Some contain guest data. Those files are not copied
here. `export_runs.py` records the exact fields taken
from the per-run files. `export_rpc_diagnosis.py` does the same for the RPC
controls. Run `python3 data/check_runs.py` to verify counts and headline p95
values against the aggregates. The source reports in the Substrate prototype
working tree record the test commands, asset hashes and evidence locations.
The published aggregate files preserve every aggregate currently present in
that working tree, plus the first-use warm and cold summaries from the test
host. One-off checks without a repeated series appear in
[Results](../RESULTS.md) with their sample counts and limits.

`export_guest_vsock_trace.py` reads the separate raw guest-kernel trace
archive. It exports event order on the guest monotonic clock and asset
hashes. It omits RPC bodies and replaces kernel addresses with labels.
An address label can recur for a new socket after the previous socket closes.
These ten records are separate from the 1,553 performance-series records above.
The eleven gate diagnostics are also separate. Pass `--series-prefix vgate`
to export them from `raw-correctness.tar.gz`. The exporter omits RPC bodies
and maps source and restored socket addresses to shared labels for the held
connection control.

The `gtw30` and `gtc30` run records include asset hashes, VM size, cache mode,
QEMU RPC attempts and the QMP `cont` duration. The checker verifies shared
guest assets across all 120 records and zero first-RPC retries in the 60
QEMU restores. The normal-kernel lifecycle and both benchmark series are
backed up under
`/Users/jfreiman/tmp/openshell-density-vmm-study/vsock-reset-gate-20261126/`.
The raw archives contain logs and timing records, not guest RAM or disks.
