# Product path for OpenShell on OpenShift

## One product, two execution profiles

OpenShell keeps one sandbox API, identity, policy and user experience. The
execution profile decides where the sandbox runs.

| Profile | Placement | Container path | Suspend today |
|---|---|---|---|
| Standard | One Agent Sandbox Pod per sandbox | CRI and Kata shim, then kata-agent and a VMM | Agent Sandbox `Suspended` deletes the Pod. It keeps the Sandbox object and PVCs, but loses guest RAM and running processes. |
| Density, proposed | A pool of OpenShell worker Pods; one microVM per active sandbox | Worker talks to kata-agent directly to start OCI containers | Requires new memory checkpoint and restore code. |

The density worker belongs behind OpenShell's compute-driver boundary. It
keeps the public `SuspendSandbox` and `ResumeSandbox` contract while owning
placement, snapshot references and execution generations. The existing
inspected compute drivers do not complete memory-preserving suspend. The
standard profile does not gain that feature merely because the density
worker exists. A later standard-profile memory restore needs work in Kata,
the shim, CRI and the Pod lifecycle.

A separate OpenShell/Kata study measured about 27.1 GiB for 100 idle
sandboxes. That is context for why an idle-memory-saving path matters, not a
result of this three-VMM study. The density worker must be judged by whole
node capacity and cost, including snapshot cache and storage, as well as
time to a useful agent action.

```mermaid
flowchart LR
  User[OpenShell client] --> API[OpenShell API and policy]
  API --> Driver[Density compute driver]
  Driver --> State[(Placement and generation state)]
  Driver --> Worker[OpenShift worker Pod pool]
  Worker --> Gate[Per-sandbox network and traffic gate]
  Worker --> VM[microVM per active sandbox]
  VM --> Agent[Rust kata-agent]
  Agent --> OCI[OCI containers]
  Worker --> Cache[Verified local snapshot cache]
  Cache --> Store[(Snapshot store)]
```

Kubernetes schedules worker Pods and replaces failed workers. It does not
create a Pod for every density sandbox on each wake. OpenShell still owns
sandbox placement and admission. Kubernetes NetworkPolicy applies to the
worker Pod, so the worker must enforce each sandbox's network policy inside
that Pod.

## Image and storage model

The prototype can put an OCI image into an ext4 block disk and start its
process through kata-agent. The image builder stopped a Podman container,
exported its root filesystem, and formatted the disk. It did not run the
image on the host. The test fixture still supplied a fixed process spec.

The product path must resolve the image digest and OCI config through
OpenShell, prepare a digest-keyed read-only base image, and give each
sandbox a private writable disk or COW layer. It must pass the resolved
process spec to Kata. The existing OpenShell VM driver caches prepared
ext4 images; that is the first image path to adapt. Checkpoints must include
every writable disk and volume state tied to that VM generation. Shared
writable disks between clones are forbidden. Storage types that cannot be
captured consistently need explicit rejection. CSI and durable volumes need
their own ordering test before support.

## Suspend contract

1. Record suspend intent and fence new requests for the current generation.
2. Freeze every workload container and verify that the freezer completed.
   Quiesce or reject storage that cannot preserve the promised file state.
3. Stop vCPUs, save VM and device state, capture private writable storage,
   sync and verify all required files. Record backend, machine, CPU, guest,
   device and backing-file compatibility in a trusted manifest.
4. Tear down the source VMM and its host resources. Publish one complete
   checkpoint atomically. Return a reference only after publication.

A stopped vCPU alone does not make filesystem state consistent. A successful
QMP migration response alone does not prove that every external device or
file handle survived. The open-unlinked-file failure in virtiofsd is a
concrete example.

## Resume contract

1. Fetch or find the checkpoint in a bounded verified local cache. Pin its
   files for as long as a running VMM or pager needs them. Check identity,
   generation, backend, CPU and device compatibility.
2. Allocate new private disks, network, vsock endpoints and process
   resources. Start a fresh VMM and load state with workloads still frozen.
3. Reconnect kata-agent. Repair guest realtime and reseed the kernel CRNG.
   Refresh OpenShell credentials and current policy before thaw.
4. Admit the new generation, thaw workloads, check readiness, then open
   traffic. Fence the old generation even after a controller or worker crash.

The checkpoint manifest and placement record must survive a worker restart.
An incomplete suspend intent needs reconciliation before either generation
can serve traffic. A clone gets new host resources, disk writes and identity.
The restore contract cannot assume that a path recorded in a VM snapshot
exists on another node. Firecracker's saved disk path needs a stable path
inside each VM's private mount namespace. CPU and kernel compatibility need
an explicit migration policy.

## Delivery stages

1. Build one private OpenShell density compute driver with one worker Pod,
   two sandboxes and QEMU. Demonstrate memory-preserving suspend and resume
   through the public OpenShell API, stable endpoint, independent state,
   source fencing and a completed agent action. Keep a Firecracker adapter
   in the same test contract; CH remains a control.
2. Run matched warm, cold and concurrent trials with the agent workload.
   Record request-to-ready and first-action times, CPU, disk I/O, peak and
   steady memory, snapshot bytes, cache hit rate and failures. Set the
   supported limits from those measurements.
3. Test the security and recovery matrix on OpenShift: per-sandbox traffic
   rules, credentials, seccomp, device grants, local vsock mode, disk and
   snapshot access, worker crash, host restart and cross-node restore.
4. Pin and update VMM, Kata kernel, agent and image assets. Test upgrade,
   rollback and old snapshot compatibility. Release only the profile and
   storage modes that pass the matrix.

The standard Agent Sandbox and Kata path stays a supported OpenShell
deployment option. Memory-preserving suspend for that path is a separate
feature with its own shim and Pod lifecycle work. This study does not add an
Agent Substrate backend or change Agent Substrate worker RPCs.
