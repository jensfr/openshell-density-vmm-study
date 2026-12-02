# Results and what they establish

We ran real VMs and test applications. QEMU, Firecracker and Cloud Hypervisor
(CH) are the hypervisors, the host programs that run those VMs. The guest is
the operating system inside a VM. Our Python test runner called the Rust
kata-agent, a service inside the VM that starts and controls containers. The
test containers used OCI, the standard container image format. We did not send
an OpenShell or Agent Sandbox request or use the Kata shim, the runtime
component normally called by Kubernetes.

Update, 2 December 2026: the corrected 108-group series completed with three
runs per condition. At eight VMs, QEMU/Firecracker checkpoint medians were
26.765/36.927 seconds cold and 31.133/36.365 seconds warm. Cgroup totals after
access were within 33–76 MiB after correcting the Firecracker disk-path
fixture. These measurements use a shared template and do not establish
independent-agent capacity. The [full table and raw plot data](MEMORY-DENSITY-DATA.md)
include ranges and resource counters.

## How to read the tests

The latest [retained-RAM experiment](OFFSET-RAM.md) avoids the full RAM-file
copy. Six fresh pairs measured second-save medians of 5.763/6.366 seconds
warm/cold-entry, versus 7.263/8.157 with copying. A third cold-entry save
took 8.053 seconds. All twelve corrected runs passed their three-generation
data checks. The new [Firecracker third-save control](THIRD-CHECKPOINT.md)
passed six lifecycles: third complete saves were 5.491/7.997 seconds
warm/cold-entry, compared with QEMU's earlier 5.644/8.053 seconds. The guest,
device and cache sequences match; these are separate series, not fresh
interleaved pairs. Both Full-snapshot paths have a larger third cold-save cost.

The earlier [six-pair second-save comparison](SPLIT-FIRECRACKER.md) uses
the RHEL scratch QEMU and the host file converter. Warm median first
replies remain close: 0.627 seconds for QEMU and 0.596 for Firecracker.
Complete second saves take 7.630 and 5.617 seconds. This is a different
measurement from the historical first-response p95 table below. QEMU's
source process exits earlier, but more checkpoint work remains afterward.

A checkpoint or snapshot saves VM memory, virtual-device state and the disk
files needed to continue an application. Each tested sequence pauses the
application containers, called freezing, then saves state and ends the
original VM process. A new hypervisor process loads that state. The runner
reconnects to kata-agent, corrects the guest clock and random-number state,
then lets the application continue, called thawing, and checks its data.

A second checkpoint means saving and restoring again after the application
changes data. Independent clones are two VMs started from one saved state,
each with private writable memory and disks. A change in one must not change
the other. These checks test repeated use and separate writes, not production
security or fresh identities for every copied credential.

Warm means snapshot files were already in the host's RAM cache. Cold entry
means we removed those files from that cache and checked this before restore.
It does not mean the whole server was newly booted or all files were cold. A
median, also called p50, is the middle time. p95 is a time by which at least
95% of the selected measured runs finished. The host-load rule excludes timing
runs when the host CPU was less than 70% idle; those runs stay in the records.

The later first response checks only 64 KiB of application data. A separate
check reads all 1 GiB. Neither is a completed model or tool request. A durable
checkpoint includes disk copies, file writes, integrity checks and publication
of the completed file list, called a manifest. Power-loss recovery is
untested. [Method](METHOD.md) gives the exact timers and comparison limits.

## How QEMU closed the first-response gap

[The graph](PROGRESS.md) puts the early baseline and the later three-stage
comparison on one page. It explains why we keep the different setups separate.

### Start with a working lifecycle

The first prototype used QEMU 11.1.3, a 512 MiB guest and virtiofsd, a
host-side server that exposes directories to the guest. Restore was eager:
QEMU loaded all saved RAM before the application continued. Three early warm
restores took 0.989 to 0.994 s through the first workload sample. First
checkpoint took 1.469 to 1.484 s. A later 20-run baseline measured 1.001 s
median resume and 1.433 s median first checkpoint. The probe, the test
application that creates and checks data, was small; these numbers are not
comparable with the later 1 GiB workload.

The application survived replacement of its VM process. It could also change
data, be saved and restored again, and run as two copies with separate writes.
But the first vsock setup could reach a test listener on the host, so it
failed isolation. Linux's local vsock mode later passed the first host's
isolation checks. The patched executable needs those checks repeated.

### Separate setup costs from the larger RAM problem

We tried a compact sequential save file (stream), a file that places RAM at
known locations (mapped RAM), and several parallel data-transfer threads
(multifd). We also changed QEMU's save-rate limit and tested QEMU's Q35
machine with PMEM (persistent memory) and DAX (direct access). This exposes a
system image through memory mapping and avoids extra file-data copies. It does
not make application RAM persistent. It maps a read-only system disk into
guest memory to avoid file-data copies. Raising the migration rate reduced
checkpoint time in the screening runs. PMEM gave a small improvement in a
five-run small-guest screen. These tests did not establish a solution for a
large cold restore. Reading every byte to compute a SHA-256 content hash also
put snapshot pages into the host's RAM cache. That hid some benefit of loading
pages only when needed, called demand paging. Later tests used Linux fs-verity
file integrity checks and measured how much of each saved file was already
cached.

With 1 GiB of retained OCI workload RAM in a 1.5 GiB VM, the earlier eager
QEMU path took 1.865 s warm and 3.535 s cold to its first response at p95.
Firecracker File took 0.266 s and 0.778 s. Firecracker could answer after
loading only some requested RAM pages; QEMU loaded RAM first. These profiles
used different container storage paths. They exposed the problem but are not a
before/after measurement of one optimization. See [first
use](#first-use-with-1-gib-retained-data).

### Add QEMU Fast Snapshot Load and use the same OCI disk

We built QEMU master with Fast Snapshot Load and put the container image's
files, its root filesystem, on a virtual block disk. The guest could read that
disk directly, without the external virtiofsd server. QEMU could then answer
while a fault handler and background loader fetched RAM from the snapshot. A
matched test used the same guest and 512 MiB OCI disk for QEMU and
Firecracker. QEMU's warm first-response p95 reached 0.830 s versus 0.473 s for
Firecracker. Its cold p95 remained 3.563 s versus 1.586 s.

The cold delay was not all RAM loading. In 22 of 35 QEMU restores, the first
management request to kata-agent waited for its two-second deadline. Such a
request is called a remote procedure call, or RPC. A retry succeeded.

### Trace and repair the reset order

The host and guest communicate through vsock, a channel that does not need an
IP network card. Opening and closing an empty connection before the first RPC
removed the long timeout in a 35-pair cold control. Three RPCs still failed
quickly and retried. This was a diagnostic workaround. Guest-kernel traces
then showed that a restore-time vsock reset could destroy the newly opened
connection before the agent handled the request.

An experimental QEMU patch held new data until the tested Linux guest returned
the memory buffer used for the reset notification. In that driver, the return
followed reset handling. Thirty warm and thirty cold QEMU restores answered
the first RPC without retry or the empty-connection workaround, called
priming. Cold first-response p95 fell to 1.574 s, versus Firecracker's 1.594 s
in that series. The patch depends on the tested Linux event-buffer ordering
and still needs isolation and failure qualification.

### Profile the remaining warm delay

QEMU still took about 180 ms median inside its resume command, `cont`. That
command uses QMP, QEMU's host-side management protocol. QEMU's event logs and
host `strace`, a tool that records kernel calls and their durations, placed
about 191 ms in two disk-cache discard calls in one diagnostic run.
Firecracker's inspected traces had no such call. The existing QEMU file option
`drop-cache=false` removed that work. It is valid here because the base stays
unchanged and each restored VM gets a private writable disk with no external
writer.

The unprofiled repeat reduced QEMU `cont` to 20 ms median. Warm first-response
median reached 0.585 s versus Firecracker's 0.455 s. Cold medians were 1.382 s
and 1.452 s. The latest validation used 30 complete accepted pairs per cache
condition. All 122 save/restore tests passed; one cold Firecracker run failed
the host-load rule, so an extra pair was run.

The same-disk milestones below show first-response p95 in seconds. Warm means
snapshot files in the host cache; cold entry means those files were evicted
and the absence of cached pages checked before restore.

| QEMU configuration | QEMU warm | Firecracker warm | QEMU cold | Firecracker cold |
|---|---:|---:|---:|---:|
| Fast Snapshot Load, before reset repair | 0.830 | 0.473 | 3.563 | 1.586 |
| Experimental reset gate | 0.788 | 0.481 | 1.574 | 1.594 |
| Reset gate plus private disk cache | 0.614 | 0.498 | 1.577 | 1.616 |

These are separate series. The first warm row uses 35 accepted QEMU and 34
Firecracker runs; its cold row uses 35 each. The later rows use 30 complete
accepted pairs per condition. Do not add their differences into a claimed
speedup. The reset change addressed the cold timeout; the cache change reduced
the warm delay. Cold p95 did not improve further in the last row.

Moving the full 1 GiB check ahead of QEMU's background-load wait also removed
an artificial delay in the runner. That changed the full-check boundary, not
first-response latency. QEMU still has more devices than Firecracker, and
guest flush policies differ. The first response checks 64 KiB of synthetic
workload state; memory density and a real OpenShell agent action remain
unmeasured. Full durable checkpoints still take about five seconds.

Evidence: [same-disk comparison](#same-disk-1-gib-retained-data), [reset-gate
repeat](#private-reset-gate-matched-warm-and-cold), [resume
profile](RESUME-PROFILE.md) and [data catalogue](data/README.md).

## Test sequence

A bare-guest test runs inside a VM without Kata or container storage.
virtio-fs is the guest's shared-directory device, served by the host virtiofsd
process. A block disk instead presents a whole virtual disk to the guest. Some
older tests use a custom memory loader with Linux userfaultfd, labelled Uffd.
A pager is that loader; a page fault asks it for RAM not loaded yet. Postcopy
means the guest can continue before all RAM has arrived. Firecracker Diff
stores changed memory pages after a full snapshot, so both the base and later
files are needed.

| Step | Why we ran it | Result | Limit |
|---|---|---|---|
| QEMU save/restore proof | Check that an OCI container survives ending the original VM process, restore in a new VM process, another checkpoint and clones | Passed on amd64 KVM. Native amd64 and arm64 QEMU binaries built. | arm64 KVM was not tested. The first vsock setup reached a host test listener. |
| QEMU transport and storage checks | Check isolation and filesystem state | Linux local-mode vsock passed 21 isolation checks on the first host. Open-file rename passed for QEMU and CH. | A second host lacked the required vsock namespace API. A file that was open but deleted from its directory could no longer be used through virtiofsd after restore. |
| QEMU format and rate checks | Find the cost of saving RAM and validating files | Raising the migration limit removed much of the early large-guest save delay. Stream was the best measured QEMU format for the small OCI workload. | The first stream checkpoint remained above one second at p95. |
| Matched bare guest | Test VM state without Kata or container storage | All 105 save/restore tests passed. Firecracker had the shortest full local restore p95, 1.057 s. | No Kata, container freezer or OpenShell. |
| Q35 PMEM/DAX screening | Test a read-only Kata system image mapped into the guest | QEMU Q35 block and PMEM both passed save/restore and separate-copy checks. PMEM reduced small-case median restore from 1.365 to 1.298 s. | Five restores per configuration; no density or large-image result. |
| Matched small OCI run | Compare complete local paths across three hypervisors | All 90 direct-agent save/restore tests passed. Resume p95 values differed by 9 ms. | 512 MiB guest, 64 MiB data, warm cache, different storage devices. |
| Firecracker File versus Uffd | Check whether a userspace pager speeds a local restore | Both preserved the bare-guest state. `File` was faster than the prototype single-page Python Uffd pager. | Later Full save after Uffd faulted all 512 MiB; no Kata or agent workload. |
| First-use 1 GiB run | Check a larger retained working set and cold snapshot files | All 180 runs passed. Firecracker answered the 64 KiB probe first; every full checkpoint exceeded three seconds at p95. | Different container storage paths; no OpenShell or real agent action. |
| Verified local cache | Measure reuse of sealed, already staged files | All 480 restores passed functionally; 449 passed the host-load rule. Warm verified-cache p95 was below one second for all three hypervisors. | 512 MiB guest and 64 MiB data; cache misses and restart recovery are separate. |
| QEMU Fast Snapshot Load | Test QEMU demand paging without virtiofsd | OCI block-disk save/restore sequence, second checkpoint and clones passed. QEMU was still loading RAM when warm first responses arrived. | Cold first agent RPC stalled in 22 of 35 same-disk runs. |
| Same-disk three-hypervisor run | Compare 1 GiB OCI workload with one disk image | 34 accepted warm QEMU/Firecracker pairs, 35 cold pairs, and 35 CH runs per cache condition passed. See the table below. | CH ran in a later series, and transport paths differ. |
| QEMU vsock-prime cold control | Test whether an empty connection changes the slow first management requests | All 35 QEMU/Firecracker pairs passed. QEMU had no two-second RPC timeout and reached the first checked response in 1.576 s p95. | Three first calls failed quickly and retried. Priming does not prove reset completion. |
| QEMU guest-agent trace | Check whether trace-level Kata logs show the first request | Nine traced QEMU save/restore tests passed; three first RPCs timed out and retried. | Agent logs show request handling, not when the kernel receives bytes. A later tracefs run failed with the host filesystem full. |
| QEMU guest-kernel trace | Locate the first-RPC failure | Ten save/restore tests passed after retries. Six timeouts and one quick failure followed a reset after the new connection; three first calls succeeded with reset first. One trace identifies the same socket at creation and reset. | Debug kernel, diagnostic sample. No transport repair or production failure-rate claim. |
| Private QEMU reset gate | Test whether ordering reset before data removes the race | Eleven debug restores answered the first RPC without a retry. The held old socket was reset. A second save/restore and two separate VM copies with the normal guest kernel passed. | The gate relies on Linux returning an event buffer after reset. It is not a general virtio acknowledgment contract. |
| Direct 1 GiB read during QEMU postcopy | Remove the runner's wait before the full read | All 35 cold QEMU/Firecracker pairs passed. Full-response p95 was 4.094 s for QEMU and 4.710 s for Firecracker. | One synthetic OCI workload; QEMU's snapshot file remained needed until background loading finished. |
| Firecracker Diff | Check repeated small-change checkpoints | Packed Diff publication was below one second at p95. Loading from a base plus changed-page files passed data and separate-copy checks. | The first full base snapshot was slow; the private Python pager made a full 1 GiB read very slow. Diff is developer preview. |

## Matched small OCI workload

One vCPU, 512 MiB VM RAM, 64 MiB retained data, warm snapshot files. Seconds,
p50 / p95 across 30 accepted runs per backend. Checkpoint includes ending the
original VM process and publication. Resume includes full SHA-256 validation
and a verified response.

| Backend | First checkpoint | Local resume | Second checkpoint |
|---|---:|---:|---:|
| QEMU 11.1.3 stream | 1.011 / 1.078 | 1.279 / 1.334 | 0.751 / 0.804 |
| CH v53 Copy | 1.094 / 1.158 | 1.256 / 1.328 | 1.118 / 1.145 |
| Firecracker v1.18 File | 1.398 / 1.437 | 1.311 / 1.337 | 1.433 / 1.494 |

QEMU's compact stream reduced full-file hashing. Its second checkpoint met the
sub-second target; its first did not. The second QMP save took less time
despite moving about the same number of bytes. The cause has not been traced.
Firecracker's memory file was demand-paged, but full hash validation read it
before restore, removing much of that advantage in this configuration.

In the earlier QEMU rate screen, raising QMP's limit from 128 MiB/s to 2 GiB/s
cut the median first checkpoint from 2.272 to 1.345 s with a 512 MiB guest,
and from 11.202 to 4.747 s with a 2 GiB guest. Those are five-run screening
medians with eager restore and full-file hashes. They do not replace the later
p95 comparisons.

## First use with 1 GiB retained data

One vCPU, 1.5 GiB VM RAM, 1 GiB retained data, 30 accepted runs per backend
and cache condition. The first response checked 64 KiB; the later full check
read and hashed 1 GiB. Seconds, p95:

| Cache | Backend | First full checkpoint | First response | Resume through full check |
|---|---|---:|---:|---:|
| Warm | QEMU stream | 3.907 | 1.865 | 3.948 |
| Warm | CH Copy | 4.194 | 1.116 | 3.180 |
| Warm | Firecracker File | 4.407 | 0.266 | 2.246 |
| Cold entry | QEMU stream | 3.914 | 3.535 | 5.531 |
| Cold entry | CH Copy | 4.316 | 3.098 | 5.106 |
| Cold entry | Firecracker File | 4.333 | 0.778 | 3.765 |

Firecracker read part of the memory file before its first response and more
during the full check. This showed why the first response can be fast. It did
not prove that a real agent action finishes quickly. QEMU and CH loaded RAM
before answering in these profiles. Their container storage devices differed
from Firecracker's, so the later same-disk test is the stronger comparison for
the proposed block-disk density path.

## Same disk, 1 GiB retained data

One 512 MiB OCI disk and the same guest and Kata agent on all three
hypervisors. QEMU used Fast Snapshot Load. See [the headline
table](README.md#headline-result) for p95 and `data/matched-fast-*.json` for
p50, p95, exclusions, sizes and phase statistics. Warm QEMU first-response p95
was 0.830 s versus 0.473 s for Firecracker. Cold-entry p95 was 3.563 s versus
1.586 s. CH Copy reached 1.712 s warm and 4.177 s cold. Full checkpoints
across the three hypervisors were about 5.4 to 5.6 seconds at p95. Every later
full 1 GiB check passed.

QEMU reported `postcopy-active`, meaning RAM was still loading, at every warm
first response and 32 of 35 cold first responses. In 22 cold runs its first
agent RPC hit a two-second timeout, then a retry worked. The guest logged one
`GetGuestDetails` call per run, which places the failure before the agent
handling the request. The later guest trace below identifies a reset-order
race. The cold result is a repeatable tail in this configuration.

The 22 timeout runs reached the first response in 3.468 s at median; the other
13 took 1.474 s. Against the Firecracker run in the same round, the median
QEMU delay was 2.033 s in the timeout group and 0.075 s in the other group.
These are subsets of the same 35-run test, not new backend profiles.

## QEMU first-RPC diagnosis

A traced probe opened a new AF_VSOCK connection in 1 to 25 ms and wrote the 51
to 52 byte ttrpc request immediately. Its read then waited until the
two-second deadline in two diagnostic runs. Raising the deadline to five
seconds left the first request unanswered in all five runs. A fresh connection
returned the same RPC in 4 to 9 ms. Each guest console recorded one
`get_guest_details` call, consistent with only the retry reaching the Kata-the
agent handling the requester.

With a 200-ms first-attempt deadline, three of five runs retried and all five
reached the first response in 1.515 to 1.822 s. Opening and closing an empty
vsock connection before the RPC gave five first-attempt successes and 1.445 to
1.555 s first responses. Waiting 20 ms without that connection gave four
successes and one timeout in five runs. These short, sequential arms locate
the delay after the host writes the first request. They do not separate lost
guest reception from delayed guest processing. In a separate three-run trace,
QEMU notified its post-load vsock transport-reset event 1.8 to 2.0 ms before
the first RPC began. Two first calls still timed out. That trace did not
establish guest processing order. The individual diagnostic timings are in
`data/qemu-rpc-diagnosis.json` and `data/qemu-reset-order.json`. A short retry
or connection prime is a workaround candidate, not a qualified fix.

Ten later save/restore tests used the bundled debug guest kernel. In six cases
the guest received the RPC bytes, then reset the connection; the host waited
for its two-second deadline and the agent logged `ENOTCONN`. One first call
failed quickly when its bytes arrived just after reset. Three first calls
succeeded when the guest processed reset before the connection request. One
trace records the same socket address at connection insertion and reset. All
full save/restore checks passed after retries. These are diagnostic runs,
excluded from the performance comparison. See [RPC
trace](RPC-TRACE.md#guest-reset-ordering) and
`data/qemu-guest-vsock-trace.json`. These traces led to the experimental QEMU
repair described below.

## QEMU vsock-prime cold control

The runner opened and closed an empty AF_VSOCK connection after QEMU resumed
and before its first `GetGuestDetails` RPC. It used the same 1 GiB OCI
workload, disk and cold-entry cache rule as the earlier same-disk run. QEMU
and Firecracker alternated order. All 70 save/restore tests passed the 70%
host-load rule. Seconds, p95 across 35 accepted runs per backend:

| Backend | Durable checkpoint | First checked response | Resume through full 1 GiB check |
|---|---:|---:|---:|
| QEMU with vsock prime | 5.311 | 1.576 | 6.033 |
| Firecracker | 5.482 | 1.526 | 4.559 |

All 35 prime connections succeeded. They took 15 ms at median and 36 ms at
p95. QEMU had no two-second first-RPC timeout, compared with 22 of 35 in the
earlier unprimed cold series. Three first RPCs failed in 19 to 28 ms and
worked on retry. The median paired QEMU minus Firecracker first-response time
was 92 ms. This result supports a narrow claim: the measured QEMU first
response is close to Firecracker when the connection is primed. It does not
explain the three failures or qualify a production tail.

The full-check totals have different sequencing. QEMU waited for its
background RAM load to finish before hashing 1 GiB; Firecracker faulted RAM
while hashing. The next experiment below starts QEMU's full read without that
wait. The aggregate is in `data/qemu-prime-cold.json`, and the 70 individual
records are the `prm35b` rows in `data/runs.jsonl`.

## Direct 1 GiB read during QEMU postcopy

The next 35-pair cold-entry run kept the vsock prime and the same guest, 1 GiB
OCI workload and 512 MiB disk. QEMU started the full guest read after the
first response, while its background RAM load continued. Firecracker already
read at that point. All 70 save/restore tests passed the host-load rule.
Seconds, p95:

| Backend | Durable checkpoint | First checked response | Full checked response |
|---|---:|---:|---:|
| QEMU | 5.270 | 1.587 | 4.094 |
| Firecracker | 5.467 | 1.608 | 4.710 |

The median paired first-response difference was 1 ms. QEMU's full response was
612 ms earlier at median across the paired rounds. All 35 QEMU first responses
occurred while postcopy was active. One first RPC failed quickly and worked on
retry; none waited two seconds. At the end of the full read, QEMU reported RAM
loading complete in 33 runs and still active in two. The runner kept the
snapshot file until background loading completed in all runs.

The prior 6.033 s QEMU p95 was a total from a runner that waited for
background loading before starting the full read. It should not be used as a
guest full-response comparison with Firecracker. The direct-read aggregate is
`data/qemu-early-full-cold.json`; the `efr35` rows in `data/runs.jsonl`
contain each attempt. This measures a synthetic full-memory hash, not a
finished model or tool action.

## Private reset gate, matched warm and cold

The experimental QEMU binary then ran 30 warm and 30 cold-entry pairs with
Firecracker. All 120 runs passed, with no exclusions. The normal guest,
kernel, OCI disk and probe hashes match across both backends and cache arms.
The runner used no priming connection, no fixed delay and the same two-second
RPC deadline. Both hypervisors started the full 1 GiB read after the first response.

Seconds, p50 / p95:

| Snapshot files | Backend | Durable checkpoint | First checked response | Full 1 GiB checked response |
|---|---|---:|---:|---:|
| Warm | QEMU with gate | 5.246 / 5.387 | 0.762 / 0.788 | 3.021 / 3.154 |
| Warm | Firecracker File | 5.315 / 5.400 | 0.454 / 0.481 | 2.421 / 2.476 |
| Cold entry | QEMU with gate | 5.043 / 5.197 | 1.489 / 1.574 | 3.900 / 4.108 |
| Cold entry | Firecracker File | 5.246 / 5.442 | 1.423 / 1.594 | 4.407 / 4.519 |

All 60 QEMU restores answered the first agent RPC on the first attempt. All 60
first checked responses arrived during `postcopy-active`. The guest checked 1
GiB after that response; The runner kept QEMU's saved RAM file available until
background loading completed. Every final resource record shows no hypervisor process
left after cleanup.

Within each pair, we subtracted Firecracker's first-response time from QEMU's.
The median of those cold differences was 53 ms, with QEMU slower. Their p95
values are close; they do not establish a winner for that boundary. QEMU
completed the full cold read sooner in this series, while Firecracker was
faster in the warm series. Neither achieved the sub-second full-checkpoint or
cold-response target.

The warm QEMU `agent_connect` phase includes QMP `cont`. That call took 197 ms
at p50 and 245 ms at p95; the first agent RPC took 24 ms and 29 ms. The later
resume-command investigation below identifies requests to discard cached disk
pages in that call. Removing the reset race alone leaves a warm latency
difference.

Aggregates: [warm](data/qemu-reset-gate-warm.json) and
[cold](data/qemu-reset-gate-cold.json). Individual records are `gtw30` and
`gtc30` in `data/runs.jsonl`. [The patch
report](RPC-TRACE.md#private-qemu-gate-experiment) records the Linux-specific
assumption and remaining correctness checks. CH was not rerun here; its
earlier Copy series remains a separate control.

## Resume API profile and private disk cache

A ten-pair warm control measured QEMU `cont` at 180 ms median, versus 1 ms for
Firecracker's resume request. QEMU traces and host strace placed 190.672 ms in
two `POSIX_FADV_DONTNEED` calls during block activation. With
`drop-cache=false`, both calls disappeared. This existing file option requires
an unchanged base and private writable disks with no external writer.

The 30-pair warm repeat accepted all 60 runs. The cold repeat needed one extra
pair because one Firecracker run failed the host-load rule. All 122
save/restore tests passed; 121 met the performance filter. The table uses the
120 runs in complete accepted pairs and keeps the unpaired QEMU result
separate. No QEMU first agent RPC retried. Seconds, median / p95:

| Cache | Backend | Durable checkpoint | First checked response | Full 1 GiB response |
|---|---|---:|---:|---:|
| Warm | QEMU, private disk cache | 5.213 / 5.370 | 0.585 / 0.614 | 2.814 / 2.925 |
| Warm | Firecracker File | 5.200 / 5.296 | 0.455 / 0.498 | 2.391 / 2.468 |
| Cold entry | QEMU, private disk cache | 5.074 / 5.333 | 1.382 / 1.577 | 3.809 / 4.007 |
| Cold entry | Firecracker File | 5.220 / 5.384 | 1.452 / 1.616 | 4.505 / 4.696 |

QEMU's median resume API was 20 ms warm and 22 ms cold. Firecracker's was
about 1 ms in both. QEMU still has a warm gap. Cold p95 values are close; this
does not settle device cost, guest flush semantics or memory density. QEMU has
more configured devices. A separate API check confirmed Firecracker's default
`cache_type=Unsafe`. The later [matched-device control](MATCHED-DEVICES.md)
completed the NIC, no-balloon and Writeback comparison with new snapshots. Checkpoint
files are explicitly synced and sealed in both existing paths. CH was not
rerun.

Another checkpoint after changing 64 MiB and two independent clones passed
full-state and private-disk checks. The [profile report](RESUME-PROFILE.md)
records attribution, cache conditions, exclusions and reproduction. The
[separate dataset](data/resume-profile.json) contains all 162 unprofiled
control/pilot/validation runs, including the one excluded run, plus two
diagnostic profiles and the configuration check. The main 1,553-record
`runs.jsonl` dataset remains unchanged.

## Verified cache and repeated Diff

A verified local cache reused already checked snapshot files instead of
reading every byte for another SHA-256 content hash at each restore. With 512
MiB VM RAM and 64 MiB data, warm cache-hit p95 was 0.590 s for QEMU, 0.830 s
for CH and 0.401 s for Firecracker. With cold snapshot file pages, the values
were 0.934, 1.671 and 1.026 s. These times start after staging. The cache's
first cold-source miss through response was about three seconds in one
measurement per hypervisor. The cache did not make checkpoint publication or transfer
free.

Firecracker's packed Diff used an existing sealed full base snapshot and
captured 64 MiB of changed memory. Its 30-run warm p95 was 0.775 s to publish
the Diff and 0.559 s to restore with a layered userfaultfd pager. Cold-entry
p95 was 0.826 s and 1.166 s. A later cold series with faster polling and
parallel startup reached 0.843 s checkpoint and 1.095 s restore p95 across 32
accepted runs. The first Full checkpoint before a base existed was 4.573 s
p95. The Python pager took about 20 seconds for the later full 1 GiB check;
that is prototype overhead, not a usable product path. The base and delta must
both remain available, and Firecracker marks Diff as developer preview.

The File/Uffd check without Kata or containers restored the same 512 MiB
snapshot 35 times per cache arm. Warm full local restore p95 was 1.014 s for
`File` and 1.228 s for `Uffd`; both included complete hash validation. After
staging, their p50 values were 0.067 and 0.232 s. The private Uffd pager
copied about 7 MiB by the hot response. A later Full checkpoint faulted in the
remaining RAM and took 6.104 s in one run. This shows that userfaultfd is a
mechanism, not an automatic speed gain.

The Q35 PMEM/DAX check used a read-only Kata system image. Its small screening
result saved about 67 ms relative to Q35 block, with about 15 MiB less process memory after the response. That measurement uses
PSS, proportional set size, which divides shared memory among its users. The Q35 test executable was about 312 KiB larger
than the reduced `microvm` build and enabled more device configuration
symbols. The result does not justify changing the proposed QEMU `microvm`
machine. PMEM/DAX reduces copies of the system image; it does not make
workload RAM lazy on restore.

## Correctness and missing evidence

The tests checked that an application could survive ending and replacing
its VM process, save again after changing data, and run as two copies with
separate writes. They also checked guest clock repair and agent reconnection.

One earlier two-copy test repeated random output after a simple write of
random data into the guest. Explicitly refreshing the kernel random-number
generator, called CRNG reseeding, fixed that test without Kata. The final
QEMU probe passed one full two-copy sequence. That is a correctness check,
not a new p95 timing series or proof that all copied identities are renewed.

Ending processes at selected failure points kept partial checkpoints from
being published as complete. It did not test power loss or recovery of
worker state after restart.

QEMU local-mode kernel-vsock passed on `virtlab2400`; a global-mode control
reached a host listener. `virtlab725` lacked the namespace API, and its CPU
and kernel did not match the source snapshot. No cross-node VM restore ran.
With the virtiofsd shared-directory path, a guest could no longer use a file
that it had opened and then deleted from its directory, even though saving
reported success. A product must reject that operation or clearly state
the limitation. The later block-disk tests use a different storage path.

The remaining product tests are: OpenShell request to first completed agent
action, cold and concurrent restores, same-CPU cross-node restore, host
restart, storage consistency, per-sandbox network policy, credentials, preventing old VM copies from serving requests, damaged
snapshot handling and resource limits under load.


Update, 2 December 2026: the corrected 108-group memory-density comparison
completed. The node is Ready, all cluster operators are Available, and no
benchmark VMs remain. See [MEMORY-DENSITY-DATA.md](MEMORY-DENSITY-DATA.md)
for the current result and data files.
