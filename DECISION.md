# Red Hat backend decision

## Recommendation

Start the OpenShell density prototype with **QEMU**. Test **Firecracker**
through the same worker interface. Keep **Cloud Hypervisor (CH)** as a
reference. Here, a backend is the hypervisor program that runs each VM. The
density design aims to free host RAM while agents are idle, so one OpenShift
node can hold more sandboxes over time.

Choose a supported product backend after measuring a real OpenShell agent
request, memory capacity, storage behavior and failure recovery. Assign Red
Hat runtime, security, storage, release and support owners for that work. Our
current tests called the Rust kata-agent inside each VM directly. They did not
call OpenShell, Agent Sandbox or the Kata shim.

## Why start with QEMU

Red Hat already ships QEMU and has a team that maintains it. That reduces the
work needed to own security fixes, updates and support. A small QEMU build can
omit GPUs, device passthrough and software CPU emulation.

The prototype needs Linux KVM hardware virtualization, VM save/restore, QMP
control commands, virtual disks, networking, a host-to-guest connection,
random data and a console. A memory balloon lets the guest return RAM to the host. Free-page reporting
lets the guest identify unused memory pages that the host can discard. Both
may reduce running-VM RAM use; neither is required for save/restore. The reduced
QEMU 11.1.3 executable was about 9 MiB. That excludes shared libraries and VM
RAM. The newer Fast Snapshot Load build needs its own size and memory check.
The size of a general QEMU installation does not measure this reduced setup.

QEMU now gets close to Firecracker's cold first-response time in our test. It
still needs qualification of Fast Snapshot Load, the experimental
connection-reset patch and the rule for retaining private disk caches. Fast
Snapshot Load came from QEMU master, not the earlier 11.1.3 release.

## Why keep the other two candidates

**Firecracker** remains faster with warm snapshot files. Its narrow device set
and block-disk model fit the proposed worker. Red Hat would need a new support
commitment. The tested API has no virtio-fs shared-directory device. It also
stores a disk path in the snapshot; that path must exist when loading it. Our
test gave each VM a private view of filesystem mounts with a stable path. A
product version needs an OpenShift security review. Firecracker's Diff
snapshots, which save changed memory pages after a full base snapshot, remain
developer preview. Our custom userspace loader for them is a prototype.

**CH** already runs Agent Substrate's VMs. Its narrower scope and Rust
implementation are useful properties. Our CH v53 tests used `Copy`, which
loads RAM before the guest continues. We have not qualified `OnDemand`, its
option for loading memory as it is used. Red Hat would need a team to own
releases, security response and support if CH became the product default.

## What the measurements say

Times below are p95 in seconds: at least 95% of the selected measured runs
finished within that time. Warm files were in the host's RAM cache; cold
snapshot files were removed from it before restore. The application retained 1
GiB of data in a 1.5 GiB VM.

| Measurement | QEMU, latest experimental setup | Firecracker, same comparison | CH, earlier separate Copy test |
|---|---:|---:|---:|
| First small response, warm | 0.614 | 0.498 | 1.712 |
| First small response, cold | 1.577 | 1.616 | 4.177 |
| Full 1 GiB check, cold | 4.007 | 4.696 | 5.422 |
| Save complete first checkpoint, cold | 5.333 | 5.384 | 5.454 |

A checkpoint is the memory, device state and disk files saved so the
application can continue. The save timer includes ending the original VM
process and writing and checking the saved files. The first response checks
only 64 KiB of application data, after a new VM process has loaded enough
state to continue. It is not a completed agent task.

The latest QEMU/Firecracker table uses 30 complete accepted pairs per cache
condition. All 122 application-state tests passed. One Firecracker run failed
the host-load rule; an extra pair supplied the replacement. QEMU had no first
management-request retry in its 61 restores. Its network card, memory balloon
and console still differ from Firecracker's device setup. Guest disk-flush
behavior also differs. These numbers cannot choose a product backend alone.
See [Method](METHOD.md) and [Results](RESULTS.md).

## Selection gates

Before selecting a supported backend:

1. **Make the comparison fairer.** Use a network card on both QEMU and
   Firecracker. Test a baseline without a balloon on either, then measure
   memory-return features separately. Test Firecracker `Writeback`, which
   supports guest disk flushes, against the existing default-cache result.
   Keep each change visible in the records and create new snapshots.
2. **Measure an OpenShell task.** Time a resume request through a working
   endpoint and a completed agent/tool action. Run at least 30 accepted
   warm and cold cases per backend. Keep failed and excluded runs. Record
   median, p95, CPU time, storage reads/writes and peak memory. Include an
   action that reads much of the saved memory.
3. **Test correctness and isolation.** Repeat host/VM communication isolation
   with the patched QEMU. Test cancellation, missing or damaged snapshot files,
   a failed memory loader, worker and host restarts, and restore on another
   compatible host. Make sure only one running copy of a sandbox can write
   storage or serve requests. Preserve files while a running VM needs them.
   Check clocks, fresh random-number state, credentials and network policy.
4. **Measure capacity.** Run many idle and waking sandboxes within a declared
   node memory and storage budget. Count guest RAM, hypervisor memory, saved-file
   cache, loader memory and the worker itself. Observe memory after one small
   request followed by idle time, before reading all saved RAM. QEMU loads
   remaining RAM in the background; Firecracker File loads pages as used.
5. **Own the released version.** Use a supportable QEMU release with the
   required feature, or accept the cost of maintaining patches. Qualify CH
   OnDemand before judging its demand-paged path. Test Firecracker's saved
   disk paths and any Diff loader across worker restart. Assign a team for
   releases, security updates, escalation and supported host/guest versions.

If QEMU passes these checks and meets the product latency and capacity
targets, select it for the density profile. If Firecracker passes the same
checks and meets targets QEMU misses, select Firecracker. Keep CH as a product
candidate if its OnDemand results or Substrate compatibility justify another
support commitment. This study does not change Substrate's CH default.
