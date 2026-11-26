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

An attempt to enable `agent.log=trace` stopped before the snapshot. The
tested guest boots its root filesystem read-only. At trace level, Kata's
policy code tries to create `/tmp/policy.jsonl`. That failed with `EROFS`,
and the agent aborted because policy initialization returned an error. The
guest console shows the error and subsequent kernel panic. This is a trace
setup failure, not evidence about the vsock restore path. The next trace
needs a writable policy log location or a local Kata-agent change that keeps
policy loading fail-closed while making the optional debug log nonfatal.

For a presentation, the result is simple: a 3.563 s QEMU cold first-response
p95 concealed a two-second wait on the first vsock RPC. Per-call tracing
found the wait; the second connection answered in milliseconds. The reset
event left QEMU before the first call, so the guest receive path is the next
place to inspect.
