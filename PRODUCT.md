# Product path for OpenShell on OpenShift

This is a proposed design. The experiments ran real VMs and containers but did
not send an OpenShell request. A hypervisor is the host program, such as QEMU,
that runs a VM. The guest is the operating system inside that VM. The Rust
kata-agent runs inside the guest and starts and controls containers.

## One product, two execution profiles

Keep one OpenShell sandbox API, identity, policy and user experience. Offer
two ways to run the sandbox. A Kubernetes **Pod** is a group of containers
scheduled together. A **worker Pod** in the density design runs VM processes
for multiple sandboxes, rather than one Pod per sandbox.

| Profile | How a sandbox runs | Suspend behavior |
|---|---|---|
| Standard | OpenShell uses Agent Sandbox, with a Pod for each sandbox. Kubernetes container operations reach the VM through the Kata runtime shim, then kata-agent. | Agent Sandbox's inspected `Suspended` mode deletes the Pod. It keeps the Sandbox object and persistent disks, but loses guest RAM and running processes. |
| Density, proposed | OpenShell assigns sandboxes to a pool of worker Pods. Each active sandbox has a VM. The worker calls kata-agent directly to manage its containers. | Save VM memory, device state and private disk files. End the VM process while idle. Start a new process and load that state when needed. |

Saving those files is called a **checkpoint**. Restoring one lets an
application continue from where it paused. It differs from starting the
application again with the same persistent disk.

In the code inspected for this study, OpenShell's public `SuspendSandbox` and
`ResumeSandbox` interfaces exist, but the inspected production compute drivers
do not complete a memory-preserving suspend and restore. A compute driver is
the component OpenShell calls to create, stop and manage sandboxes. The
proposed density worker belongs behind that interface.

The new QEMU file converter would sit in the compute driver's host-side
QEMU controller, after normal migration and QEMU process termination,
before checkpoint publication. Today it is a Python function in our test
runner. No OpenShell driver has been changed. A supported QEMU export API
could replace the converter; that choice needs a maintenance decision.

The density profile does not add memory-preserving suspend to the standard
profile. That needs separate changes through Kata, its shim, the Kubernetes
container runtime interface (CRI) and Pod management.

A separate OpenShell/Kata study measured about 27.1 GiB for 100 idle
sandboxes. That is context for reducing idle RAM, not a result from this
three-hypervisor study. Judge the density design by whole-node capacity and
cost, including saved-file cache and storage, and by time to an agent action.

```mermaid
flowchart LR
  User[OpenShell client] --> API[OpenShell API and policy]
  API --> Driver[Density compute driver]
  Driver --> State[(Sandbox placement and active-copy record)]
  Driver --> Worker[Pool of OpenShift worker Pods]
  Worker --> Gate[Per-sandbox network rules]
  Worker --> VM[VM for each active sandbox]
  VM --> Agent[Rust kata-agent]
  Agent --> OCI[Application containers]
  Worker --> Cache[Checked local snapshot files]
  Cache --> Store[(Snapshot storage)]
```

Kubernetes schedules and replaces worker Pods. Waking an agent does not
require creating a new Pod each time. The worker must enforce each sandbox's
network rules: Kubernetes NetworkPolicy applies to the worker Pod and cannot
distinguish the VMs inside it.

## Image and storage model

An OCI image is a container image: application files plus settings such as the
startup command. The prototype exported an image's files from a stopped Podman
container and put them into an ext4 virtual disk. It did not execute the image
on the host. Kata mounted that disk and started the test containers. The test
supplied a fixed process description rather than all image settings.

The product needs to read the image's content digest and configuration through
OpenShell. Prepare a read-only base disk cached by that digest, then give each
sandbox its own writable disk or copy-on-write layer. Copy-on-write shares
unchanged data and saves each sandbox's changes separately. Adapt OpenShell's
existing VM image cache before building a new image path. Pass the resolved
startup command and container settings to kata-agent.

A checkpoint must capture the writable files that match the saved VM state.
Two restored VMs must not write the same disk copy. A persistent volume needs
its own consistency and ordering rules; it cannot be assumed to be safe just
because VM RAM was saved. Test Kubernetes CSI storage before supporting it.
Reject storage that cannot meet the promised restore behavior.

## Suspend contract

The worker needs the following sequence. These are product requirements, not
claims that the current experiment implements an OpenShell worker.

1. Record that suspend has started. Stop admitting new requests to this
   running copy of the sandbox.
2. Pause every application container, called **freezing**, and verify the
   pause completed. The kata-agent can still manage them. Finish required
   storage writes and external activity, or reject the storage configuration.
   This is what technical notes mean by **quiescing** the workload.
3. Stop the VM's virtual CPUs. Save memory and virtual-device state. Capture
   the private writable disks, write required files to storage and check
   their contents. Record the hypervisor, machine type, CPU, guest version,
   devices and required files in a trusted manifest.
4. End the original VM process and release its host resources. Make the
   checkpoint visible only when all required files are complete. Return
   its reference only after that publication succeeds.

Stopping virtual CPUs alone does not prove that files or an external service
are in a consistent state. A successful QEMU save reply also does not prove
that an external device kept its file handles. Our earlier virtiofsd test lost
a handle to a file that was open but already deleted from its directory. The
later block-disk path avoids that particular external file server.

## Resume contract

1. Locate the saved files locally or download them. Check the checkpoint's
   identity, contents and host/CPU/device compatibility. Keep files available
   until every running VM or memory loader has stopped needing them.
2. Allocate private writable disks, network endpoints and a new host-to-guest
   communication channel. Start a new hypervisor process and load saved
   state. Keep application containers paused while kata-agent runs.
3. Reconnect to kata-agent. Correct the guest clock and refresh the kernel's
   random-number generator, so clones do not simply continue identical saved
   random state. Refresh OpenShell credentials and apply current policy.
4. Authorize the new running copy, let the application continue, check that
   it is ready, then allow network traffic. Ensure the old copy cannot serve
   requests or write storage, including after a worker or controller crash.

Technical designs call each running attempt an **execution generation**.
**Fencing** means preventing an old generation from continuing to act as the
sandbox. The placement record must identify the only authorized copy. That
record and the checkpoint manifest must survive a worker restart. If suspend
failed halfway through, recovery must decide which copy may run before
admitting traffic. A clone needs private writes and a deliberate new identity,
not just a second process with copied credentials.

Firecracker's snapshot records a disk path. The prototype gives each VM a
private view of host filesystem mounts, called a **mount namespace**, so the
saved path exists but points to that VM's disk. A product must enforce this
without exposing other sandboxes' files. Moving a checkpoint to another node
also needs a stated CPU and kernel compatibility policy.

## Delivery stages

The [QEMU engineering follow-ups](QEMU-FOLLOWUPS.md) collect private patch
review and design questions for a Red Hat team discussion. Current development
targets QEMU's performance and snapshot features against the Firecracker
reference. Profile QEMU's internal handler next. A shared external pager is
a later option.

1. Resolve the [memory-capacity gate](MATCHED-DEVICES.md) before choosing the
   first worker backend. QEMU remains the Red Hat ownership candidate;
   Firecracker is the density comparison. Then build one private density
   compute driver with one worker Pod and two sandboxes.
   Through the OpenShell API, run an agent action, save its state,
   end its VM process, restore it and complete another action. Keep the same
   sandbox endpoint. Prove that only the authorized copy serves requests.
   Test the other candidate through the same interface; keep CH as a reference.
2. Compare warm, cold and simultaneous restores with that agent workload.
   Record time to a ready endpoint and completed action, CPU, storage
   reads/writes, peak and steady memory, saved bytes, cache hits and failures.
3. Test per-sandbox network rules, credentials, host-device access, allowed
   system calls, snapshot permissions, worker crashes, host restarts and
   restore on a compatible second node. In particular, verify vsock cannot
   reach host services or another sandbox.
4. Pin the hypervisor, kernel, agent and images by content hash. Test updates,
   rollback and restoration of older snapshots. Release only host, guest and
   storage combinations that pass those checks, with measured capacity limits.

Keep the standard Agent Sandbox/Kata deployment option in the same product.
Its memory-preserving suspend feature is separate work. This study does not
add an Agent Substrate backend or change its worker RPCs, the messages used
between its control components and workers.
