# The first QEMU agent RPC after cold restore

## Finding

Guest-kernel traces found a reset-order race. A new RPC connection can reach
the guest before it processes QEMU's restore-time vsock reset. The reset then
closes that new connection. In six diagnostic restores, the request bytes
arrived before the reset and the host waited for its two-second deadline.
Three first calls succeeded when the guest processed the reset first. One
more failed quickly when its request bytes arrived just after the reset.
The details and scope are in [Guest reset ordering](#guest-reset-ordering).

In the 35 accepted cold-entry rounds with the same 1 GiB OCI workload,
QEMU's first `GetGuestDetails` call hit a two-second deadline 22 times.
Those rounds reached the first 64 KiB response in 3.468 s at median,
2.033 s later than the Firecracker run in the same round. The other 13
QEMU rounds reached it in 1.474 s at median, 0.075 s later than their
Firecracker pair. One of those 13 had a quick failed first call and retry.
These are local runner timings, not OpenShell request times.

The first response is a Kata-agent RPC plus a 64 KiB probe check. The
workload stayed frozen during agent reconnect and guest clock and entropy
repair, then thawed before the probe check. The full 1 GiB check followed
later. See [Method](METHOD.md) for the timer boundaries and [individual
runs](data/runs.jsonl) for every round.

## Where the two seconds went

The original aggregate showed a slow `agent_connect` phase. We added
timing at the host probe's vsock connect, ttrpc write and read calls. In
the traced runs, AF_VSOCK connected in 1 to 25 ms and the host wrote a
51 to 52 byte request immediately. The read returned no bytes at the
two- or five-second deadline. A new connection then received a 173-byte
answer in 4 to 9 ms. The guest console recorded one `get_guest_details`
dispatch, consistent with only the retry reaching kata-agent.

One later demo run recorded this sequence:

```text
probe_stage connect 0.011426523 true
probe_io write 0.000017068 52 true
probe_io read 1.989626711 0 false
probe_stage connect 0.000961602 true
probe_io write 0.000017560 52 true
probe_io read 0.010434875 173 true
```

This places the wait after the host write and before Kata-agent dispatch.
It does not show whether the guest received the first vsock packet.

## Small controls

| Change | Result | What it says |
|---|---|---|
| Five-second first-call deadline | 5 of 5 first calls still timed out; a new connection answered | The slow call did not simply need another few seconds. |
| 200-ms first-call deadline | 3 of 5 retried; all five first responses took 1.515 to 1.822 s | A short retry can bound this observed delay, but the sample is too small for a product limit. |
| Open and close an empty vsock connection before the RPC | 5 of 5 first RPCs answered | Priming changes the outcome in these runs. |
| Wait 20 ms before the RPC, without priming | 4 of 5 answered; one still timed out | Delay alone is not a reliable fix. |

A later 35-pair cold run opened and closed an empty vsock connection before
QEMU's first RPC. All 35 connections succeeded, at 15 ms median and 36 ms
p95. No first RPC waited two seconds. Three failed quickly, in 19 to 28 ms,
then a new call answered. QEMU's first checked response took 1.576 s p95;
the paired Firecracker runs took 1.526 s. The paired QEMU minus Firecracker
median was 92 ms. All 70 lifecycles passed the host-idle gate. See
[qemu-prime-cold.json](data/qemu-prime-cold.json) and the `prm35b` rows in
[runs.jsonl](data/runs.jsonl).

The timing records for these controls are in
[qemu-rpc-diagnosis.json](data/qemu-rpc-diagnosis.json). Run
`python3 data/check_runs.py` to reproduce the 22/13 split and the paired
medians from the individual records. The [one-run demo](DEMO.md) includes
the traced command.

## Reset event timing and next test

The tested QEMU build calls `vhost_vsock_common_post_load()` after loading
the vsock device. For non-CPR migration, it schedules a virtual-clock timer
to send `VIRTIO_VSOCK_EVENT_TRANSPORT_RESET` after migration completes.
We instrumented that event path in a separate QEMU build and ran three cold
restores. QEMU notified the reset event 1.8 to 2.0 ms before the host began
its first RPC in all three runs. The first RPC timed out in two runs and
answered in the third. The reset does **not** leave QEMU after the RPC starts.
That QEMU trace did not show when the guest handled the event or received the
request. The instrumentation patch and raw logs are kept with the local
experiment, not in this repository. The three event times are in
[qemu-reset-order.json](data/qemu-reset-order.json).

The follow-up below records guest reset, connection, receive and accept
events with the same two-second deadline. It orders kernel events on the
guest's monotonic clock. Host and guest timestamps are not compared directly.

The first attempt to enable `agent.log=trace` stopped before the snapshot.
The guest boots its root filesystem read-only. Kata tried to create
`/tmp/policy.jsonl`, got `EROFS` and aborted policy initialization. We then
made a separate guest image whose init script mounts a tmpfs at `/tmp` and
execs the same Rust kata-agent as PID 1. Policy loading still fails closed.
The measured guest image was left unchanged.

Nine QEMU lifecycles with this trace image passed. Three first RPC reads hit
the two-second deadline; their retries answered in 6 to 8 ms. The other six
first reads answered in 15 to 106 ms. Each resumed guest logged one
`get_guest_details` dispatch. The two failed first calls in `agt07` reached
the first checked response in 3.668 and 3.704 s; four fast calls in that
series took 1.468 to 1.682 s. The trace-level agent log still has no socket
accept or packet-receive event. It confirms the earlier dispatch boundary,
not the guest-kernel cause. The nine individual records are in
[qemu-guest-agent-trace.json](data/qemu-guest-agent-trace.json).

A second trace image tried to enable the guest kernel's
`virtio_transport_recv_pkt` event. Its init script ran, but never reported
that tracefs was ready before teardown. The mount or event failure needs a
direct diagnostic. One more run failed while sealing the checkpoint: `/var`
was full, fs-verity returned `EIO` and Podman reported `ENOSPC`. That run is
recorded as a failed setup, not a vsock result. Its logs and the nine passing
runs are backed up on the laptop in
`/Users/jfreiman/tmp/openshell-density-vmm-study/guest-vsock-trace-20261126.tar.gz`.
The archive contains logs and timings, not VM RAM or disk images. The host
had 12 GiB free after its generated trace scratch disks were removed.

## Guest reset ordering

The kernel in `assets/kernel` matches the bundled Kata
`vmlinux-6.18.56-208` by SHA-256. Its config has `CONFIG_FTRACE` disabled.
The same local Kata bundle contains `vmlinux-6.18.56-208-debug` with FTRACE,
vsock events and kprobes. No new download or kernel build was needed.

Ten cold diagnostic lifecycles used that debug kernel and a separate guest
image. Its init script mounted tracefs under `/tmp` before starting the
same Rust kata-agent. It recorded port-1024 packets, socket insertion,
accept calls and the guest's reset handler. All ten full lifecycle checks
passed after any retry. These runs are excluded from the performance tables.

| Guest ordering | Runs | First RPC result |
|---|---:|---|
| New connection and request bytes, then reset | 6 | No reply before the two-second deadline; agent logged `ENOTCONN`. |
| New connection, reset, then request bytes | 1 | Failed in 1.5 ms; retry succeeded. |
| Reset, then new connection | 3 | First RPC succeeded in 26 to 39 ms. |

The socket-identity trace in `vsk03/r01qemu` provides a concrete example.
Times below come from the guest trace clock:

| Guest time | Event |
|---:|---|
| 3.021745 s | Guest receives the new connection request. |
| 3.023135 s | Kernel inserts the new connected socket. |
| 3.029782 s | Guest receives the 52-byte RPC request. |
| 3.032375 s | Kata's thread successfully accepts a vsock connection. |
| 3.046786 s | Restore reset closes the same socket address recorded at insertion. |

Kata then logged `Transport endpoint is not connected`. It did not dispatch
the first `GetGuestDetails`. The host RPC waited 1.988 s; the retry completed
in 3.6 ms. The trace contains no response packet for the first request before
the host deadline. In the two successful socket-identity controls, reset
processing preceded the new connection and did not reset a connected socket.

The earlier normal-kernel agent logs show the same `ENOTCONN` message in all
three timeout cases and none of their six first-call successes. That links
the debug trace to the original symptom. The debug kernel and tracing alter
timing, so these ten runs do not estimate the failure rate of the measured
kernel. They establish a mechanism for the failure in this fixture.

The local Linux source handles `VIRTIO_VSOCK_EVENT_TRANSPORT_RESET` by
resetting all connected sockets. Sending the event from QEMU does not mean
the guest has finished handling it. This explains why the earlier QEMU-side
timestamp alone did not resolve the race, and why an empty first connection
can help. It does not make priming a guaranteed repair.

The [parsed trace](data/qemu-guest-vsock-trace.json) includes every diagnostic
run, asset hashes and event ordering. It replaces kernel addresses with
labels and excludes RPC bodies. Addresses can be reused after a close.
The raw logs, kernel configs and scripts are backed up on the laptop in
`/Users/jfreiman/tmp/openshell-density-vmm-study/guest-vsock-kernel-trace-20261126.tar.gz`.

## Private QEMU gate experiment

A private QEMU patch now keeps kernel-vhost's data queues stopped until
Linux returns the reset-event buffer. The inspected guest driver returns
that buffer after processing the reset. QEMU then starts the data queues.
The guest kernel, Kata agent and two-second RPC deadline stay unchanged.
There is no priming connection or fixed delay.
The [experimental patch](qemu-vsock-reset-gate.patch) applies to the tested
QEMU source at `a7ae6d28cc50`. The original binary remains available for
before/after controls.

Ten debug-kernel restores passed with reset before the first connection.
Every first RPC succeeded without a retry. A separate control kept an old
source connection open while saving the snapshot. Its guest trace records:

| Guest time | Event |
|---:|---|
| 2.991875 s | Source connection inserted. |
| 3.088737 s | Restore reset closes that same socket. |
| 3.099863 s | New connection request arrives. |

That first RPC also succeeded. The patch therefore retains reset of source
connections in this control. The normal guest then passed restore, a second
checkpoint after changing 64 MiB, and two independent clones. All three
restores answered the first RPC on the first attempt.

The [parsed gate traces](data/qemu-vsock-reset-gate.json) contain all eleven
diagnostics, including the held source connection. Raw traces and the
normal-kernel lifecycle are backed up on the laptop. The archive SHA-256 is
`1c2c28e8b39dc8a6f1898ae41fcd5a91c04c53c47c4783887511bb905a37a2bd`.
The QEMU binary SHA-256 is
`4063b57d8c82d8feb13f50df084302c92b922b3fe4746ce0ec1bafb9ac660f7b`.

The normal-kernel comparison then passed 30 warm and 30 cold QEMU/Firecracker
pairs. None of the 60 QEMU restores needed a first-RPC retry. First-response
p95 was 0.788 s warm and 1.574 s cold for QEMU, versus 0.481 s and 1.594 s
for Firecracker. The [matched results](RESULTS.md#private-reset-gate-matched-warm-and-cold)
keep the full-check and checkpoint boundaries separate.

This is a private experiment, not a qualified QEMU fix. Returning an event
buffer is not a defined virtio reset acknowledgment. Other guests, packed
queues, device reset and snapshots while reset is pending need separate
work. A missing buffer return can keep the data path stopped. Local-vsock
isolation and cancellation tests also remain open for this patch.

For a presentation, the result is simple: a 3.563 s QEMU cold first-response
p95 concealed a two-second wait on the first vsock RPC. Per-call tracing
found the wait. Guest tracing then showed a restore reset closing a newly
created connection. A retry answered in milliseconds. Separate restore
cost from reconnect failures before attributing a tail to the hypervisor's
RAM-loading speed.

## Follow-up: time inside the resume call

After removing the observed RPC retry, a separate [resume profile](RESUME-PROFILE.md)
found disk-cache invalidation inside QEMU’s `cont`. The existing `drop-cache`
option avoids that work for the prototype’s unchanged base and private disk
copies. It is separate from the reset-gate patch and requires a storage
contract that excludes external writers.
