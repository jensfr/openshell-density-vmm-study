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

The timing records for these controls are in
[qemu-rpc-diagnosis.json](data/qemu-rpc-diagnosis.json). Run
`python3 data/check_runs.py` to reproduce the 22/13 split and the paired
medians from the individual records. The [one-run demo](DEMO.md) includes
the traced command.

## Reset lead and next test

The tested QEMU build calls `vhost_vsock_common_post_load()` after loading
the vsock device. For non-CPR migration, it schedules a virtual-clock timer
to send `VIRTIO_VSOCK_EVENT_TRANSPORT_RESET` after migration completes. The
runner issues QMP `cont` and immediately starts the host RPC. That ordering
makes a reset race plausible, but the current logs do not timestamp reset
delivery or guest packet reception. The empty-connection control is also
consistent with a guest-readiness effect.

The next trace should record QMP `cont`, QEMU's reset event, host
connect/write/read, guest vsock receive and Kata-agent dispatch. Align the
host and guest clocks with a marker before comparing their timestamps. Run
it with the unchanged two-second deadline first.
If the reset drops the first connection, test a patch that exposes a
transport-ready signal or completes the reset before allowing the worker
to call the agent. A bounded retry remains a recovery path, not proof that
the transport is ready. Re-run the cold 35-round series and the isolation
matrix before treating a patch as a latency fix.

For a presentation, the result is simple: a 3.563 s QEMU cold first-response
p95 concealed a two-second wait on the first vsock RPC. Per-call tracing
found the wait; the second connection answered in milliseconds. The QEMU
reset path is the next hypothesis to test, not yet the cause.
