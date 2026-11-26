# Method and limits

We compared the host programs that run VMs, called hypervisors: QEMU,
Firecracker and Cloud Hypervisor (CH). A Python test runner started the VMs,
asked the Rust kata-agent inside each VM to manage OCI containers, saved state
and checked the restored application. OCI is the standard container image
format. No test sent an OpenShell or Agent Sandbox request, or used the Kata
shim that normally connects Kubernetes container operations to a VM.

## Terms used in this study

| Term | Meaning here |
|---|---|
| Host / guest | The physical Linux test server / the operating system inside a VM. |
| Checkpoint or snapshot | The saved memory, virtual-device state and disk files required to continue an application. |
| Freeze / thaw | Pause the application's container processes / let them continue. The kata-agent can still run while containers are frozen. |
| Source VM | The original running VM, before its state is saved. Ending its process is what older notes call source destruction or teardown. |
| Fresh-process restore | Start a new hypervisor process and load saved state. The application continues from its saved point. |
| Second checkpoint | Let a restored application change data, save it again, then check another restore. |
| Independent clones | Two VMs started from one saved state, each with private writable memory and disks. A write in one must not change the other. This alone does not prove fresh security identities. |
| Warm / cold snapshot files | Saved files already in the host's RAM cache / those file pages removed from that cache before restore. |
| Eager / demand-paged restore | Load all saved RAM before continuing / load RAM pages as the guest uses them. QEMU's tested demand-paged path also loads the rest in the background. |
| Median / p95 | The middle timing / a time by which at least 95% of the selected measured runs finished. |
| RPC | A request to a service in another process. Here it usually means a management request to kata-agent inside the VM. |
| vsock | A host-to-guest communication channel that does not need an IP network card. |
| Manifest | A file that lists a checkpoint's required files, hashes and compatibility information. |

## Test system

Most runs used `virtlab2400`, an Intel Xeon Gold 5512U server running RHEL
kernel `5.14.0-687.55.1.el9_8.x86_64`. Linux KVM provided hardware
virtualization. OpenShift and other host services stayed running.

Podman ran a test container around the host-side tools. The runner started one
test container at a time; clone tests could start two VMs within a test. A
timing was accepted only if the host CPU was at least 70% idle during the run.
A run below that threshold stayed in the records but was excluded from the
performance table. Passing the application-state checks and passing this
host-load rule are separate results.

The main same-disk tests used:

| Item | Setup |
|---|---|
| QEMU | `11.1.91`, source `a7ae6d28cc50`, x86 `microvm` machine. Later runs added the private connection-reset patch. |
| Firecracker | `v1.18.0`, File memory backend, which maps the saved RAM file and loads pages as used. |
| CH | `v53.0`, Copy restore, which loads RAM before the application continues. OnDemand was not qualified. |
| VM resources | One virtual CPU and 1.5 GiB RAM. |
| Guest software | Same Kata kernel, Rust kata-agent and test probe. The probe is the application that creates and checks test data. |
| Container disk | Same 512 MiB ext4 filesystem image, built from a Debian OCI image plus the probe. Each run receives its own writable copy. |
| Application state | 1 GiB of nonzero data retained in RAM. First response checks 64 KiB; later response reads and hashes all 1 GiB. |

QEMU Fast Snapshot Load came from the master source build. The earlier QEMU
11.1.3 executable does not have that feature. It saves RAM at mapped locations
in a file, then uses Linux userfaultfd to handle missing RAM pages on restore.
userfaultfd lets a userspace loader supply pages when the guest first touches
them. A second QEMU thread loads the remaining RAM in the background.
Firecracker File relies on Linux file-mapping page faults.

The container disk SHA-256 is
`7e8c0530f7718d791359fb00ceb9398219b26354565a13f547b757fbaa353b06`. A SHA-256
hash identifies file contents. Recorded executable and guest hashes let us
check which files each test used.

## What each lifecycle test does

1. Boot a VM and start the test containers through kata-agent. Record the
   application's memory and file contents.
2. Pause the application containers and verify they stopped changing data.
   Stop the VM's virtual CPUs and save memory and device state.
3. End the original hypervisor process. Copy its writable disk and write the
   checkpoint files to storage. Seal the files with fs-verity, Linux's
   file-content integrity check, and publish the completed manifest.
4. Make a private writable disk copy and start a new hypervisor process.
   Load saved state with the application containers still paused.
5. Reconnect to kata-agent, correct the guest clock and refresh its random
   number generator state. Let the application continue and check its data.
6. Where specified, change data and save/restore again. Start two VMs from a
   saved checkpoint and check that each can write without changing the other.
   Finally, check that the test left no hypervisor process running.

Successful process-exit tests do not prove power-loss recovery, persistent
volume consistency or production isolation. Tests that omitted file sealing,
such as the separate cache-policy clone check, are labelled in their reports.

## Timer boundaries

| Timer | Starts | Ends |
|---|---|---|
| Durable checkpoint | Request to pause application containers | Original VM process exited; VM and writable-disk files written, sealed and listed in a published manifest. |
| First response | Local restore request, before making a private disk copy | Agent connected; guest clock and random state repaired; application continued; first 64 KiB check passed. |
| Resume through full check | Same local restore request | Application read and checked all 1 GiB. |
| Resume API call | Send QEMU `cont` or Firecracker's resume command | Matching management reply received. This is only part of restore. |

In this report, **durable** describes the runner's file-sync and publication
steps. We have not tested abrupt power loss. The snapshot files were already
on the local host when restore started. Downloading them from remote storage,
OpenShell scheduling, credentials and network admission are outside the
timers.

## Cache and integrity checks

Linux keeps recently used file contents in host RAM, called the page cache.
Warm runs checked that snapshot pages were present there. Cold-entry runs
removed the snapshot files' cached pages and checked none remained before
restore. They did not empty the whole host cache: the guest image, kernel,
hypervisor executable and host services were outside this eviction.

Reading a whole snapshot to compute a hash also puts its pages in cache.
Earlier full-hash tests therefore hid some demand-paging benefits. Later
sealed-file tests checked the held fs-verity file roots instead of rereading
all data before restore. This protects file integrity in the tested path; a
product also needs trusted checkpoint metadata and access control.

QEMU's separate `drop-cache` file option concerns virtual-disk cache handling
when activating restored disks. The latest test sets `drop-cache=false` on
both incoming disk file nodes. It uses an unchanged base image and a newly
copied private writable disk with no external writer. A shared disk modified
outside the host's cache coherence can require invalidation. See [the cache
report](RESUME-PROFILE.md#controlled-configuration-change).

## Repeated comparisons and diagnostic runs

QEMU and Firecracker alternated order within each pair. CH ran later in
separate series. We calculate p95 by sorting accepted times and taking the
nearest-rank sample. For 35 runs, that is the 34th value; for 30, the 29th.
These samples cannot establish a reliable p99 or production failure rate.

| Series | Runs and selection | What changed |
|---|---|---|
| Original same-disk | Warm: 35 accepted QEMU, 34 Firecracker, 34 complete pairs. Cold: 35 accepted pairs. CH: 35 warm and 35 cold runs, separately. | Shared OCI disk; QEMU Fast Snapshot Load. |
| Empty-connection control, `prm35b` | 35 cold pairs, all accepted. | Open/close a vsock connection before QEMU's first agent request. Three requests still needed a quick retry. |
| Direct full read, `efr35` | 35 cold pairs, all accepted. | Start QEMU's 1 GiB read after the first response, while RAM still loads. |
| Private reset patch, `gtw30` / `gtc30` | 30 warm and 30 cold pairs; all 120 runs accepted. | Experimental QEMU patch; no empty connection, fixed wait or shorter request deadline. |
| Resume-command controls | Ten warm pairs with default QEMU disk-cache policy, then five warm and five cold pilot pairs with cache retained. | Measure the resume command separately; test `drop-cache=false`. |
| Latest cache validation, `rcw30` / `rcc30` / `rcc31` | 122 attempts, all state checks passed, 121 accepted timings, 120 runs selected as 30 complete pairs per condition. | Repeat the private-disk cache setting without diagnostic tracing. |

One cold Firecracker validation run failed the host-load rule. We kept it and
its accepted QEMU partner in the data, then added one pair. The latest table
excludes that unmatched QEMU result. `paired_comparisons` in
[data/resume-profile.json](data/resume-profile.json) lists the selected runs.

The reset-patch executable SHA-256 is
`4063b57d8c82d8feb13f50df084302c92b922b3fe4746ce0ec1bafb9ac660f7b`. Its source
is `a7ae6d28cc50` plus the experimental patch. The request deadline stayed two
seconds. The records time QEMU's `cont` separately from the first agent
request, although both sit inside the runner's `agent_connect` phase.

Diagnostic runs add event logs or `strace`, which records host kernel calls
and their durations. Tracing changes execution time. Those runs explain causes
and stay out of performance tables. We traced only the test process; no
host-wide tracing setting changed. The diagnostic cache experiment used the
same underlying source plus trace points. See [Resume
profile](RESUME-PROFILE.md).

## Why the full-read scheduling changed

An early runner waited for QEMU's background RAM loading to finish before
asking the application to read all 1 GiB. Firecracker started that read right
after the first response. Those totals included different waiting. The
direct-read control starts both reads after the first response. QEMU then
keeps the snapshot file until background loading finishes.

`full_response_seconds` ends when the guest completes that read and hash.
`resume_total_seconds` can include later loader waiting and runner cleanup.
The correction changed the full-read comparison, not first-response latency.

## Device and disk-write controls

In the earlier resume-profile comparison, QEMU had a virtual network card,
memory balloon and virtio console. Firecracker had disks, vsock and a
random-data device, but no network card or
balloon in these runs. A balloon allows the guest to return memory to the
host; it is not required for save/restore. Neither workload sent network
traffic. These differences apply to that historical comparison.

The tested Firecracker configuration defaults to `cache_type=Unsafe` when the
runner omits that field. It does not advertise guest disk-flush support. An
API-only check accepted `Writeback`, which does support guest flushes. A flush
asks storage to finish writes that the guest needs to preserve. Both
checkpoint paths sync and seal files after ending the original VM.
That does not make their running-guest flush
behavior equal.

The later [matched-device comparison](MATCHED-DEVICES.md) ran 30 accepted
pairs per cache condition with one NIC on both VMs, no balloon, and explicit
Firecracker `Writeback` against QEMU `cache.no-flush=false`. It checks NIC
presence before save and after restore, with a fresh private host TAP each
time. No network traffic runs. Consoles and host-to-guest connection
implementations still differ. Changed profiles use new snapshots.

A separate five-pair memory pilot per cache condition samples after the
first small response, then at 0.25, 1, 5 and 30 seconds. The full 1 GiB read
runs only afterward. The application heartbeat keeps writing a small file.
Sample collection takes about a tenth of a second; the first observation is
a window, rather than a count at the exact response instant. Actual sample
times and collection costs are in the data. These runs stay outside ordinary
restore-latency tables because their full-read timer includes the 30-second
wait. Process PSS, cgroup charges and file residency are separate counts.

## Earlier tests

The initial QEMU lifecycle used a 512 MiB VM and a small probe. The later
matched small-container series used 512 MiB VM RAM and 64 MiB retained data,
with QEMU 11.1.3 stream save, CH Copy and Firecracker File. QEMU and CH used
virtio-fs, which lets the guest access host directories through virtiofsd;
Firecracker used a virtual block disk. All 90 warm runs passed the load rule.

The earlier 1 GiB first-use series kept the guest and probe the same but still
had those different storage paths. It ran 30 warm and 30 cold rounds per
backend. The later same-disk tests removed the container-disk difference.
Their host-to-guest connection implementations still differ.

The verified local-cache test used 512 MiB VMs and 64 MiB retained data. Its
fast times describe already staged and verified files. Firecracker Diff used a
full memory snapshot plus later changed-page files and a private Python
userfaultfd loader. Diff times exclude making the first full base. Do not
compare either setup directly with the 1 GiB same-disk test.

## Interpretation

The checked response comes from a synthetic application. It does not include
an OpenShell request, placement, policy, credential renewal, network setup,
traffic admission or a completed agent tool action. We have not established
how much wake delay agents tolerate, memory capacity, or cost per sandbox.

The full 1 GiB scan touches every application page. The later memory pilot
observes a small request followed by 30 seconds before that scan. It does not
measure whole-worker capacity. That requires concurrent restores from one
shared snapshot, accounting for private RAM, file cache, the worker and any
loader. Saved files must remain available while a running VM needs them.

No arm64 KVM timing, compatible cross-node restore, host reboot, power-loss
recovery, CSI persistent-volume test or production security qualification was
completed. Building an arm64 QEMU executable does not prove that a VM boots or
restores on an arm64 KVM host.
