# Method and limits

## Test system

Most timing runs used `virtlab2400`, an Intel Xeon Gold 5512U host with
RHEL kernel `5.14.0-687.55.1.el9_8.x86_64`, KVM and OpenShift services.
The runners used Podman and started one test container at a time. Each
accepted timing needed at least 70% host CPU idle time. Runs below that
threshold remain counted as exclusions. Host services were left running.

The main same-disk series used QEMU `11.1.91` at `a7ae6d28cc50`,
Firecracker `v1.18.0` and CH `v53.0`. QEMU Fast Snapshot Load came from
QEMU master in this local build; it is absent from the earlier QEMU 11.1.3
baseline. QEMU used x86 `microvm`, mapped RAM, postcopy file load, virtio-blk
and kernel vsock. Firecracker used `File` memory and a block disk. CH used
`Copy` memory load and the same block disk. All used one vCPU, 1.5 GiB RAM,
the same Kata kernel and Rust kata-agent, and the same 512 MiB ext4 disk
built from a Debian OCI image plus the probe. Disk SHA-256:
`7e8c0530f7718d791359fb00ceb9398219b26354565a13f547b757fbaa353b06`.

The probe retained 1 GiB of nonzero RAM. Its first response checked 64 KiB.
A later response checked the full 1 GiB. This is an OCI container and a
useful state check, but it is not an agent task.

## Timer boundaries

| Timer | Starts | Ends |
|---|---|---|
| Durable checkpoint | Container freeze request | Source VMM exited, VM and writable-disk files synced and sealed, manifest published |
| First response | Local restore request, before private disk copy | Agent reconnected, time and entropy repaired, workload thawed, 64 KiB response checked |
| Resume through full check | Same restore request | Later full 1 GiB check completed |

The snapshot files already existed on the local host at restore start.
Neither a remote download nor an OpenShell API request enters these timers.
The warm arm kept all snapshot file pages resident. The cold-entry arm evicted
those files and verified zero resident pages before restore. It did not evict
the guest image, kernel, VMM binary or host services. It is a cold-snapshot
test, not a cold-host test.

The original same-disk QEMU and Firecracker runs alternated order. One Firecracker warm
run missed the idle gate, leaving 35 accepted QEMU runs and 34 accepted
Firecracker runs, or 34 accepted pairs. All 35 cold pairs passed. CH followed
in separate warm and cold series of 35 accepted runs each. p95 uses nearest
rank. A 35-run p95 is the 34th ordered sample; it says little about p99.

The later QEMU vsock-prime control ran 35 more cold-entry QEMU/Firecracker
pairs in alternating order. All 70 runs passed the same idle gate. The runner
used the traced probe binary for both VMMs. After QEMU's `cont` command, it
opened and closed an empty AF_VSOCK connection before `GetGuestDetails`. The
Firecracker path received no new connection step. Both paths used the same
two-second RPC deadline and retry behavior. The control changed one QEMU
transport step; it did not replace the earlier unprimed series.

In the earlier primed control, the full 1 GiB check is not equally scheduled.
QEMU waits for background RAM loading to complete and disables postcopy
before starting the full read. Firecracker starts its full read after the
first response and faults pages during that read. Compare their first-response
times directly. Those full-check totals do not isolate VMM paging costs.

The direct-full-read control ran another 35 cold-entry pairs with the same
vsock prime. It moved QEMU's full guest read ahead of its wait for background
RAM loading. Both VMMs now started that read after the first checked response.
`full_response_seconds` starts at the local restore request and ends when the
guest has read and hashed all 1 GiB. QEMU then waited for background loading
to finish before releasing its snapshot file. `resume_total_seconds` includes
that wait and cleanup. All 70 runs passed the idle gate. The source disk,
guest, probe binary, one-vCPU setting and cold-entry rule matched the prior
primed control. This change tests the timing boundary of a guest read; it
does not qualify other agent actions.

QEMU Fast Snapshot Load has both a fault thread and a background thread that
loads the remaining RAM. Firecracker's `File` backend faults pages from its
mapping as they are used. Equal first-response latency therefore does not
establish equal resident memory after a small request. This test then scans
all 1 GiB, which hides that distinction. A density test must also measure
small requests followed by idle periods, including guest RAM, VMM memory,
snapshot page cache and backing-file lifetime.

The private QEMU reset-gate comparison used another 30 warm and 30 cold-entry
pairs in alternating order. All 120 runs passed the same idle and cache
checks. It used the normal guest and original probe binary for both VMMs,
no priming connection and the two-second RPC deadline. QEMU's full read
started before its background-load wait. The QEMU binary changed to
`4063b57d8c82d8feb13f50df084302c92b922b3fe4746ce0ec1bafb9ac660f7b`.
The source is `a7ae6d28cc50` plus the private reset-gate patch. This series
tests that experimental build; it does not replace the original results.
The records separate QMP `cont` from the first agent RPC, since both appear
inside the runner's `agent_connect` phase. CH was not rerun in this series.

The later [resume profile](RESUME-PROFILE.md) measures Firecracker's separate
resume request on the same monotonic clock. Ten unprofiled warm control pairs
retain QEMU's default file-cache policy. Five warm and five cold-entry pilot
pairs disable cache dropping on incoming QEMU's private disk files. Guest and
VMM hashes match across these controls. Two separate QEMU stage/host-strace
runs explain the change; their end-to-end times are excluded from performance
claims. The profiled interval starts before state loading and ends after
agent reconnect. No host-wide tracing setting changed. These records remain
separate from the 30-pair headline.

The private-cache repeat added 30 warm pairs and 31 attempted cold pairs.
One cold Firecracker run failed the host-idle gate. The latest headline uses
30 complete accepted pairs per condition. It excludes the accepted partner
of that one filtered run from the paired comparison. All attempts remain in
`data/resume-profile.json`; `paired_comparisons` lists the selected records.
The tested Firecracker API defaults to `cache_type=Unsafe` when omitted.
Both runners sync and seal checkpoint files, but matching guest flush
semantics needs a separate Writeback control.

The device profiles differ too. QEMU has a virtio NIC, balloon and virtio
console. The Firecracker runner creates block, vsock and entropy devices,
with no NIC or balloon. Neither workload uses network traffic. These values
compare the configured restore paths; they do not isolate an intrinsic VMM
startup cost. A follow-up needs a NIC on both backends and an explicit device
list before sizing a networked OpenShell worker.

## Earlier tests

The 512 MiB matched OCI series used 64 MiB retained workload data. It used
QEMU 11.1.3 stream migration, CH v53 `Copy` and Firecracker `File`. QEMU and
CH used virtio-fs for container storage; Firecracker used a block disk. The
first checkpoint and full local resume were measured with warm files and
full SHA-256 validation. All 90 runs passed the 70% host-idle gate.

The first-use series used 1.5 GiB VMs and 1 GiB retained data. It compared
QEMU stream, CH `Copy` and Firecracker `File`, with the same guest and
probe but different container storage paths. It ran 30 warm and 30 cold-entry
rounds per backend. The later same-disk series removed the major container
disk difference, though its vsock transports still differ.

The verified-cache series used a smaller 512 MiB VM and 64 MiB of retained
data. Its verified cache reused sealed local files. Those restore numbers
describe an already staged cache hit and cannot be compared directly with
the 1 GiB same-disk series. The Firecracker Diff series used a Full base,
a packed memory delta and a private Python userfaultfd pager. Its repeated
Diff timings do not include making the first Full base.

## Interpretation

The measured response is from a synthetic probe. It does not include
OpenShell placement, policy, credentials, network endpoint setup, traffic
admission or a completed model or tool action. The measurements do not
establish agents' tolerance for a given wake delay. They also do not measure
steady-state sandbox density or cost per active sandbox.

No arm64 KVM timing, compatible cross-node restore, host reboot, power-loss
recovery, CSI volume or production security qualification was completed.
The build of an arm64 QEMU binary is separate from booting and restoring a
guest on arm64 KVM.
