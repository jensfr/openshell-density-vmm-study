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
security fixes and support. The private reset-gate build now reaches roughly
the same cold first-response p95 as Firecracker without a priming connection
or RPC retry. Firecracker remains faster with warm snapshot files. The gate
still needs qualification beyond this Linux guest and host. CH v53 was tested
with `Copy`; its `OnDemand` mode remains unqualified.

## Headline result

One host, one vCPU, 1.5 GiB VM RAM, 1 GiB of nonzero OCI workload RAM, one
512 MiB OCI disk and the same Kata kernel and Rust agent. Each entry is p95
in seconds. QEMU used Fast Snapshot Load with the private reset gate.
Firecracker used `File`. There were 30 accepted pairs per cache condition,
with no failures or exclusions. Both started the full read after the first
checked response.

| Snapshot files | Backend | Durable checkpoint | First 64 KiB response | Full 1 GiB checked response |
|---|---|---:|---:|---:|
| Warm | QEMU, private gate | 5.387 | 0.788 | 3.154 |
| Warm | Firecracker | 5.400 | 0.481 | 2.476 |
| Cold entry | QEMU, private gate | 5.197 | 1.574 | 4.108 |
| Cold entry | Firecracker | 5.442 | 1.594 | 4.519 |

QEMU had no failed first RPC in all 60 restores, without priming or a shorter
deadline. Guest traces first identified a reset that closed a newly created
connection. The private gate holds new data until Linux returns the reset
buffer. Eleven diagnostic restores, an old-connection reset control, another
checkpoint and independent clones passed. This is an experimental repair,
not a general virtio reset contract. See [the trace and patch](RPC-TRACE.md).

The cold first-response p95 values are close. QEMU was 53 ms slower at median
within the paired rounds. QEMU completed the full cold 1 GiB check sooner;
Firecracker completed the warm check sooner. Neither meets the sub-second
target for a full durable checkpoint or a cold first response here.

The checkpoint timer includes workload freeze, VM save, source teardown,
private writable-disk capture, sync, fs-verity sealing and publication. The
first-response timer includes a fresh VMM, private disk copy, agent reconnect,
guest clock and entropy repair, thaw and the 64 KiB check. These are synthetic
guest responses, not OpenShell requests or completed agent actions. QEMU uses
kernel AF_VSOCK; Firecracker uses a hybrid socket. The host kept its OpenShift
services running, and every run passed the 70% host-idle gate.

CH's earlier separate Copy series reached the first response in 1.712 s warm
and 4.177 s cold at p95. It was not rerun in the reset-gate comparison, and
these values cannot judge CH OnDemand. The original unmodified-QEMU results,
the two-second timeout cases and the priming controls remain in
[Results](RESULTS.md) and the individual data.

Fast response also does not establish equal memory density. QEMU loads the
remaining RAM in the background. Firecracker File faults pages as used.
The next density check needs a small request followed by idle time, before
any full RAM scan.

A later [resume profile](RESUME-PROFILE.md) found disk-cache invalidation
inside QEMU's `cont`. Keeping the cache for private disk copies reduced the
warm first response from 0.742 s to 0.581 s at median; Firecracker stayed at
0.452 s. The cold pilot reached 1.332 s for QEMU and 1.435 s for Firecracker.
The new setting passed five pairs per condition and another checkpoint with
clones. These pilot results do not replace the 30-pair table above.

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
- [Resume profile](RESUME-PROFILE.md): syscall attribution and the private-disk cache experiment.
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
amd64 host, the earlier QEMU 11.1.3 local-mode vsock path passed its isolation
matrix. The reset-gate build still needs that matrix repeated. An earlier
global-mode route reached a host canary, so host support must be checked
before a worker starts a VM.

This does not prove an OpenShell product path. No test drove `ResumeSandbox`,
Kubernetes placement, Agent Sandbox, the Kata shim, a real agent action or
traffic admission. Cross-node restore, power-loss recovery, durable volume
consistency and multi-tenant confinement remain open.
