# Reproduce one local lifecycle

These commands run real QEMU, Firecracker and Cloud Hypervisor VMs on
`virtlab2400`. They use the pinned OCI disk, Kata kernel and Rust kata-agent
from this study. They do not call OpenShell or a Kata shim. One run shows the
lifecycle; use the published 35-run series for p95 claims.

Log in to the test host:

```sh
ssh core@virtlab2400.virt.eng.rdu2.dc.redhat.com
```

Set paths and check that no other Podman workload is running. The runners
stop if the inventory is nonempty.

```sh
root=/var/home/core/qemu-lifecycle-20261121
disk=$root/fast-snapshot-20261125/oci-layer-warm1/containers.ext4
sudo podman ps --format '{{.Names}} {{.Status}}'
sha256sum "$disk"
```

The disk hash should be
`7e8c0530f7718d791359fb00ceb9398219b26354565a13f547b757fbaa353b06`.
Choose new short series names for each run. These two commands make one cold
checkpoint and restore per backend:

```sh
sudo unshare --mount --propagation private bash \
  "$root/qemu-prototype-oci-disk-20261125/run-matched-fast-kata.sh" \
  "$root" demoqa 1 cold-entry "$disk"
sudo unshare --mount --propagation private bash \
  "$root/qemu-prototype-oci-disk-20261125/run-matched-ch-kata.sh" \
  "$root" democh 1 cold-entry "$disk"
```

In a second terminal, run this while the first command is active. The VMM
processes appear inside the Podman test container and disappear after source
teardown and restore.

```sh
ssh core@virtlab2400.virt.eng.rdu2.dc.redhat.com
sudo podman ps --format '{{.Names}} {{.Status}}'
sudo ps -eo pid,args | grep -E '[q]emu-system|[f]irecracker|[c]loud-hypervisor'
```

The VM phases are short. Repeat the `ps` command if it catches a gap between
source teardown and restore.

Read the results after both commands finish:

```sh
for run in demoqa/r01qemu demoqa/r01fc democh/r01ch; do
  sudo jq '{backend, lifecycle, checkpoint_seconds, first_response_seconds}' \
    "$root/$run/result.json"
  sudo jq '.operations[] | select(.name == "resume") | {seconds, phases: [.phases[] | {name, seconds}]}' \
    "$root/$run/measurements.json"
done
```

`checkpoint_seconds` includes source teardown, writable-disk capture, sync,
sealing and publication. `first_response_seconds` starts before the private
disk copy and ends after agent reconnect, time and entropy repair, thaw and
the first 64-KiB response. The full 1-GiB check continues afterward.

A checked single cold-entry run on 26 November returned 5.243 s checkpoint
and 1.528 s first response for QEMU, 5.595 s and 1.542 s for Firecracker,
and 5.670 s and 4.360 s for CH. Another QEMU run answered in 3.538 s after
the first agent RPC waited two seconds. This variation is why the comparison
uses repeated runs. The live demo proves the lifecycle, not its p95.

To see the QEMU RPC stall, run the separate instrumented profile. It records
only timing and byte counts for the first `GetGuestDetails` attempt. The
`probe_io write` line confirms that the 52-byte ttrpc request was written;
`probe_io read` shows how long the client waited for a response.

```sh
sudo unshare --mount --propagation private bash \
  "$root/qemu-prototype-rpc-trace-20261126/run-matched-fast-rpc-trace.sh" \
  "$root" demorpc 1 cold-entry "$disk" 2s
sudo cat "$root/demorpc/r01qemu/resumed/probe-stages.log"
```

In one checked run, `probe_io read` waited 1.988 s and returned zero bytes.
The retry read 173 bytes in 0.006 s. Your run may answer on the first
connection.

If the first call succeeds, repeat with a fresh series name. Do not infer a
p95 from one demonstration run. The 35-run cold series and its individual
timings are in `data/matched-fast-cold.json` and `data/runs.jsonl`.
