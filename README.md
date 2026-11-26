# OpenShell density: VM suspend and resume study

Private research report, 26 November 2026. This repository is a record of
local experiments on QEMU, Firecracker and Cloud Hypervisor (CH). It is not a
release of an OpenShell backend.

## Decision in one page

Use **QEMU as the first Red Hat engineering candidate** for an OpenShell
density worker. Keep **Firecracker in the same prototype as the latency
challenger**. Keep CH as the control and as Agent Substrate's existing backend.
Do not pick a supported product backend from these timings alone. None of the
three passed a sub-second p95 for both a durable first checkpoint and a cold
first response with the 1 GiB workload. The next decision requires a real
OpenShell resume request and an agent action, plus isolation and recovery tests.

QEMU has a Red Hat product and team. That lowers the cost of owning updates,
security fixes and support. QEMU and Firecracker both reached about 1.6 s
p95 for the first response in the latest matched cold run. Firecracker remains
a useful latency control in the prototype.
The unprimed cold QEMU path had a repeatable two-second first-agent-RPC stall. The
host writes the request, receives no reply, then succeeds on a new connection.
Guest traces now show a restore-time vsock reset closing a newly created
connection. A repair still needs qualification. CH v53 was tested with `Copy`
restore. Its `OnDemand` mode was not qualified in this study.

## Headline result

One host, one vCPU, 1.5 GiB VM RAM, 1 GiB of nonzero OCI workload RAM, one
512 MiB OCI disk and the same Kata kernel and Rust agent. Each entry is p95
in seconds. QEMU used Fast Snapshot Load, Firecracker used `File`, and CH
used `Copy`. There were 34 accepted warm QEMU/Firecracker pairs, 35 cold
pairs and 35 CH runs per cache condition.
This table is the unprimed three-backend baseline. The later QEMU controls
are reported below.

| Snapshot files | Backend | Durable checkpoint | First 64 KiB response | Resume through full 1 GiB check |
|---|---|---:|---:|---:|
| Warm | QEMU | 5.416 | 0.830 | 3.663 |
| Warm | Firecracker | 5.617 | 0.473 | 2.467 |
| Warm | CH Copy | 5.405 | 1.712 | 3.007 |
| Cold entry | QEMU | 5.353 | 3.563 | 6.045 |
| Cold entry | Firecracker | 5.607 | 1.586 | 4.669 |
| Cold entry | CH Copy | 5.454 | 4.177 | 5.422 |

The checkpoint timer includes workload freeze, VM save, source teardown,
private writable-disk capture, sync, fs-verity sealing and publication. The
first-response timer includes a fresh VMM, private disk copy, agent reconnect,
guest clock and entropy repair, thaw and the 64 KiB check. These timers do
not include OpenShell, a Kata shim, CRI, a network request, cross-node
transfer or an agent tool call. All three paths used a real VMM and Kata
container. The host remained active with OpenShift services.

QEMU and Firecracker ran in rotated order. CH ran afterward. QEMU used kernel
AF_VSOCK; CH and Firecracker used hybrid sockets. The numbers compare the
tested backend configurations, not identical device stacks. The sample size
is too small to claim production tail latency.

The cold QEMU tail came mainly from the first agent RPC. It timed out after
two seconds in 22 of 35 runs. Those runs reached the first response in
3.468 s at median, 2.033 s later than their paired Firecracker runs. In
the other 13 rounds, QEMU took 1.474 s at median, 0.075 s later than
Firecracker. A new vsock connection answered the same RPC in milliseconds.
Ten later debug-kernel traces link failed first calls to guest reset
processing after the new connection. A socket-identity trace confirms that
the reset closes the new socket. The shorter retry and connection-prime
checks remain workarounds, not a qualified fix. See [the trace](RPC-TRACE.md).

A second 35-pair cold run opened and closed an empty vsock connection before
QEMU's first agent RPC. QEMU then reached the first checked response in
1.576 s p95, versus Firecracker's 1.526 s. No QEMU call hit the two-second
timeout, though three first calls failed quickly and retried. This does not
establish a production tail.

The next 35-pair cold run let QEMU read the full 1 GiB while its background
load continued. QEMU's first response took 1.587 s p95 and its full checked
response took 4.094 s. Firecracker took 1.608 s and 4.710 s. All 70 runs
passed the idle gate. QEMU's earlier 6.033 s full-check total included a wait
for background loading before the read. These are synthetic guest responses,
not completed agent actions or OpenShell request times.

## What is in this repository

- [Method](METHOD.md): hardware, workload, timer boundaries, cache controls
  and comparison limits.
- [Results](RESULTS.md): the useful test sequence, measurements, functional
  checks and failures.
- [Decision](DECISION.md): Red Hat product tradeoffs and the next selection
  gates.
- [OpenShell path](PRODUCT.md): one product with standard and density
  execution profiles, plus the work needed to ship memory-preserving resume.
- [Data](data/README.md): machine-readable aggregates and individual timing records.
- [First-RPC trace](RPC-TRACE.md): evidence for QEMU's cold vsock stall and the next test.
- [One-run demo](DEMO.md): commands to start QEMU, save and load state with
  QMP, inspect the VM and rerun the matched comparison on virtlab2400.

The `data` directory contains host-side timing and resource aggregates, plus
individual timing records. It
does not contain VM RAM, guest disks, credentials or raw guest logs. Earlier
one-off screening runs appear in the reports with their sample counts. They
must not be mixed with the matched 30- and 35-run series.

## What has been proved

The harness booted real VMs, ran OCI containers through the Rust kata-agent,
froze them, destroyed the source VMM, restored in a fresh process, checked
state, checkpointed again and restored independent clones. On the tested
amd64 host, QEMU local-mode vsock passed its isolation matrix. An earlier
global-mode route reached a host canary, so host support must be checked
before a worker starts a VM.

This does not prove an OpenShell product path. No test drove `ResumeSandbox`,
Kubernetes placement, Agent Sandbox, the Kata shim, a real agent action or
traffic admission. Cross-node restore, power-loss recovery, durable volume
consistency and multi-tenant confinement remain open.
