# QEMU checkpoint without the conversion VM

1 December 2026. The patched RHEL QEMU passed the full two-generation
container test with an offline file converter replacing the temporary
QEMU. One warm pair measured the second complete checkpoint at 7.466 seconds
with the converter and 8.455 seconds with the temporary VM, about 12% less
time. These are individual correctness pilots, not p95 results.

## What changed

After a restored VM changes its private RAM, our old runner saves a full
migration file, starts a temporary paused QEMU, and loads that file to
produce the next RAM file. It then saves the CPU/device state and copies
the disk again.

The new runner still completes normal QEMU migration. It stops the source
process, then splits the saved file into the next RAM file and a compact
CPU/device-state file. It retains the other RAM blocks, including firmware
and ACPI data, with corrected file offsets and alignment. Restore uses the
same QEMU incoming-migration and private file-mapping path as before.

The converter follows the saved page bitmap, which records which pages
contain data. A clear bit produces a zero page even if that unused file slot
contains old bytes. New output files prevent those bytes from leaking into
the next RAM generation. Unit tests cover this case, retained firmware
data, offset alignment, truncated input and refusing to overwrite a file.

This is a prototype file converter for the pinned x86_64 profile. It is not
a new supported QEMU export API. It rejects unknown configuration prefixes,
capabilities and RAM dimensions. A product implementation still needs a
format-maintenance decision and wider failure tests. It does not use the
Xen device-only commands or read live memory through `/proc/PID/mem`.

If integrated into OpenShell, the converter belongs in the host-side QEMU
controller of the proposed density compute driver. It runs after QEMU
finishes saving and exits, before the driver publishes the checkpoint.
It does not run inside QEMU, Kata-agent or the workload. No OpenShell driver
has been changed. A supported QEMU export interface could replace this
converter; that remains a product design decision.

## Setup and checks

Both runs used the same scratch QEMU executable, firmware, kernel, guest
image, OCI application and runtime container on virtlab2400. QEMU runs the
RHEL q35 machine with one vCPU, 1536 MiB RAM, one NIC, no balloon, and guest
disk flushes enabled. The application holds 1024 MiB. Rust kata-agent is
called directly; no Kata shim or OpenShell integration is involved.

The scratch binary is the same one now installed on the host. The full
workload uses its extracted copy with matching RHEL libraries inside our
test container. SHA256:

```text
1e8d5a3e4c0fcea75ac2ecd9076889cc58582f9cd11484673fe362d23ec47792
```

Both warm runs passed:

- Save, source-process termination, and restore into new processes.
- Container remains frozen while clock and random-state repair run.
- Different copies can change memory and disk without changing each other.
- A second checkpoint captures private changes before the saving VM reads
  all application RAM.
- The next restore verifies changed bytes, a cleared MiB, and all 1 GiB.
- The original snapshot still restores its original data.
- Device, cache, CPU-throttling and resource-record checks pass.

The installed binary also passed a separate paused 64 MiB save/split/load
test without a guest OS. This compared all exported RAM bytes and read a
known page through the restored VM's QMP interface.

## Warm pair

| Measurement, seconds | Temporary VM, `ds02` | Offline split, `ds01` |
|---|---:|---:|
| First complete checkpoint | 4.577 | 4.205 |
| First restore to checked reply | 0.621 | 0.643 |
| Second complete checkpoint | 8.455 | 7.466 |
| Restore second checkpoint to checked reply | 0.581 | 0.596 |

The changed path only applies to the second checkpoint. Differences in the
first checkpoint and initial restore are run variation. Host idle was about
94.8% in both runs. The reference clone reads the original RAM before the
second save on both paths, warming its file cache.

| Work within the second checkpoint, seconds | Temporary VM | Offline split |
|---|---:|---:|
| Full migration save | 1.710 | 1.649 |
| Load RAM into temporary VM | 1.247 | None |
| Split the saved file | None | 0.950 |
| Disk copies, total | 0.566 | 0.300 |
| Final file sync | 1.453 | 1.437 |
| Integrity sealing | 2.657 | 2.684 |

The complete timer also includes freezing, stopping, process teardown and
publication. The old path has extra process start/configuration, another
device-state save and temporary-process teardown. The new path still reads
and writes a full RAM generation. It is not an incremental RAM snapshot.

Integrity sealing alone still costs about 2.7 seconds. This change cannot
make the complete durable checkpoint sub-second. No new Firecracker or CH
comparison was run in this pair, and it establishes no capacity result.

## Cold-entry check

The additional split run `ds03` passed the same lifecycle after evicting
and checking snapshot file pages before each restore. The first checked
reply took 1.483 seconds; the second-generation restore took 1.620 seconds.
The second complete checkpoint took 8.343 seconds. The reference clone
still reads the base RAM before that save, so this is not a fully cold
checkpoint test. There is no new cold-entry conversion control here.
Host idle was 94.2%; cache and resource validation passed.

## Reproduce and inspect

`run-rhel-mapped-scratch.sh ROOT SERIES warm split` selects the new path;
the final argument `conversion` selects the old path. Run through the same
private mount namespace and runtime container as the existing experiment.
Each series name must be new. `cold-entry` evicts and checks snapshot file
pages before restore; it does not clear the host's global cache.

Records and the validated summary are under
`tools/qemu-prototype/results/direct-split-20261201/`. The `.tar.gz` files
have verified SHA256 sidecars. The small probe archive preserves real
migration files and exact runner source. Successful full workloads remove
their disposable snapshot filesystem image after recording results.

Reflink was tested separately. [XFS supports it; the snapshot ext4 filesystem
does not](REFLINK.md). This experiment changes neither
filesystem nor the integrity rules.
