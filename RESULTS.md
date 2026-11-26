# Results and what they establish

All results below came from private local experiments. The VMMs and guests
ran. The harness called the Rust kata-agent directly. No result in this
report measures an OpenShell or Agent Sandbox request.

## How QEMU closed the first-response gap

### Start with a working lifecycle

The first prototype used QEMU 11.1.3, a 512 MiB guest, virtiofsd and eager
restore: QEMU loaded RAM before the workload resumed. Three early warm
restores took 0.989 to 0.994 s through the first workload sample. First
checkpoint took 1.469 to 1.484 s. A later 20-run baseline measured 1.001 s
median resume and 1.433 s median first checkpoint. The probe was small;
these numbers are not comparable with the later 1 GiB workload.

This established that freeze, source destruction, fresh-process restore,
another checkpoint and independent clones worked. It also found a host-vsock
isolation failure. The later local-mode transport passed its first-host
isolation matrix; the latest patched binary still needs that matrix repeated.

### Separate setup costs from the larger RAM problem

We tried stream and mapped-RAM formats, multifd, migration-rate settings,
and Q35 PMEM/DAX. Raising the migration rate reduced checkpoint time in the
screening runs. PMEM gave a small improvement in a five-run small-guest
screen. These tests did not establish a solution for a large cold restore.
Full-file integrity hashing also read snapshot pages before restore, which
hid the benefit of demand paging. Later runs used sealed-file verification
and measured snapshot residency before restore.

With 1 GiB of retained OCI workload RAM in a 1.5 GiB VM, the earlier eager
QEMU path took 1.865 s warm and 3.535 s cold to its first response at p95.
Firecracker File took 0.266 s and 0.778 s. Firecracker could answer after
faulting in part of RAM; QEMU loaded RAM first. These profiles used different
container storage paths. They exposed the problem but are not a before/after
measurement of one optimization. See [first use](#first-use-with-1-gib-retained-data).

### Add QEMU Fast Snapshot Load and use the same OCI disk

We built QEMU master with Fast Snapshot Load and put the OCI rootfs on a block
disk, removing virtiofsd from this path. QEMU could then answer while a fault
handler and background loader fetched RAM from the snapshot. A matched test
used the same guest and 512 MiB OCI disk for QEMU and Firecracker. QEMU's
warm first-response p95 reached 0.830 s versus 0.473 s for Firecracker. Its
cold p95 remained 3.563 s versus 1.586 s.

The cold delay was not all RAM loading. In 22 of 35 QEMU restores, the first
agent RPC waited for its two-second deadline and the retry succeeded.

### Trace and repair the reset order

An empty connection before the first RPC removed the long timeout in a
35-pair cold control. Three RPCs still failed quickly and retried. This was
a diagnostic workaround. Guest-kernel traces then showed that a restore-time
vsock reset could destroy the newly opened connection before the agent
handled the request.

An experimental QEMU patch held new data until Linux returned the reset-event
buffer. Thirty warm and thirty cold QEMU restores answered the first RPC
without retry or priming. Cold first-response p95 fell to 1.574 s, versus
Firecracker's 1.594 s in that series. The patch depends on the tested Linux
event-buffer ordering and still needs isolation and failure qualification.

### Profile the remaining warm delay

QEMU still took about 180 ms median inside its resume request, `cont`.
QEMU trace points and host `strace` placed about 191 ms in two disk-cache
discard calls in one diagnostic run. Firecracker's inspected traces had no
such call. The existing QEMU file option `drop-cache=false` removed that
work. It is valid here because the base stays unchanged and each restored
VM gets a private writable disk with no external writer.

The unprofiled repeat reduced QEMU `cont` to 20 ms median. Warm first-response
median reached 0.585 s versus Firecracker's 0.455 s. Cold medians were
1.382 s and 1.452 s. The latest validation used 30 complete accepted pairs
per cache condition. All 122 lifecycles passed; one cold Firecracker run
failed the host-idle filter, so an extra pair was run.

The same-disk milestones below show first-response p95 in seconds. Warm
means snapshot files in the host cache; cold entry means those files were
evicted and their residency checked before restore.

| QEMU configuration | QEMU warm | Firecracker warm | QEMU cold | Firecracker cold |
|---|---:|---:|---:|---:|
| Fast Snapshot Load, before reset repair | 0.830 | 0.473 | 3.563 | 1.586 |
| Experimental reset gate | 0.788 | 0.481 | 1.574 | 1.594 |
| Reset gate plus private disk cache | 0.614 | 0.498 | 1.577 | 1.616 |

These are separate series. The first warm row uses 35 accepted QEMU and
34 Firecracker runs; its cold row uses 35 each. The later rows use 30 complete
accepted pairs per condition. Do not add their differences into a claimed
speedup. The reset change addressed the cold timeout; the cache change
reduced the warm delay. Cold p95 did not improve further in the last row.

Moving the full 1 GiB check ahead of QEMU's background-load wait also removed
an artificial delay in the runner. That changed the full-check boundary,
not first-response latency. QEMU still has more devices than Firecracker,
and guest flush policies differ. The first response checks 64 KiB of synthetic
workload state; memory density and a real OpenShell agent action remain
unmeasured. Full durable checkpoints still take about five seconds.

Evidence: [same-disk comparison](#same-disk-1-gib-retained-data),
[reset-gate repeat](#private-reset-gate-matched-warm-and-cold),
[resume profile](RESUME-PROFILE.md) and [data catalogue](data/README.md).

## Test sequence

| Step | Why we ran it | Result | Limit |
|---|---|---|---|
| QEMU lifecycle proof | Check that an OCI container survives source destruction, fresh-process restore, another checkpoint and clones | Passed on amd64 KVM. Native amd64 and arm64 QEMU binaries built. | arm64 KVM was not tested. The first kernel-vsock profile reached a host canary. |
| QEMU transport and storage checks | Check isolation and filesystem state | Local-mode vsock passed 21 checks on the first host. Open-file rename passed for QEMU and CH. | A second host lacked the required vsock namespace API. Open-unlinked files lost their virtiofsd handle after restore. |
| QEMU format and rate checks | Find the cost of saving RAM and validating files | Raising the migration limit removed much of the early large-guest save delay. Stream was the best measured QEMU format for the small OCI workload. | The first stream checkpoint remained above one second at p95. |
| Matched bare guest | Separate VMM behavior from Kata and container storage | All 105 lifecycles passed. Firecracker had the shortest full local restore p95, 1.057 s. | No Kata, container freezer or OpenShell. |
| Q35 PMEM/DAX screening | Test a read-only Kata system image mapped into the guest | QEMU Q35 block and PMEM both passed lifecycle and clone checks. PMEM reduced small-case median restore from 1.365 to 1.298 s. | Five restores per configuration; no density or large-image result. |
| Matched small OCI run | Compare complete local paths across three VMMs | All 90 direct-agent lifecycles passed. Resume p95 values differed by 9 ms. | 512 MiB guest, 64 MiB data, warm cache, different storage devices. |
| Firecracker File versus Uffd | Check whether a userspace pager speeds a local restore | Both preserved the bare-guest state. `File` was faster than the prototype single-page Python Uffd pager. | Later Full save after Uffd faulted all 512 MiB; no Kata or agent workload. |
| First-use 1 GiB run | Check a larger retained working set and cold snapshot files | All 180 runs passed. Firecracker answered the 64 KiB probe first; every full checkpoint exceeded three seconds at p95. | Different container storage paths; no OpenShell or real agent action. |
| Verified local cache | Measure reuse of sealed, already staged files | All 480 restores passed functionally; 449 met the idle gate. Warm verified-cache p95 was below one second for all three VMMs. | 512 MiB guest and 64 MiB data; cache misses and restart recovery are separate. |
| QEMU Fast Snapshot Load | Test QEMU demand paging without virtiofsd | OCI block-disk lifecycle, second checkpoint and clones passed. QEMU was still loading RAM when warm first responses arrived. | Cold first agent RPC stalled in 22 of 35 same-disk runs. |
| Same-disk three-VMM run | Compare 1 GiB OCI workload with one disk image | 34 accepted warm QEMU/Firecracker pairs, 35 cold pairs, and 35 CH runs per arm passed. See the table below. | CH ran in a later series, and transport paths differ. |
| QEMU vsock-prime cold control | Test whether an empty connection changes the first-RPC tail | All 35 QEMU/Firecracker pairs passed. QEMU had no two-second RPC timeout and reached the first checked response in 1.576 s p95. | Three first calls failed quickly and retried. Priming does not prove reset completion. |
| QEMU guest-agent trace | Check whether trace-level Kata logs show the first request | Nine traced QEMU lifecycles passed; three first RPCs timed out and retried. | The agent logs dispatch, not socket receive. A later tracefs run failed with the host filesystem full. |
| QEMU guest-kernel trace | Locate the first-RPC failure | Ten lifecycles passed after retries. Six timeouts and one quick failure followed a reset after the new connection; three first calls succeeded with reset first. One trace identifies the same socket at creation and reset. | Debug kernel, diagnostic sample. No transport repair or production failure-rate claim. |
| Private QEMU reset gate | Test whether ordering reset before data removes the race | Eleven debug restores answered the first RPC without a retry. The held old socket was reset. A normal-kernel second checkpoint and two independent clones passed. | The gate relies on Linux returning an event buffer after reset. It is not a general virtio acknowledgment contract. |
| Direct 1 GiB read during QEMU postcopy | Remove the runner's wait before the full read | All 35 cold QEMU/Firecracker pairs passed. Full-response p95 was 4.094 s for QEMU and 4.710 s for Firecracker. | One synthetic OCI workload; QEMU's snapshot file remained needed until background loading finished. |
| Firecracker Diff | Check repeated small-change checkpoints | Packed Diff publication was below one second at p95. A layered userfaultfd restore passed state and clone checks. | The first Full base was slow; the private Python pager made a full 1 GiB read very slow. Diff is developer preview. |

## Matched small OCI workload

One vCPU, 512 MiB VM RAM, 64 MiB retained data, warm snapshot files.
Seconds, p50 / p95 across 30 accepted runs per backend. Checkpoint includes
source teardown and publication. Resume includes full SHA-256 validation and
a verified response.

| Backend | First checkpoint | Local resume | Second checkpoint |
|---|---:|---:|---:|
| QEMU 11.1.3 stream | 1.011 / 1.078 | 1.279 / 1.334 | 0.751 / 0.804 |
| CH v53 Copy | 1.094 / 1.158 | 1.256 / 1.328 | 1.118 / 1.145 |
| Firecracker v1.18 File | 1.398 / 1.437 | 1.311 / 1.337 | 1.433 / 1.494 |

QEMU's compact stream reduced full-file hashing. Its second checkpoint met
the sub-second target; its first did not. The second QMP save took less time
despite moving about the same number of bytes. The cause has not been traced.
Firecracker's memory file was demand-paged, but full hash validation read it
before restore, removing much of that advantage in this configuration.

In the earlier QEMU rate screen, raising QMP's limit from 128 MiB/s to
2 GiB/s cut the median first checkpoint from 2.272 to 1.345 s with a
512 MiB guest, and from 11.202 to 4.747 s with a 2 GiB guest. Those are
five-run screening medians with eager restore and full-file hashes. They
do not replace the later p95 comparisons.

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
during the full check. This showed why the first response can be fast. It
did not prove that a real agent action finishes quickly. QEMU and CH loaded
RAM before answering in these profiles. Their container storage devices
differed from Firecracker's, so the later same-disk test is the stronger
comparison for the proposed block-disk density path.

## Same disk, 1 GiB retained data

One 512 MiB OCI disk and the same guest and Kata agent on all three VMMs.
QEMU used Fast Snapshot Load. See [the headline table](README.md#headline-result)
for p95 and `data/matched-fast-*.json` for p50, p95, exclusions, sizes and
phase statistics. Warm QEMU first-response p95 was 0.830 s versus 0.473 s
for Firecracker. Cold-entry p95 was 3.563 s versus 1.586 s. CH Copy reached
1.712 s warm and 4.177 s cold. All full checkpoints were about 5.4 to
5.6 seconds at p95. Every later full 1 GiB check passed.

QEMU reported active postcopy at every warm first response and 32 of 35
cold first responses. In 22 cold runs its first agent RPC hit a two-second
timeout, then a retry worked. The guest logged one `GetGuestDetails` call
per run, which places the failure before agent dispatch. The later guest
trace below identifies a reset-order race. The cold result is a repeatable
tail in this configuration.

The 22 timeout runs reached the first response in 3.468 s at median; the
other 13 took 1.474 s. Against the Firecracker run in the same round, the
median QEMU delay was 2.033 s in the timeout group and 0.075 s in the other
group. These are subsets of the same 35-run test, not new backend profiles.

## QEMU first-RPC diagnosis

A traced probe opened a new AF_VSOCK connection in 1 to 25 ms and wrote the
51 to 52 byte ttrpc request immediately. Its read then waited until the
two-second deadline in two diagnostic runs. Raising the deadline to five
seconds left the first request unanswered in all five runs. A fresh
connection returned the same RPC in 4 to 9 ms. Each guest console recorded
one `get_guest_details` call, consistent with only the retry reaching the
Kata-agent dispatcher.

With a 200-ms first-attempt deadline, three of five runs retried and all
five reached the first response in 1.515 to 1.822 s. Opening and closing an
empty vsock connection before the RPC gave five first-attempt successes and
1.445 to 1.555 s first responses. Waiting 20 ms without that connection
gave four successes and one timeout in five runs. These short, sequential
arms locate the delay after the host writes the first request. They do not
separate lost guest reception from delayed guest processing. In a separate
three-run trace, QEMU notified its post-load vsock transport-reset event
1.8 to 2.0 ms before the first RPC began. Two first calls still timed out.
That trace did not establish guest processing order. The individual
diagnostic timings are in `data/qemu-rpc-diagnosis.json` and
`data/qemu-reset-order.json`. A short retry or connection prime is a
workaround candidate, not a qualified fix.

Ten later lifecycles used the bundled debug guest kernel. In six cases the
guest received the RPC bytes, then reset the connection; the host waited
for its two-second deadline and the agent logged `ENOTCONN`. One first call
failed quickly when its bytes arrived just after reset. Three first calls
succeeded when the guest processed reset before the connection request.
One trace records the same socket address at connection insertion and reset.
All full lifecycle checks passed after retries. These are diagnostic runs,
excluded from the performance comparison. See [RPC trace](RPC-TRACE.md#guest-reset-ordering)
and `data/qemu-guest-vsock-trace.json`. A transport repair is still pending.

## QEMU vsock-prime cold control

The runner opened and closed an empty AF_VSOCK connection after QEMU resumed
and before its first `GetGuestDetails` RPC. It used the same 1 GiB OCI workload,
disk and cold-entry cache rule as the earlier same-disk run. QEMU and
Firecracker alternated order. All 70 lifecycles passed the 70% host-idle gate.
Seconds, p95 across 35 accepted runs per backend:

| Backend | Durable checkpoint | First checked response | Resume through full 1 GiB check |
|---|---:|---:|---:|
| QEMU with vsock prime | 5.311 | 1.576 | 6.033 |
| Firecracker | 5.482 | 1.526 | 4.559 |

All 35 prime connections succeeded. They took 15 ms at median and 36 ms at
p95. QEMU had no two-second first-RPC timeout, compared with 22 of 35 in the
earlier unprimed cold series. Three first RPCs failed in 19 to 28 ms and
worked on retry. The median paired QEMU minus Firecracker first-response
time was 92 ms. This result supports a narrow claim: the measured QEMU first
response is close to Firecracker when the connection is primed. It does not
explain the three failures or qualify a production tail.

The full-check totals have different sequencing. QEMU waited for its
background RAM load to finish before hashing 1 GiB; Firecracker faulted RAM
while hashing. A direct QEMU full read without that wait is the next
comparison. The aggregate is in `data/qemu-prime-cold.json`, and the 70
individual records are the `prm35b` rows in `data/runs.jsonl`.

## Direct 1 GiB read during QEMU postcopy

The next 35-pair cold-entry run kept the vsock prime and the same guest,
1 GiB OCI workload and 512 MiB disk. QEMU started the full guest read after
the first response, while its background RAM load continued. Firecracker
already read at that point. All 70 lifecycles passed the host-idle gate.
Seconds, p95:

| Backend | Durable checkpoint | First checked response | Full checked response |
|---|---:|---:|---:|
| QEMU | 5.270 | 1.587 | 4.094 |
| Firecracker | 5.467 | 1.608 | 4.710 |

The median paired first-response difference was 1 ms. QEMU's full response
was 612 ms earlier at median across the paired rounds. All 35 QEMU first
responses occurred while postcopy was active. One first RPC failed quickly
and worked on retry; none waited two seconds. At the end of the full read,
QEMU reported postcopy complete in 33 runs and still active in two. The
runner kept the snapshot file until background loading completed in all runs.

The prior 6.033 s QEMU p95 was a total from a runner that waited for
background loading before starting the full read. It should not be used as a
guest full-response comparison with Firecracker. The direct-read aggregate
is `data/qemu-early-full-cold.json`; the `efr35` rows in `data/runs.jsonl`
contain each attempt. This measures a synthetic full-memory hash, not a
finished model or tool action.

## Private reset gate, matched warm and cold

The experimental QEMU binary then ran 30 warm and 30 cold-entry pairs with
Firecracker. All 120 runs passed, with no exclusions. The normal guest,
kernel, OCI disk and probe hashes match across both backends and cache arms.
The runner used no priming connection, no fixed delay and the same two-second
RPC deadline. Both VMMs started the full 1 GiB read after the first response.

Seconds, p50 / p95:

| Snapshot files | Backend | Durable checkpoint | First checked response | Full 1 GiB checked response |
|---|---|---:|---:|---:|
| Warm | QEMU with gate | 5.246 / 5.387 | 0.762 / 0.788 | 3.021 / 3.154 |
| Warm | Firecracker File | 5.315 / 5.400 | 0.454 / 0.481 | 2.421 / 2.476 |
| Cold entry | QEMU with gate | 5.043 / 5.197 | 1.489 / 1.574 | 3.900 / 4.108 |
| Cold entry | Firecracker File | 5.246 / 5.442 | 1.423 / 1.594 | 4.407 / 4.519 |

All 60 QEMU restores answered the first agent RPC on the first attempt.
All 60 first checked responses arrived during `postcopy-active`. The guest
checked 1 GiB after that response; QEMU's backing file remained held until
background loading completed. Every final resource record shows no VMM
process left after cleanup.

The paired cold first-response difference was 53 ms at median, with QEMU
slower. Their p95 values are close; they do not establish a winner for that
boundary. QEMU completed the full cold read sooner in this series, while
Firecracker was faster in the warm series. Neither achieved the sub-second
full-checkpoint or cold-response target.

The warm QEMU `agent_connect` phase includes QMP `cont`. That call took
197 ms at p50 and 245 ms at p95; the first agent RPC took 24 ms and 29 ms.
The later resume-path profile below identifies disk-cache invalidation in
that call. Removing the reset race alone leaves a warm latency difference.

Aggregates: [warm](data/qemu-reset-gate-warm.json) and
[cold](data/qemu-reset-gate-cold.json). Individual records are `gtw30` and
`gtc30` in `data/runs.jsonl`. [The patch report](RPC-TRACE.md#private-qemu-gate-experiment)
records the Linux-specific assumption and remaining correctness checks.
CH was not rerun here; its earlier Copy series remains a separate control.

## Resume API profile and private disk cache

A ten-pair warm control measured QEMU `cont` at 180 ms median, versus 1 ms
for Firecracker's resume request. QEMU traces and host strace placed
190.672 ms in two `POSIX_FADV_DONTNEED` calls during block activation.
With `drop-cache=false`, both calls disappeared. This existing file option
requires an unchanged base and private writable disks with no external writer.

The 30-pair warm repeat accepted all 60 runs. The cold repeat needed one
extra pair because one Firecracker run failed the host-idle gate. All 122
lifecycles passed; 121 met the performance filter. The table uses the 120
runs in complete accepted pairs and keeps the unpaired QEMU result separate.
No QEMU first agent RPC retried. Seconds, median / p95:

| Cache | Backend | Durable checkpoint | First checked response | Full 1 GiB response |
|---|---|---:|---:|---:|
| Warm | QEMU, private disk cache | 5.213 / 5.370 | 0.585 / 0.614 | 2.814 / 2.925 |
| Warm | Firecracker File | 5.200 / 5.296 | 0.455 / 0.498 | 2.391 / 2.468 |
| Cold entry | QEMU, private disk cache | 5.074 / 5.333 | 1.382 / 1.577 | 3.809 / 4.007 |
| Cold entry | Firecracker File | 5.220 / 5.384 | 1.452 / 1.616 | 4.505 / 4.696 |

QEMU's median resume API was 20 ms warm and 22 ms cold. Firecracker's was
about 1 ms in both. QEMU still has a warm gap. Cold p95 values are close;
this does not settle device cost, guest flush semantics or memory density.
QEMU has more configured devices. A separate API check confirmed Firecracker's
default `cache_type=Unsafe`; an explicit Writeback control is still needed.
Checkpoint files are explicitly synced and sealed in both existing paths.
CH was not rerun.

Another checkpoint after changing 64 MiB and two independent clones passed
full-state and private-disk checks. The [profile report](RESUME-PROFILE.md)
records attribution, cache conditions, exclusions and reproduction. The
[separate dataset](data/resume-profile.json) contains all 162 unprofiled
control/pilot/validation runs, including the one excluded run, plus two
diagnostic profiles and the configuration check. The main 1,553-record
`runs.jsonl` dataset remains unchanged.

## Verified cache and repeated Diff

A verified local cache avoided repeating full SHA-256 for each restore. With
512 MiB VM RAM and 64 MiB data, warm cache-hit p95 was 0.590 s for QEMU,
0.830 s for CH and 0.401 s for Firecracker. With cold snapshot file pages,
the values were 0.934, 1.671 and 1.026 s. These times start after staging.
The cache's first cold-source miss through response was about three seconds
in one measurement per VMM. The cache did not make checkpoint publication
or transfer free.

Firecracker's packed Diff used an existing sealed Full base and captured
64 MiB of changed memory. Its 30-run warm p95 was 0.775 s to publish the
Diff and 0.559 s to restore with a layered userfaultfd pager. Cold-entry
p95 was 0.826 s and 1.166 s. A later cold series with faster polling and
parallel startup reached 0.843 s checkpoint and 1.095 s restore p95 across
32 accepted runs. The first Full checkpoint before a base existed was
4.573 s p95. The Python pager took about 20 seconds for the later full
1 GiB check; that is prototype overhead, not a usable product path. The
base and delta must both remain available, and Firecracker marks Diff as
developer preview.

The bare-guest File/Uffd check restored the same 512 MiB snapshot 35 times
per cache arm. Warm full local restore p95 was 1.014 s for `File` and
1.228 s for `Uffd`; both included complete hash validation. After staging,
their p50 values were 0.067 and 0.232 s. The private Uffd pager copied
about 7 MiB by the hot response. A later Full checkpoint faulted in the
remaining RAM and took 6.104 s in one run. This shows that userfaultfd is
a mechanism, not an automatic speed gain.

The Q35 PMEM/DAX check used a read-only Kata system image. Its small
screening result saved about 67 ms relative to Q35 block, with about
15 MiB less post-response process PSS. The Q35 test executable was about
312 KiB larger than the reduced `microvm` build and enabled more device
configuration symbols. The result does not justify changing the proposed
QEMU `microvm` machine. PMEM/DAX reduces copies of the system image; it
does not make workload RAM lazy on restore.

## Correctness and missing evidence

The tested lifecycles checked source destruction, restored memory and disk
state, second checkpoints, independent clone writes, guest clock repair and
agent reconnection. Initial clone entropy output repeated after a simple
guest entropy write. An explicit kernel CRNG reseed fixed the bare-guest
check; the final QEMU probe passed one full clone lifecycle. This is not a
new p95 series. Process-exit injection left partial checkpoints unpublished.
It did not test power loss or worker restart reconciliation.

QEMU local-mode kernel-vsock passed on `virtlab2400`; a global-mode control
reached a host listener. `virtlab725` lacked the namespace API, and its CPU
and kernel did not match the source snapshot. No cross-node VM restore ran.
QEMU and CH virtiofsd lost an open-unlinked file handle after restore, even
when a checkpoint operation reported success. That configuration needs a
fail-closed rule or a stated workload limit.

The remaining product tests are: OpenShell request to first completed agent
action, cold and concurrent restores, same-CPU cross-node restore, host
restart, storage consistency, per-sandbox network policy, credentials,
traffic fencing, corrupt snapshot handling and resource limits under load.
