# Red Hat backend decision

## Recommendation

Keep **QEMU** as the Red Hat ownership candidate and **Firecracker** as
the density comparison. Resolve the memory-capacity gate before choosing
the first OpenShell worker backend. Keep **Cloud Hypervisor (CH)** as a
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

QEMU has close first-response times in the matched-device test. Its original
Fast Snapshot Load path loads all saved RAM in the background. Later
[file-mapping pilots](QEMU-FILE-MAPPING-RESULTS.md) use an existing alternative:
Linux loads pages as accessed. Process RAM stayed near 77/78 MiB warm/cold,
versus Firecracker's 63/63 MiB, and repeated restore passed. Those single
pilots do not establish capacity. The second QEMU checkpoint still costs
8.43/9.01 seconds using a temporary-VM conversion.

The [RHEL source review](RHEL-QEMU.md) finds the RAM-file mechanism in RHEL
9.4+ and RHEL 10. The RPM does not ship the x86 microvm profile or qboot.
Product work must cover the chosen machine profile, a supported control
interface, repeated checkpoints, the experimental connection-reset repair
and private disk-cache rules. The [q35 smoke test](QEMU-Q35.md) passed with
close first responses and about 3 MiB more process RAM in its single pilots.
The [packaged RHEL 9.8 q35 pilots](RHEL-Q35-RESULTS.md) then passed without
our QEMU patch: 0.655/1.437 seconds warm/cold-entry at about 94 MiB process
PSS. That uses older file mapping, not the newer Fast Snapshot Load code.
Continue with q35 before making microvm support a requirement. Product
qualification remains open.

## Why keep the other two candidates

**Firecracker** has a small warm first-response advantage in the repeated
timing profile. Its lazy File path avoids QEMU's original background RAM
load; QEMU's later file-mapping pilots reduce that gap. Its narrow device set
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
| First small response, warm | 0.612 | 0.588 | 1.712 |
| First small response, cold | 1.535 | 1.787 | 4.177 |
| Full 1 GiB check, cold | 4.000 | 4.912 | 5.422 |
| Save complete first checkpoint, cold | 5.304 | 5.236 | 5.454 |

A checkpoint is the memory, device state and disk files saved so the
application can continue. The save timer includes ending the original VM
process and writing and checking the saved files. The first response checks
only 64 KiB of application data, after a new VM process has loaded enough
state to continue. It is not a completed agent task.

The latest QEMU/Firecracker table uses 30 complete accepted pairs per cache
condition. All 122 application-state tests passed. One warm QEMU run failed
the host-load rule; an extra pair supplied the replacement. Neither VM has
a balloon. Both have a NIC and guest disk-flush support enabled. Consoles and
connection implementations still differ. No accepted QEMU restore retried
its first agent request. CH ran earlier with a different profile, so its
column is context, rather than a matched three-way ranking.
See [matched devices and memory](MATCHED-DEVICES.md).

The separate five-pair memory pilot per cache found about 1,196 MiB of VMM
process PSS for QEMU after 30 seconds, versus 63 MiB for Firecracker, with
similar warm and cold results. PSS counts resident process pages and divides
shared pages among their users. All later full-state checks passed. QEMU
loads the remaining saved RAM in the background; Firecracker File leaves
unused pages in its file. These process counts are not a whole-worker
capacity measurement. This is the main unresolved density tradeoff.

A [private follow-up](DEFERRED-LOAD.md) kept QEMU near 48 MiB of process PSS
by delaying background loading. Four warm/cold lifecycles passed, including
another save before reading all RAM. The remaining pages added 0.89 s warm
or 2.80 s cold to that next save. Later full scans also took longer. This
removes the assumption that QEMU must always load all RAM immediately; it
does not settle worker capacity or the best policy for a real agent.

## Selection gates

Before selecting a supported backend:

1. **Resolve the memory gate.** The NIC/no-balloon/Writeback timing control
   and single-VM memory pilot are complete. Now restore 1, 2, 4 and 8 copies
   from the same immutable snapshot within a declared host budget. Measure
   the whole worker and shared file cache, rather than multiplying process
   memory figures. Qualify CH OnDemand as a demand-paged control.
   Profile QEMU's deferred fault path and test bounded read-ahead before
   committing to its loading policy.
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
   cache, loader memory and the worker itself. The single-VM pilot already
   observes one small request followed by 30 seconds before reading all RAM.
   QEMU loads remaining RAM in the background; Firecracker File loads pages
   as used. This does not establish whole-node sandbox capacity.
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
