# The first QEMU agent RPC after cold restore

## Finding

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
The trace does not show when the guest handles the event or receives the
request. The instrumentation patch and raw logs are kept with the local
experiment, not in this repository. The three event times are in
[qemu-reset-order.json](data/qemu-reset-order.json).

The next trace needs guest-side vsock reset, connection and receive events,
plus Kata-agent accept and dispatch. It should keep the two-second deadline
and compare a failing run with a fast run. A guest clock marker is needed
before ordering guest events against host events. Priming removed the
two-second wait in 35 cold runs, but three first RPCs still failed quickly.
It is a workaround candidate, not a cause or a product fix. After any
transport change, rerun the cold comparison and vsock isolation checks.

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

Before another series, check free space and verify the pinned guest kernel's
tracefs support. If it lacks the needed event, use a trace-enabled guest
kernel or add a small Kata-agent accept log to a private debug build. Compare
the guest receive path in a timeout and a fast run before changing the
transport.

For a presentation, the result is simple: a 3.563 s QEMU cold first-response
p95 concealed a two-second wait on the first vsock RPC. Per-call tracing
found the wait; the second connection answered in milliseconds. The reset
event left QEMU before the first call, so the guest receive path is the next
place to inspect.
