# Red Hat backend decision

## Recommendation

Start the OpenShell density prototype with **QEMU** and run **Firecracker**
through the same OpenShell worker contract. Use CH as a control. Fund one
bounded evaluation with named runtime, security, storage, release and support
owners. Do not declare any backend supported until the gates below pass.

QEMU is the first Red Hat candidate because Red Hat already ships and
maintains it. Its reduced CPU-only profile needs KVM, migration, QMP,
virtio block, net, vsock, RNG, console and balloon/page reporting. It does
not need GPU, VFIO or TCG. The reduced QEMU 11.1.3 `microvm` build was
about 9 MiB as an executable; the newer Fast Snapshot Load build needs its
own size and footprint check. Shared libraries and whole-sandbox memory are
separate costs. The broad
QEMU product name is not a measurement of this profile's runtime cost.

Firecracker stays in the prototype because its `File` restore answered the
small hot probe quickly with cold snapshot files. QEMU's private reset gate
now reaches roughly the same cold first-response p95 without priming.
Firecracker remains faster with warm files. QEMU completed the full cold
1 GiB read sooner in the latest series, so both remain useful controls.

Firecracker's block storage model fits the proposed density path. The product
cost is new Red Hat ownership and the limits of its API: no tested virtio-fs
device, a saved disk path that must exist at snapshot load, and Diff snapshots
still in developer preview. A stable private mount namespace handled the disk
path in the prototype; that needs an OpenShift security review.

CH already powers Agent Substrate's microVM path. Its smaller scope and Rust
implementation are useful properties. The tested v53 `Copy` mode loaded RAM
before the first response. An `OnDemand` control was not qualified, so these
numbers cannot judge its best lazy restore. Red Hat would need a named owner
for release, security response and support if CH became the product default.

| Question | QEMU | Firecracker | CH |
|---|---|---|---|
| First cold response, latest p95 | 1.574 s with private gate | 1.594 s | 4.177 s in earlier Copy series |
| First warm response, latest p95 | 0.788 s with private gate | 0.481 s | 1.712 s in earlier Copy series |
| Full cold 1 GiB response, latest p95 | 4.108 s | 4.519 s | 5.422 s in earlier Copy series |
| Full first checkpoint in cold series, p95 | 5.197 s | 5.442 s | 5.454 s in earlier Copy series |
| Demand-paged restore tested here | Yes, Fast Snapshot Load from QEMU master | Yes, File and a private Uffd pager | No qualified OnDemand test |
| Tested RAM load policy | Faults plus background load of remaining RAM | File mapping faults pages as used | Copy loads RAM before the first response |
| Red Hat ownership today | Existing QEMU product and team | New support commitment needed | New support commitment needed |
| Main engineering issue | Qualify the private reset gate, Fast Snapshot Load and private disk-cache policy | Block storage and guest flush contract; Diff and pager maturity | Qualify OnDemand; establish ownership |

QEMU and Firecracker ran in 30 warm and 30 cold pairs for the latest test.
All 60 QEMU restores answered the first RPC without a retry or priming.
CH's Copy values came from an earlier separate series. The table does not
rank all possible builds or settle support. No VMM has met the stated
sub-second p95 goal for both durable first checkpoint and cold first response
with the 1 GiB workload. A warm cache hit or second Diff checkpoint is a
different operation.

## Selection gates

1. Measure one OpenShell resume request through endpoint readiness, first
   useful agent response and first completed tool action. Run at least 30
   accepted warm and cold cases per VMM with one workload and record failures,
   p50, p95, p99 when sample size supports it, CPU, I/O and peak memory.
   Include a memory-heavy action after the first response.
2. Qualify QEMU's private reset gate or replace its Linux-specific buffer-return
   assumption with an agreed reset-completion contract. Guest traces, the old
   connection control and a normal-kernel clone test pass. Keep those as
   regression checks; priming remains a workaround for the original binary.
   Qualify QEMU Fast Snapshot Load from a supportable release build. Test
   Firecracker's disk path and any Diff pager under a worker restart.
   Qualify CH OnDemand before comparing it as a lazy option.
3. Prove one writer and one live generation per sandbox. Test source fencing,
   crash points, corrupt state, host restart, cross-node restore on compatible
   hosts, page-file lifetime, clock and entropy, credential renewal and
   traffic admission. Reject unsupported storage and host kernels.
4. Measure node density and cost with many idle and waking sandboxes. Count
   VMM, guest, snapshot cache, page cache, pager and worker overhead. Set the
   customer wake-delay and cost targets before choosing a winner.
   Include a small request followed by idle time. QEMU's background load and
   Firecracker's File mapping can have different memory costs even when the
   first response takes the same time. The full-scan test does not measure
   that difference.
5. Require a named Red Hat team to own releases, security updates, escalation
   and the supported host and guest matrix.

If QEMU passes these gates and meets the product latency and density targets,
select it for the supported density profile. If its cold tail remains outside
the target and Firecracker passes the same gates, select Firecracker. Keep
CH only if its measured OnDemand path or Substrate compatibility pays for a
separate support commitment. Do not change Agent Substrate's CH default as
part of this OpenShell study.
