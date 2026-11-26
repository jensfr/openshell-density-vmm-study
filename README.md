# OpenShell density: VM suspend and resume study

Private research report, 26 November 2026.

We tested whether an application can stop using host RAM while idle, then
continue from its saved state when needed. The proposed use is an OpenShell
worker that runs many agent sandboxes on one OpenShift node over time.
**Density** means how many sandboxes a node can hold within its CPU, memory
and storage limits. We have measured save and restore times, not that
capacity.

QEMU, Firecracker and Cloud Hypervisor (CH) are the three **hypervisors** in
this study. A hypervisor is the host program that runs a virtual machine (VM).
The operating system inside the VM is called the **guest**.

## Decision in one page

Start the Red Hat OpenShell density prototype with **QEMU**. Keep
**Firecracker** in the same prototype for comparison. Keep CH as a reference,
including its existing use in Agent Substrate.

Red Hat already has a QEMU product and team. That gives QEMU an ownership
advantage for updates, security fixes and support. Our latest QEMU setup also
gets close to Firecracker's cold restore time. Firecracker remains faster when
snapshot files are already cached in host RAM.

This is a recommendation for the next prototype, not a product selection. QEMU
uses an experimental patch. We still need security and failure tests, matched
devices and disk-write behavior, a memory-capacity test, and an actual
OpenShell agent task. CH's demand-paged restore remains untested here.

## Headline result

Each VM had one virtual CPU and 1.5 GiB of RAM. A test application in an OCI
container, the standard container image format, kept 1 GiB of nonzero data in
memory. The hypervisors used the same guest kernel, Rust kata-agent and 512
MiB writable container disk. The kata-agent is the service inside the VM that
starts and controls containers.

A **checkpoint**, also called a snapshot, is the saved memory, device state
and disk files needed to continue an application. **Restore** starts a new
hypervisor process and loads that state. It does not restart the application
from the beginning.

Each table entry is **p95 in seconds**: at least 95% of the selected runs
finished within that time. We used 30 complete QEMU/Firecracker pairs for each
cache condition. A pair is one run of each hypervisor with the same setup.

| Snapshot files | Hypervisor | Save complete checkpoint | First small response | Full memory check complete |
|---|---|---:|---:|---:|
| Warm | QEMU, experimental patch and private disk cache | 5.370 | 0.614 | 2.925 |
| Warm | Firecracker | 5.296 | 0.498 | 2.468 |
| Cold | QEMU, experimental patch and private disk cache | 5.333 | 1.577 | 4.007 |
| Cold | Firecracker | 5.384 | 1.616 | 4.696 |

**Warm** means the saved files were already in the host's RAM cache. **Cold**
means we removed those files from that cache and checked this before restore.
The kernel, hypervisor executable and guest system image stayed cached as
before. This is not a test of a newly booted host.

The save timer includes pausing the application, saving VM state, ending the
original VM process, copying the writable disk, writing the saved files to
storage, checking their integrity and publishing the complete checkpoint.
Power-loss recovery has not been tested.

Both restore timers start before making a private writable disk copy and
starting a new VM process. The first ends after reconnecting to kata-agent,
correcting the guest clock and random-number state, continuing the application
and checking 64 KiB of its data. The second ends after checking all 1 GiB.
Neither measures a completed model request, tool call or OpenShell API
request.

All 122 save/restore tests passed their application-state checks. One cold
Firecracker run failed the host-load rule, so we ran an extra pair. Its
successful QEMU partner stays in the data but is excluded from the table. The
table uses 120 runs in complete accepted pairs.

## How QEMU got closer to Firecracker

[The step-by-step graph](PROGRESS.md) shows the starting point, the two
problems we found and the resulting times.

![QEMU restore-time progression](progress.png)

We first enabled QEMU Fast Snapshot Load, which lets the guest run while RAM
is still loading from the saved file. We then found two separate delays:

- A restore-time reset of the host-to-guest connection could close a newly
  opened connection. The first request then waited two seconds and retried.
  Our experimental QEMU patch removed that observed failure. All 61 QEMU
  restores in the latest validation answered the first request without retry.
- QEMU spent about 190 ms discarding cached disk pages in a diagnostic run.
  Keeping that cache for our unchanged base image and private writable disks
  reduced the median `cont` resume command from 180 to 20 ms. The existing
  `drop-cache=false` option requires those storage conditions.

The latest median first response was 0.585 s for QEMU and 0.455 s for
Firecracker warm, and 1.382 s versus 1.452 s cold. A **median** is the middle
result. Read [the measurement
history](RESULTS.md#how-qemu-closed-the-first-response-gap) for each step and
the limits of comparing separate experiments.

QEMU still had more devices: a network card, a memory balloon and a virtual
console. Firecracker had no network card or balloon in these tests. A balloon
lets the guest return memory to the host; it is optional for save/restore.
Firecracker's drive setting also did not offer the same guest disk-flush
behavior. Both tests wrote checkpoint files to storage before reporting save
success. We need matching devices and guest flush behavior before assigning
the remaining warm delay to the hypervisor itself.

CH's earlier `Copy` setup, which loads RAM before the guest continues, reached
1.712 s warm and 4.177 s cold at p95. CH ran separately and was not rerun
here. These values do not describe its `OnDemand` demand-paged restore option.

## What is in this repository

- [Progress graph](PROGRESS.md): where we started, what we changed and where we are now.
- [Method](METHOD.md): terms, test setup, timers and comparison limits.
- [Results](RESULTS.md): the measurement history, state checks and failures.
- [Lessons learned](LESSONS-LEARNED.md): what we found and how we found it.
- [Decision](DECISION.md): Red Hat tradeoffs and the evidence needed to choose.
- [OpenShell path](PRODUCT.md): the proposed product design and delivery steps.
- [One-run demo](DEMO.md): setup, commands, expected output and timing fields.
- [Connection-race investigation](RPC-TRACE.md): why the first request stalled.
- [Resume-command investigation](RESUME-PROFILE.md): the disk-cache delay.
- [Data](data/README.md): measurements and commands to check the numbers.

## What has been proved

The tests started real VMs and OCI containers through the Rust kata-agent.
They paused the application, saved state, ended the original VM process,
started a new process, and checked the application's memory and files. They
also saved and restored again after changing data, and started two VMs from
one snapshot with separate writable memory and disks.

These tests called kata-agent directly. They used no Kata shim, the runtime
component that normally connects Kubernetes container operations to a VM. They
did not exercise Agent Sandbox or an OpenShell request.

A previous QEMU build passed the first host's local-vsock isolation checks.
The latest patched build needs those checks repeated. Restore on another
compatible node, host-crash recovery, persistent-volume consistency and
multi-tenant security remain open. The published data contains timings and
resource records, not guest memory, disks, credentials or raw guest logs.
