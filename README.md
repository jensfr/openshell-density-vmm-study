# OpenShell density: VM suspend and resume study

Research report, updated 3 December 2026.

We tested whether an application can stop using host RAM while idle, then
continue from its saved state when needed. The proposed use is an OpenShell
worker that runs many agent sandboxes on one OpenShift node over time.
**Density** means how many sandboxes a node can hold within its CPU, memory
and storage limits. We have measured save and restore times, not that
capacity.

Update, 2 December 2026: the full comparison completed 108 groups, with
three runs per condition. At eight VMs, cold/warm checkpoint medians were
26.765/31.133 seconds for QEMU and 36.927/36.365 seconds for Firecracker.
Cgroup memory after reads differed by 33–76 MiB after correcting the
Firecracker disk-path fixture. This is a shared-template result, not an
agent-capacity result. A later [distinct-snapshot series](DISTINCT-SNAPSHOTS.md)
restored eight independent saved states. It measured 14.66/14.44 GiB
cold-entry cgroup memory for QEMU/Firecracker after access. A real OpenShell action remains
untested. See [the memory-density data](MEMORY-DENSITY-DATA.md).

A new [XFS reflink lab](REFLINK-LAB.md) verified small CPU/device-state
saves after two restores. Its roughly 0.56-second lab saves lack the
integrity and durability work of a complete checkpoint.

[Why QEMU got closer to Firecracker](QEMU-RESTORE-PATHS.md) explains the
speed fixes, the later memory change, and what Fast Snapshot Load adds.

## Decision in one page

Keep **QEMU** as the Red Hat ownership candidate and **Firecracker** as
the density comparison. The corrected shared-template test found similar
whole-cgroup memory after reads. A distinct-snapshot test now measures costs
for eight guests, but node capacity remains open. Keep CH as a reference,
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

The later [file-mapping pilots](QEMU-FILE-MAPPING-RESULTS.md) used QEMU's
existing VM-template feature. Linux loads saved RAM as accessed, as it does
for Firecracker File. Warm/cold-entry first responses were 0.558/1.569 seconds
for QEMU and 0.575/1.460 for Firecracker. Process RAM stayed near 77/78 MiB
versus 63/63 MiB. QEMU also preserved private writes and restored a second
file-mapped checkpoint. Its second save took 8.43/9.01 seconds using a full
conversion. These are single pilots, separate from the p95 table below.
No new RAM loader patch was needed; whole-worker capacity is still unmeasured.

A later [q35 smoke test](QEMU-Q35.md) passed the same lifecycle with fresh
microvm controls. First responses were 0.599/1.562 seconds for q35 and
0.570/1.392 for microvm, warm/cold-entry. Process RAM differed by about
3 MiB. These are single pilots with the same upstream binary, not RHEL RPM
tests. A later [packaged RHEL 9.8 q35 test](RHEL-Q35-RESULTS.md) passed
without our QEMU patch: 0.655/1.437 seconds warm/cold-entry, about 94 MiB
process PSS and both second checkpoints verified. This uses older file
mapping, not the recently merged Fast Snapshot Load code. Continue with
q35 before requiring microvm packaging.

A later [two-fix RHEL scratch build](DOWNSTREAM-BUILD.md) passed the full
workload and was [installed on the test host](DOWNSTREAM-INSTALL.md). The
[offline split experiment](OFFLINE-SPLIT.md) then removed the temporary
conversion VM: one warm pair measured the second complete checkpoint at
7.466 seconds versus 8.455 seconds with conversion. It still captures full
RAM. This is a correctness pilot, not a new matched hypervisor comparison.

The subsequent [six-pair comparison](SPLIT-FIRECRACKER.md) confirms the
remaining gap. Warm median first responses were 0.627/0.596 seconds for
QEMU/Firecracker. First complete checkpoints took 4.494/5.722 seconds;
second complete checkpoints took 7.630/5.617 seconds. QEMU's source process
exited at 1.945 seconds versus 2.353 for Firecracker. The extra time follows
process exit and includes RAM conversion and flushing. These are medians
of three pairs per cache condition, not a new p95 result or a capacity test.

The latest [retained-RAM experiment](OFFSET-RAM.md) removes the full RAM
copy while preserving zero pages and the durability rules. Six fresh pairs
measured second saves at 5.763/6.366 seconds warm/cold-entry, versus
7.263/8.157 with copying. Those values are close to the preceding
Firecracker reference, 5.617/6.223 seconds, from a separate series. The
third cold-entry save took 8.053 seconds. All twelve corrected runs passed
three saves and restores. A new [Firecracker control](THIRD-CHECKPOINT.md)
now passes the same third-save sequence: medians are 5.491/7.997 seconds
warm/cold-entry, versus QEMU's earlier 5.644/8.053 seconds. These are separate
series with matching guest, device and cache rules. Whole-worker capacity
and real OpenShell actions remain unmeasured.

This is a recommendation for the next prototype, not a product selection.
Earlier upstream QEMU tests use an experimental patch. The two packaged
RHEL lifecycles passed without it; that small sample does not exclude the
connection-reset race. We still need security and failure tests,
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
- [QEMU demand-read profile](QEMU-DEMAND-PROFILE.md): page counts, CPU stacks and the next loading experiment.
- [QEMU file-mapping results](QEMU-FILE-MAPPING-RESULTS.md): warm/cold pilots, repeated checkpoints and the remaining save cost.
- [QEMU file-mapping research](QEMU-FILE-MAPPING.md): existing support and mailing-list discussions.
- [QEMU engineering follow-ups](QEMU-FOLLOWUPS.md): reset ordering, demand loading, later snapshots and an optional external pager.
- [RHEL QEMU availability](RHEL-QEMU.md): existing RAM support, the microvm packaging gap and the proposed team request.
- [q35 smoke test](QEMU-Q35.md): same-binary machine comparison and the next RHEL package test.
- [Next checkpoint test](NEXT-CHECKPOINT.md): why the second save costs more and how to compare it fairly.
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
