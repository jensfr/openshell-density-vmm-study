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

Keep **QEMU** as the Red Hat ownership candidate and **Firecracker** as
the density comparison. Resolve their memory-capacity difference before
choosing the first OpenShell worker backend. Keep CH as a reference,
including its existing use in Agent Substrate.

Red Hat already has a QEMU product and team. That gives QEMU an ownership
advantage for updates, security fixes and support. The latest comparison has
close first-response times with a network card and guest flush support on both
VMs. A separate warm memory pilot found about 1,196 MiB of process-resident
RAM for QEMU after 30 seconds, versus 63 MiB for Firecracker. QEMU loads the
rest of saved RAM in the background, while Firecracker File leaves unused
pages in its file. These process counts do not measure whole-worker capacity.

A later [private QEMU experiment](DEFERRED-LOAD.md) kept process RAM near
48 MiB by delaying background loading. Warm and cold lifecycles passed,
including another checkpoint and full data checks. It also exposed a cost:
reading unused RAM later took longer, and the next save needed an extra
0.89 s warm or 2.80 s cold to load the remaining pages. These are four pilot
lifecycles with a newer test image, separate from the timing comparison below.

This is a recommendation for the next prototype, not a product selection. QEMU
uses an experimental patch. We still need security and failure tests,
a memory-capacity test, and an actual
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
| Warm | QEMU, experimental patch and private disk cache | 5.348 | 0.612 | 2.875 |
| Warm | Firecracker | 5.206 | 0.588 | 2.660 |
| Cold | QEMU, experimental patch and private disk cache | 5.304 | 1.535 | 4.000 |
| Cold | Firecracker | 5.236 | 1.787 | 4.912 |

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

All 122 save/restore tests in this new profile passed their application-state
checks. One warm QEMU run failed the host-load rule, so we ran an extra pair.
Its successful Firecracker partner stays in the data but is excluded from the table. The
table uses 120 runs in complete accepted pairs.

## How QEMU got closer to Firecracker

[The step-by-step graph](PROGRESS.md) shows the earlier tuning stages and the
two problems we found. The table above adds the later device-profile control.

![QEMU restore-time progression](progress.png)

We first enabled QEMU Fast Snapshot Load, which lets the guest run while RAM
is still loading from the saved file. We then found two separate delays:

- A restore-time reset of the host-to-guest connection could close a newly
  opened connection. The first request then waited two seconds and retried.
  Our experimental QEMU patch removed that observed failure. All 60 selected
  QEMU restores in the new device-profile comparison answered without retry.
- QEMU spent about 190 ms discarding cached disk pages in a diagnostic run.
  Keeping that cache for our unchanged base image and private writable disks
  reduced the median `cont` resume command from 180 to 20 ms. The existing
  `drop-cache=false` option requires those storage conditions.

The latest median first response was 0.587 s for QEMU and 0.545 s for
Firecracker warm, and 1.433 s versus 1.600 s cold. A **median** is the middle
result. Read [the measurement
history](RESULTS.md#how-qemu-closed-the-first-response-gap) for each step and
the limits of comparing separate experiments.

The new profile has one network card on both VMs, no balloon, and guest disk
flush requests enabled. A balloon lets the guest return memory to the host;
it is optional for save/restore. The test checks card presence but sends no
network traffic. Console and host-to-guest connection implementations still
differ. [Matched devices and memory](MATCHED-DEVICES.md) gives the controls,
memory observations and comparison limits.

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
- [Matched devices and memory](MATCHED-DEVICES.md): the later timing baseline and RAM after a small response.
- [Deferred QEMU loading](DEFERRED-LOAD.md): low process RAM, another save/restore and the later read cost.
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
