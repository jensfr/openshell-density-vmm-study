# Reproduce one local lifecycle

These commands run real QEMU, Firecracker and Cloud Hypervisor VMs on
`virtlab2400`. They use the pinned OCI disk, Kata kernel and Rust kata-agent
from this study. They do not call OpenShell or a Kata shim. One run shows the
lifecycle; use the published 35-run series for p95 claims.
For a direct QEMU command and QMP walkthrough, jump to
[Start, checkpoint and restore QEMU by hand](#start-checkpoint-and-restore-qemu-by-hand).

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
df -h "$root"
```

The disk hash should be
`7e8c0530f7718d791359fb00ceb9398219b26354565a13f547b757fbaa353b06`.
Check free space before a run. A trace run failed during fs-verity sealing
when `/var` reached 100% usage.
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

To show the later matched path, run one cold QEMU/Firecracker pair with
QEMU's vsock prime and direct 1 GiB read. Use a new series name if `demof1`
already exists:

```sh
sudo unshare --mount --propagation private bash \
  "$root/qemu-prototype-early-full-20261126/run-matched-fast-kata.sh" \
  "$root" demof1 1 cold-entry "$disk" 1 1
for backend in qemu fc; do
  sudo jq '{backend, lifecycle, checkpoint_seconds, first_response_seconds, full_response_seconds}' \
    "$root/demof1/r01$backend/result.json"
done
```

The first `1` enables QEMU's empty vsock connection; the second starts its
full 1 GiB read before waiting for background RAM loading. The 35-pair
result is in `data/qemu-early-full-cold.json`. A single demo run will vary.

## Inspect the reset race

The completed debug trace is small enough to inspect without running a new
test. This example shows the guest receiving a request, accepting a
connection and then resetting that same socket. The host waits until its
deadline and retries. These logs use the debug guest kernel and are not
performance samples.

```sh
sudo head -25 "$root/vsk03/r01qemu/resumed/console.log"
sudo cat "$root/vsk03/r01qemu/resumed/probe-stages.log"
```

Compare `sk=` on `connected:` and `reset_socket:`. They match in the failed
call. Sort events by the timestamp printed inside each kernel trace line;
the console also contains buffered agent logs with a different clock.
`vsk03/r02qemu` is a first-call success with reset before the new connection.
The [trace report](RPC-TRACE.md#guest-reset-ordering) explains the finding.

To repeat the diagnostic, use a fresh name such as `vskdemo`. The prepared
image mounts tracefs before starting the same agent. The final argument
selects the debug kernel already present in the Kata bundle.

```sh
sudo unshare --mount --propagation private bash \
  "$root/qemu-prototype-vsock-20261126/run-matched-fast-rpc-trace.sh" \
  "$root" vskdemo 1 cold-entry "$disk" 2s 0 0 \
  fast-snapshot-20261125/build-offline/qemu-system-x86_64 \
  trace trace-guest-20261126/image-vsock2 \
  kata/opt/kata/share/kata-containers/vmlinux-6.18.56-208-debug
sudo cat "$root/vskdemo/r01qemu/resumed/probe-stages.log"
```

The race does not appear on every run. A longer RPC deadline or a fixed
sleep does not establish that the guest has finished processing reset.

The private QEMU gate experiment supplies a before/after control. In
`vgate03`, an old source socket is reset before a new connection arrives:

```sh
sudo cat "$root/vgate03/r01qemu/held-vsock.json"
sudo grep -E 'reset_work:|reset_socket:|op=REQUEST' \
  "$root/vgate03/r01qemu/resumed/console.log"
sudo cat "$root/vgate03/r01qemu/resumed/probe-stages.log"
```

The first `GetGuestDetails` attempt succeeds. To run the normal guest with
this experimental binary and compare it with Firecracker, use a new name:

```sh
sudo unshare --mount --propagation private bash \
  "$root/vsock-reset-gate-20261126/runner/run-matched-fast-kata.sh" \
  "$root" demog1 1 cold-entry "$disk" 0 1 \
  vsock-reset-gate-20261126/build/qemu-system-x86_64
for backend in qemu fc; do
  sudo jq '{backend, lifecycle, checkpoint_seconds, first_response_seconds, full_response_seconds}' \
    "$root/demog1/r01$backend/result.json"
done
```

`0 1` disables priming and starts QEMU's full read during background RAM
loading. The [patch report](RPC-TRACE.md#private-qemu-gate-experiment)
describes its Linux-specific assumption and remaining checks.
The manual helpers below still select the original QEMU binary. The gate
uses the same QEMU command line and QMP sequence.

## Start, checkpoint and restore QEMU by hand

```mermaid
flowchart LR
    Helper["Demo scripts<br/>Podman, QMP, agent probe"] -->|start and save| Source["Source QEMU<br/>KVM microvm"]
    Source -->|runs| Guest["Guest<br/>Rust kata-agent + OCI workload"]
    Source -->|QMP migrate| State["vm.state<br/>RAM + device state"]
    Helper -->|copy after source exits| Disk["containers.ext4<br/>private writable disk"]
    State -->|QMP migrate-incoming| Fresh["Fresh QEMU<br/>KVM microvm"]
    Disk -->|virtio-blk| Fresh
    Fresh -->|resumes| Restored["Guest<br/>same Kata-agent + OCI workload"]
```

The scripts call kata-agent over host AF_VSOCK. The source QEMU process exits
before the fresh process loads the state. The writable disk is copied for
restore; QEMU reads its saved RAM from `vm.state` as the guest runs.

The [demo helpers](demo/) keep the guest setup and QMP commands short enough
to inspect. Run these commands on `virtlab2400` after the first setup block
above. Pick a new series name each time. The helper prints the full Podman
and QEMU command before it starts the VM.

```sh
series=mdemo1
test ! -e "$root/$series"
mkdir -p "$root/$series"/{source,snapshot,resumed}
cp --reflink=never "$disk" "$root/$series/source/containers.ext4"
bash "$root/manual-demo-tools/start-qemu.sh" "$root" "$series" source
sudo podman ps --format '{{.Names}} {{.Status}}'
sudo ps -eo pid,args | grep '[q]emu-system'
sudo python3 "$root/manual-demo-tools/qmp.py" \
  "$root/$series/source/qmp.sock" query-status
```

`start-qemu.sh` runs `qemu-system-x86_64` with KVM, a `microvm` machine,
1 vCPU, 1.5 GiB RAM, the Kata kernel and root disk, a private writable OCI
disk, vsock and QMP. The status query should return `running`. The guest
starts kata-agent as PID 1. Create the 1 GiB OCI test workload, then save it:

```sh
bash "$root/manual-demo-tools/init-qemu.sh" "$root" "$series"
bash "$root/manual-demo-tools/checkpoint-qemu.sh" "$root" "$series"
ls -lh "$root/$series/snapshot/vm.state" \
  "$root/$series/snapshot/containers.ext4"
sudo podman ps --format '{{.Names}} {{.Status}}'
```

The checkpoint helper calls Kata-agent `PauseContainer`, checks that the
container is frozen, then sends QMP `stop` and `migrate` to a file. It waits
for `query-migrate` to report `completed`. Only then does it stop source QEMU,
copy the writable disk and sync both files. The final `podman ps` should be
empty. `qmp_save_seconds` measures QMP stop and save. `checkpoint_demo_seconds`
starts at the freeze request and ends after the file sync.

```sh
bash "$root/manual-demo-tools/resume-qemu.sh" "$root" "$series"
sudo python3 "$root/manual-demo-tools/qmp.py" \
  "$root/$series/resumed/qmp.sock" query-status
jq '{file, nonce, ram_sha256}' "$root/$series/before.json" \
  "$root/$series/after.json"
sudo podman stop -t 1 "manual-qemu-$series-resumed"
```

The restore helper starts a **new** QEMU process with `-incoming defer -S`.
It sends QMP `migrate-incoming` with the saved state file, waits for the
devices to load, then sends `cont`. It reconnects to kata-agent, repairs the
guest clock and entropy, thaws the container, and checks the file and first
64 KiB of RAM. It then waits for all RAM to load and checks the full 1 GiB.
`first_response_seconds` starts before the private disk copy and ends at the
first checked response. The script fails if the saved file content or RAM
hash changes.

In the checked `mdq02` run, QMP save took 1.270 s, the demo checkpoint took
2.549 s, and restore through the first checked response took 2.727 s. These
single-run demo timers include separate shell and Podman calls. They omit
fs-verity publication and do not enforce cold snapshot file pages. Use the
matched series above for backend comparisons.

## Inspect the resume cache finding

The [resume profile](RESUME-PROFILE.md) shows how QEMU trace points and host
strace located disk-cache invalidation inside `cont`. The follow-up uses
`QEMU_PRIVATE_DISK_CACHE=1` in the isolated `runner-cached` directory.
The earlier demo commands keep their recorded binary and cache policy.
Do not apply `drop-cache=false` to a mutable disk shared with another writer.

To reproduce one pair with the latest cache setting, use a new name after
the setup above:

```sh
sudo env QEMU_PRIVATE_DISK_CACHE=1 unshare --mount --propagation private bash \
  "$root/resume-trace-20261126/runner-cached/run-matched-fast-kata.sh" \
  "$root" democ1 1 cold-entry "$disk" 0 1 \
  vsock-reset-gate-20261126/build/qemu-system-x86_64
```

Read `democ1/r01qemu/result.json` and `democ1/r01fc/result.json` for checkpoint
and first/full-response times. Both drivers still use their recorded device
and guest flush policies. See [Lessons learned](LESSONS-LEARNED.md).
