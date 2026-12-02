# Run the save and restore demo

This page shows how to save a running application's state, end its VM process,
then start a new process and continue the application. Saving state is a
**checkpoint** or snapshot; starting from it is **restore**. The guest is the
operating system inside the VM. QEMU, Firecracker and Cloud Hypervisor (CH)
are host programs that run VMs, called hypervisors.

These commands require the already prepared private `virtlab2400` host. They
are not a setup guide for an empty Linux machine. The host must have KVM
hardware virtualization, Podman, the recorded hypervisor executables, Kata
kernel/system image, Rust kata-agent, test disk and prepared runner
directories. The scripts need the shown sudo access. This repository does not
distribute those large guest files or provide an OpenShell deployment.

The Rust kata-agent runs inside each VM and starts and controls the test
containers. The runners call it directly, without a Kata shim, Agent Sandbox
or OpenShell. The application retains 1 GiB of known data in a 1.5 GiB VM. Its
first reply checks 64 KiB; a later check reads all 1 GiB.

One demonstration proves that one save/restore worked. It cannot establish
p95, the time by which at least 95% of selected repeated runs finish. Use
[Results](RESULTS.md) for the measured 30-pair comparisons.

## Architecture of this demo

```mermaid
flowchart LR
    Helper["Host test scripts<br/>start VMs and send control commands"] -->|start and save| Original["Original QEMU process<br/>runs the VM"]
    Original --> Guest["Guest OS<br/>kata-agent and application containers"]
    Original -->|save memory and devices| State["Saved VM state file"]
    Helper -->|copy after original process exits| Disk["Saved private writable disk"]
    State -->|load state| New["New QEMU process"]
    Disk -->|private disk copy| New
    New --> Continued["Application continues<br/>from its saved state"]
```

QEMU control commands use **QMP**, a host-side JSON management protocol.
Requests to kata-agent use **vsock**, a separate host-to-guest channel that
does not need an IP network card. The QMP socket controls QEMU; vsock reaches
the service inside the guest. They serve different purposes.

## Before running

Log in to the test host:

```sh
ssh core@virtlab2400.virt.eng.rdu2.dc.redhat.com
```

Set the host paths. Check that no other Podman test workload is running; the
runners refuse to start if that list is nonempty. Do not start concurrent
experiments while taking timings.

```sh
root=/var/home/core/qemu-lifecycle-20261121
disk=$root/fast-snapshot-20261125/oci-layer-warm1/containers.ext4
sudo podman ps --format '{{.Names}} {{.Status}}'
sha256sum "$disk"
df -h "$root"
```

The disk hash should be
`7e8c0530f7718d791359fb00ceb9398219b26354565a13f547b757fbaa353b06`. Check free
space before a run. A previous trace run filled `/var` and failed. Saving
RAM and making private disk copies needs several files.
The matched runner uses fs-verity, Linux file-content integrity checking,
before it publishes a checkpoint. The SHA-256 hash above identifies the exact
disk. The kernel, agent and executable hashes are recorded separately by the
runner.

## Check repeated saves with file-mapped RAM

The current QEMU test retains its saved RAM region and restores it at its
recorded file offset. Both commands below check three saves and restores,
including a third saving VM that reads only a small amount of application
RAM after the files are warmed or evicted. Pick new short names and run them one
after the other, after any measurement series has finished:

```sh
runner=$root/offset-ram-20261201/runner-v5
sudo unshare --mount --propagation private bash \
  "$runner/run-rhel-mapped-scratch.sh" "$root" demoq1 warm offset
sudo unshare --mount --propagation private bash \
  "$root/third-checkpoint-20261202/runner-v1/run-third-checkpoint.sh" \
  "$root" demof1 warm
```

Use `cold-entry` instead of `warm` to evict and check the snapshot file
pages before restore. These are the prepared-host runners described above;
they do not install assets on a new host. Show the complete third-save
time and its phases:

```sh
sudo jq '.operations[] | select(.name == "checkpoint_3") |
  {seconds, phases: [.phases[] | {name, seconds}]}' \
  "$root/demoq1/run/measurements.json"
sudo jq '.operations[] | select(.name == "checkpoint_3") |
  {seconds, phases: [.phases[] | {name, seconds}]}' \
  "$root/demof1/run/measurements.json"
```

For QEMU, `mapped_ram_normalize` checks zero-page ranges and prepares the
small CPU/device-state file. It keeps RAM in QEMU's existing saved file,
without copying populated RAM into a new file. It runs as a function inside
the Python controller after the QEMU process exits. Use `split` instead of
`offset`, with a new output name, to run the copying control.

```mermaid
flowchart LR
    Controller["Host controller"] -->|QMP save| QEMU["QEMU process"]
    QEMU -->|writes| Full["Full migration file"]
    Full --> Converter["Controller function<br/>checks zero slots"]
    Converter --> Files["Retained RAM file<br/>and CPU/device state"]
    Files --> Publish["Controller flushes,<br/>seals and publishes"]
```

In the proposed OpenShell density path, this function would belong in the
compute driver's QEMU controller. The test has no OpenShell integration.
The complete save timer includes the work after QEMU exits. Process exit
alone does not prove that a checkpoint is durable or that all file-cache
memory has been released.

## Run the earlier first-response comparison

Choose a new short name such as `democ1`; do not reuse an existing output
directory. This runs one QEMU test and one Firecracker test, one after the
other. Each saves a checkpoint and restores it. QEMU uses the experimental
connection-reset patch and the private-disk cache setting from the latest
report. Both VMs now have one NIC, no balloon, and guest disk flushes enabled.

```sh
sudo env QEMU_PRIVATE_DISK_CACHE=1 VMM_MATCHED_DEVICES=1 \
  unshare --mount --propagation private bash \
  "$root/matched-devices-20261126/runner-v6/run-matched-fast-kata.sh" \
  "$root" democ1 1 cold-entry "$disk" 0 1 \
  vsock-reset-gate-20261126/build/qemu-system-x86_64
for backend in qemu fc; do
  sudo jq '{backend, lifecycle, checkpoint_seconds, first_response_seconds, full_response_seconds}' \
    "$root/democ1/r01$backend/result.json"
done
```

Here, `1` after the name requests one pair. `cold-entry` removes the saved
snapshot files from the host's RAM cache and checks that before restoring. Use
`warm` instead to keep the snapshot pages cached. This does not empty the
whole host cache. `0 1` disables the old empty-connection workaround and
starts QEMU's full memory check while background loading can still run.
`unshare` gives the test a private view of host filesystem mounts.

To observe RAM before the full check, run a separate pair with a new name:

```sh
sudo env QEMU_PRIVATE_DISK_CACHE=1 VMM_MATCHED_DEVICES=1 VMM_IDLE_WINDOW=30 \
  unshare --mount --propagation private bash \
  "$root/matched-devices-20261126/runner-v6/run-matched-fast-kata.sh" \
  "$root" demom1 1 warm "$disk" 0 1 \
  vsock-reset-gate-20261126/build/qemu-system-x86_64
for backend in qemu fc; do
  sudo jq '.samples[] | {after_seconds: .scheduled_seconds,
    vmm_pss_mib: ([.vm_processes[].Pss_kib] | add / 1024),
    collection_seconds: ((.end_ns - .start_ns) / 1000000000)}' \
    "$root/demom1/r01$backend/resumed/idle-memory.json"
done
```

PSS counts the process's resident RAM and divides shared pages among users.
This samples around the first response, then 0.25, 1, 5 and 30 seconds later.
The heartbeat keeps running, but no application request reads the saved 1 GiB
until after observation. Each sample takes about a tenth of a second. Use
`cold-entry` for the cold control. The memory run's `full_response_seconds`
includes the deliberate 30-second wait, so do not compare it with the ordinary
latency table. Process PSS excludes other cache and worker costs.

`QEMU_PRIVATE_DISK_CACHE=1` keeps QEMU's virtual-disk cache on restore. Use it
only with this prepared unchanged base and private writable disks. Do not copy
the setting to shared disks that another host can change.

| Output field | What it measures |
|---|---|
| `lifecycle` | The runner's application-state validation result; it is not a duration. |
| `checkpoint_seconds` | Pause containers, save VM state, end the original process, capture the disk, write and integrity-check files, then publish the checkpoint. |
| `first_response_seconds` | Make the restore disk copy, start/load a new VM, reconnect to the agent, repair clock/random state, continue the application, and check its first 64 KiB. |
| `full_response_seconds` | Time from that same restore start through the later full 1 GiB read and hash check. |

Read `measurements.json` for the time spent in each operation:

```sh
sudo jq '.operations[] | select(.name == "resume") | {seconds, phases: [.phases[] | {name, seconds}]}' \
  "$root/democ1/r01qemu/measurements.json"
```

The current p95 values are 0.612 s warm / 1.535 s cold for QEMU's first
response and 0.588 / 1.787 s for Firecracker. A single run can differ. The
full durable save still takes about five seconds. The tested cards and flush
settings now match; console and connection implementations still differ. See
[Method](METHOD.md) before treating this as a product comparison.

## Repeat the private demand-loading experiment

The [later QEMU pilot](DEFERRED-LOAD.md) keeps unused RAM unloaded while
the VM runs. It uses another private patch and its own newer OCI test image.
It is separate from the QEMU/Firecracker timing comparison above.

On the prepared host, check that no other test is running and at least 7 GiB
of disk space is free. This runner uses a 16 GiB container limit, while the
VM still has 1.5 GiB. Pick a new short output name:

```sh
sudo unshare --mount --propagation private bash \
  "$root/deferred-load-20261126/runner-v6/run-deferred-fast-kata.sh" \
  "$root" dlm01 warm deferred 1
sudo jq '{lifecycle, mode, cache, second_checkpoint_before_full_read,
  source_destroyed_before_publication, same_cid_reused_after_termination}' \
  "$root/dlm01/r01/result.json"
sudo jq '.samples[] | {after_seconds: .scheduled_seconds,
  pss_mib: (.vm_processes[0].Pss_kib / 1024), state: .migration.status}' \
  "$root/dlm01/r01/resumed/idle-memory.json"
sudo jq '.operations[] | select(.name == "checkpoint_2") |
  {seconds, phases: [.phases[] | {name, seconds}]}' \
  "$root/dlm01/r01/measurements.json"
```

Replace `deferred` with `eager-control` and use a new name to re-enable normal
background loading in the same QEMU binary. Replace `warm` with `cold-entry`
to evict and check snapshot-file pages. The runner records four 30-second
observation windows, so expect several minutes for a complete run.
The resume operation's total includes those deliberate waits. Its
`first_sample` phase ends at the first response; `validation` starts the
restore timer. Their timestamps in `measurements.json` give that interval.

The private binary reads `QEMU_TEST_DEFER_FAST_LOAD=1` from its environment.
The runner sets this, keeps snapshot files open, and uses the normal QMP
load/continue commands. Before the next save it pauses the containers, stops
the VM and calls `x-fast-snapshot-load-drain`. It waits for loading to finish
before saving a complete new snapshot. Inspect each VM's `qemu.argv.json`
and `qmp.jsonl` for the exact process and control commands. Do not add this
flag to the older manual helpers, which lack the required drain sequence.

The runner verifies the original full RAM hash through growing read sections.
It removes only its synthetic disks and snapshots after success and retains
commands, logs and results. Do not compare its section-scan total with the
older single-request full-check timer.

## Watch the actual VM processes

In a second terminal, run this while a test is active:

```sh
ssh core@virtlab2400.virt.eng.rdu2.dc.redhat.com
sudo podman ps --format '{{.Names}} {{.Status}}'
sudo ps -eo pid,args | grep -E '[q]emu-system|[f]irecracker|[c]loud-hypervisor'
```

The processes start and exit quickly. An empty list can mean the test has
finished or is between ending the old VM and starting the restored one. It
does not imply that a VM was simulated. The saved command lines and per-run
logs show which executable actually ran.

## Start, checkpoint and restore QEMU by hand

This section demonstrates the earlier QMP migration path. Use the
file-mapped commands above for the latest retained-RAM experiment; its
bundle also needs a CPU/device companion file and the manifest's RAM offset.

These helpers use the original, unpatched QEMU build and its original disk
cache policy. They show the individual commands; they do not reproduce the
latest optimized timings. The matched command above uses the latest setup.

The scripts call kata-agent through Linux AF_VSOCK. The original QEMU process
exits before the new process loads state. Each restored VM gets a private
writable disk. QEMU reads saved RAM from `vm.state` while the guest runs.

The [demo helpers](demo/) keep the guest setup and QMP commands short enough
to inspect. Run these commands on `virtlab2400` after the first setup block
above. Pick a new series name each time. The helper prints the full Podman and
QEMU command before it starts the VM.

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

`start-qemu.sh` runs `qemu-system-x86_64` with KVM, a `microvm` machine type,
1 virtual CPU, 1.5 GiB RAM, the Kata kernel and root disk, a private writable
container disk, vsock and QMP. The status query should return `running`. The
guest starts kata-agent as its first process, PID 1. Create the 1 GiB OCI test
workload, then save it:

```sh
bash "$root/manual-demo-tools/init-qemu.sh" "$root" "$series"
bash "$root/manual-demo-tools/checkpoint-qemu.sh" "$root" "$series"
ls -lh "$root/$series/snapshot/vm.state" \
  "$root/$series/snapshot/containers.ext4"
sudo podman ps --format '{{.Names}} {{.Status}}'
```

The checkpoint helper calls Kata-agent `PauseContainer` to pause the
application containers and checks that the pause completed. This is called
freezing; the agent itself can still run. It then sends QMP `stop` to stop the
virtual CPUs and `migrate` to save RAM and device state to a local file. The
command is named migration, but this demo does not move a live VM across a
network. It waits for `query-migrate` to report `completed`. Only then does it
end the original QEMU process, copy the writable disk and sync both files. The
final `podman ps` should be empty. `qmp_save_seconds` measures QMP stop and
save. `checkpoint_demo_seconds` starts at the request to pause the application
and ends after the file sync.

```sh
bash "$root/manual-demo-tools/resume-qemu.sh" "$root" "$series"
sudo python3 "$root/manual-demo-tools/qmp.py" \
  "$root/$series/resumed/qmp.sock" query-status
jq '{file, nonce, ram_sha256}' "$root/$series/before.json" \
  "$root/$series/after.json"
sudo podman stop -t 1 "manual-qemu-$series-resumed"
```

The restore helper starts a **new** QEMU process with `-incoming defer -S`.
`-incoming defer` waits for a later load command; `-S` keeps the virtual CPUs
stopped. The helper sends QMP `migrate-incoming` with the saved state file,
waits for virtual devices to load, then sends `cont` to continue the VM. It
reconnects to kata-agent, repairs the guest clock and random-number state,
lets the container continue, and checks the file and first 64 KiB of RAM. It
then waits for all RAM to load and checks the full 1 GiB.
`first_response_seconds` starts before the private disk copy and ends at the
first checked response. The script fails if the restored file content or
checked RAM hash differs from the value recorded before saving. The 1 GiB test
checks all application data; it does not complete a model or tool request.

In the checked `mdq02` run, QMP save took 1.270 s, the demo checkpoint took
2.549 s, and restore through the first checked response took 2.727 s. These
single-run demo timers include separate shell and Podman calls. They omit
fs-verity publication and do not enforce cold snapshot file pages. Use the
matched series above for backend comparisons.

## Inspect the resume cache finding

The [resume-command report](RESUME-PROFILE.md) shows the kernel calls that
explained QEMU's disk-cache delay. The latest command near the top uses
`runner-cached` and `QEMU_PRIVATE_DISK_CACHE=1`. The manual helpers keep their
original binary and cache policy. Those are different demo configurations.

The setting keeps disk-file data already cached in host RAM. It does not
reserve RAM or stop Linux from reclaiming it. It is valid here because the
base image is unchanged and each restore gets a new private writable disk.

## Older comparison commands and recorded examples

These commands retain the original binaries and settings from the earlier
same-disk comparison. They are useful to reproduce the original delay and run
the CH Copy reference. They do not select the latest QEMU patch or
private-disk cache setting. The same prepared host paths above are required.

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

In a second terminal, run this while the first command is active. The hypervisor
processes appear inside the Podman test container and disappear after ending
the original VM and during restore.

```sh
ssh core@virtlab2400.virt.eng.rdu2.dc.redhat.com
sudo podman ps --format '{{.Names}} {{.Status}}'
sudo ps -eo pid,args | grep -E '[q]emu-system|[f]irecracker|[c]loud-hypervisor'
```

The VM phases are short. Repeat the `ps` command if it catches a gap between
ending the original VM process and restore.

Read the results after both commands finish:

```sh
for run in demoqa/r01qemu demoqa/r01fc democh/r01ch; do
  sudo jq '{backend, lifecycle, checkpoint_seconds, first_response_seconds}' \
    "$root/$run/result.json"
  sudo jq '.operations[] | select(.name == "resume") | {seconds, phases: [.phases[] | {name, seconds}]}' \
    "$root/$run/measurements.json"
done
```

`checkpoint_seconds` includes ending the original VM process, writable-disk
capture, sync, sealing and publication. `first_response_seconds` starts before
the private disk copy and ends after agent reconnect, clock and random-state
repair, application continuation and the first 64-KiB response. The full 1-GiB
check continues afterward.

One recorded run with cold snapshot files on 26 November returned 5.243 s
checkpoint and 1.528 s first response for QEMU, 5.595 s and 1.542 s for
Firecracker, and 5.670 s and 4.360 s for CH. Another QEMU run answered in
3.538 s after the first agent RPC waited two seconds. This variation is why
the comparison uses repeated runs. The live demo proves one successful
save/restore, not its p95.

To see the QEMU RPC stall, run the separate instrumented profile. It records
only timing and byte counts for the first `GetGuestDetails` attempt. The
`probe_io write` line confirms that the 52-byte management request using the
ttrpc protocol was written; `probe_io read` shows how long the client waited
for a response.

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

To show the later matched path, run one cold QEMU/Firecracker pair with QEMU's
empty vsock connection and direct 1 GiB read. Use a new series name if
`demof1` already exists:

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
full 1 GiB read before waiting for background RAM loading. The 35-pair result
is in `data/qemu-early-full-cold.json`. A single demo run will vary.

## Inspect the reset race

This section is an optional investigation of the old connection failure. An
RPC is a management request to kata-agent. The first request here is
`GetGuestDetails`, which asks the agent about the guest. A race is an ordering
problem: a restore reset can close a connection that has just been opened. A
QEMU-side notification does not prove the guest has finished processing that
reset.

The completed debug trace is small enough to inspect without running a new
test. This example shows the guest receiving request bytes, handing a new
connection to the agent, and then resetting that same socket. The host waits
until its deadline and retries. These logs use the debug guest kernel and are
not performance samples.

```sh
sudo head -25 "$root/vsk03/r01qemu/resumed/console.log"
sudo cat "$root/vsk03/r01qemu/resumed/probe-stages.log"
```

Compare `sk=` on `connected:` and `reset_socket:`. They match in the failed
call. Sort events by the timestamp printed inside each kernel trace line; the
console also contains buffered agent logs with a different clock.
`vsk03/r02qemu` is a first-call success with reset before the new connection.
The [trace report](RPC-TRACE.md#guest-reset-ordering) explains the finding.

To repeat the diagnostic, use a fresh name such as `vskdemo`. The prepared
image mounts tracefs, the filesystem used to control Linux kernel event
tracing, before starting the same agent. The final argument selects the debug
kernel already present in the Kata bundle.

```sh
sudo unshare --mount --propagation private bash \
  "$root/qemu-prototype-vsock-20261126/run-matched-fast-rpc-trace.sh" \
  "$root" vskdemo 1 cold-entry "$disk" 2s 0 0 \
  fast-snapshot-20261125/build-offline/qemu-system-x86_64 \
  trace trace-guest-20261126/image-vsock2 \
  kata/opt/kata/share/kata-containers/vmlinux-6.18.56-208-debug
sudo cat "$root/vskdemo/r01qemu/resumed/probe-stages.log"
```

The race does not appear on every run. A longer RPC deadline or a fixed sleep
does not establish that the guest has finished processing reset.

The private QEMU gate experiment supplies a before/after control. In
`vgate03`, an old connection saved from the original VM is reset before a new
connection arrives:

```sh
sudo cat "$root/vgate03/r01qemu/held-vsock.json"
sudo grep -E 'reset_work:|reset_socket:|op=REQUEST' \
  "$root/vgate03/r01qemu/resumed/console.log"
sudo cat "$root/vgate03/r01qemu/resumed/probe-stages.log"
```

The first `GetGuestDetails` attempt succeeds. To run the guest without extra
tracing with this experimental binary and compare it with Firecracker, use a
new name:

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
describes its Linux-specific assumption and remaining checks. The manual
helpers earlier on this page still select the original QEMU binary. The
patched executable uses the same QEMU command line and QMP sequence.
