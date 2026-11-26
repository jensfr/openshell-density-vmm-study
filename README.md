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

One host, one vCPU, 1.5 GiB VM RAM, 1 GiB of nonzero OCI workload RAM,
one 512 MiB OCI disk and the same Kata kernel and Rust agent. Each entry
is p95 in seconds. QEMU used Fast Snapshot Load with the private reset gate
and `drop-cache=false` on its private disk files. Firecracker used `File`
and its default drive cache type. These are configured paths with a matched
workload; their device and guest flush policies still differ.

There are 30 complete accepted pairs per cache condition. All 122 lifecycles
passed. One cold Firecracker run failed the 70% host-idle gate, so an extra
pair was added. Its accepted QEMU partner remains in the data but is not
used in this paired table.

| Snapshot files | Backend | Durable checkpoint | First 64 KiB response | Full 1 GiB checked response |
|---|---|---:|---:|---:|
| Warm | QEMU, private gate and disk cache | 5.370 | 0.614 | 2.925 |
| Warm | Firecracker | 5.296 | 0.498 | 2.468 |
| Cold entry | QEMU, private gate and disk cache | 5.333 | 1.577 | 4.007 |
| Cold entry | Firecracker | 5.384 | 1.616 | 4.696 |

QEMU had no failed first RPC in all 61 of its validation restores, without
priming or a shorter deadline. The private gate remains experimental.
[Guest traces](RPC-TRACE.md) identified the reset-order race first.
A later [resume profile](RESUME-PROFILE.md) found about 190 ms of disk-cache
invalidation inside `cont`. Keeping the cache for private disk copies reduced
unprofiled `cont` from 180 ms median in the control to 20 ms in the repeat.
This uses an existing QEMU file option and requires an unchanged base image
and private writable disk files with no external writer.

The latest first-response medians were 0.585 s for QEMU and 0.455 s for
Firecracker warm, and 1.382 s versus 1.452 s cold. Firecracker remains faster
warm. Cold p95 values are close. Neither meets the sub-second target for a
full durable checkpoint or a cold first response here.

The checkpoint timer includes workload freeze, VM save, source teardown,
private disk capture, sync, fs-verity sealing and publication. First response
includes a fresh VMM, private disk copy, agent reconnect, guest clock and
entropy repair, thaw and the 64 KiB check. These are synthetic guest responses.
A real OpenShell agent action remains untested. OpenShift services kept
running on the host; accepted runs passed the 70% host-idle gate.

QEMU uses kernel AF_VSOCK and includes a NIC, balloon and virtio console.
Firecracker uses a hybrid socket and has no NIC or balloon in this test.
Its API also defaults to `cache_type=Unsafe`, while an explicit `Writeback`
mode supports guest flushes. Both checkpoint paths explicitly sync their
files. Device and guest-flush controls are required before attributing the
remaining gap to the VMM. See [Method](METHOD.md).

CH's earlier separate Copy series reached first response in 1.712 s warm
and 4.177 s cold at p95. It was not rerun here; these values cannot judge CH
OnDemand. Earlier QEMU results and timeout controls remain in [Results](RESULTS.md).

Fast response does not establish equal memory density. QEMU loads remaining
RAM in the background. Firecracker File faults pages as used. The next
memory check needs a small request followed by idle time before a full scan.

## What is in this repository

- [Lessons learned](LESSONS-LEARNED.md): findings, evidence and short notes for future slides and writing.
- [Method](METHOD.md): hardware, workload, timer boundaries, cache controls
  and comparison limits.
- [Results](RESULTS.md): the useful test sequence, measurements, functional
  checks and failures.
- [How QEMU closed the gap](RESULTS.md#how-qemu-closed-the-first-response-gap):
  the first baseline, demand paging, reset-order diagnosis and disk-cache policy.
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
