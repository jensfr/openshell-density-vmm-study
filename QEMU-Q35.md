# QEMU q35 and microvm: file-mapping smoke test

Follow-up: the [packaged RHEL 9.8 q35 test](RHEL-Q35-RESULTS.md) also passed
both lifecycles. The upstream-only results below remain a separate experiment.

27 November 2026. Four real KVM lifecycles passed, one warm and one cold-entry
run for each machine. Q35 booted the same guest, restored saved state through
private RAM mappings, preserved separate copy writes, and saved and restored
a second generation. The smoke test found no large latency or process-memory
increase. It does not establish statistical equivalence or worker capacity.

The follow-up packaged RHEL q35 test above also passed. Continue with q35
before making microvm support a product requirement. This experiment used the same private upstream QEMU binary
for both machines. It did not test a RHEL RPM or downstream machine type.

## Results

| Snapshot files | Machine | First response, s | Process RAM after 30 s, MiB | First complete save, s | Second complete save, s |
|---|---|---:|---:|---:|---:|
| Warm | microvm | 0.570 | 77.2 | 4.558 | 8.504 |
| Warm | q35 | 0.599 | 79.9 | 4.211 | 8.696 |
| Cold entry | microvm | 1.392 | 77.1 | 4.405 | 9.218 |
| Cold entry | q35 | 1.562 | 80.0 | 4.517 | 9.334 |

Each row is one run, not p95. First response includes the private disk copy,
new process, state load, agent reconnection, clock/entropy repair, container
resume and a checked 64 KiB application response. The later 30-second memory
observation is excluded. Complete save includes source teardown, disk capture,
file sync, integrity sealing and publication. Both machines use the same
temporary-QEMU conversion for their second checkpoint.

Q35's warm response was 29 ms later. Its cold-entry response was 170 ms
later, but 121 ms of that difference occurred in the disk copy before QEMU
started. These observations do not isolate a fixed machine overhead.
Q35's separate CPU/device state file was about 522 KiB, versus 59 KiB for
microvm. Both also use a 1.5 GiB logical RAM file and a 512 MiB writable disk.

The later growing-prefix read sequences took 4.589/5.109 seconds for q35
warm/cold, versus 4.560/5.340 for microvm. Each sequence hashes 2,752 MiB
through overlapping prefixes; it is not a restore timer. All hashes matched.

## What changed

Both machines used the same QEMU binary, guest kernel, Rust kata-agent,
OCI disk fixture and test program. Each had one virtual CPU, 1.5 GiB RAM,
one NIC, block disks, vsock, RNG and a console. No balloon, GPU, VFIO or
virtiofsd was attached. Guest disk flushes stayed enabled. The test called
kata-agent directly, without the Kata shim or OpenShell.

| Configuration | microvm | q35 |
|---|---|---|
| Machine | `microvm` | `pc-q35-11.1` |
| Firmware | qboot | SeaBIOS `bios-256k.bin`, `pvh.bin`, `kvmvapic.bin` |
| Virtio transport | MMIO | PCI |
| Platform | ACPI and PCIe disabled | Q35/ICH9 and ACPI present |
| Optional devices | Minimal test profile | USB, SATA, SMBus, HPET, i8042 and VMport disabled |

Q35 firmware came from the same QEMU source tree. The network option ROM
was disabled. The existing guest kernel booted with PCI devices, and Kata
mounted the same `/dev/vdb` container disk. No guest or probe rebuild was
needed. This is a minimized q35 configuration, not every default q35 device.

The binary already contained both machines, so no build ran alongside the
tests. It still contains the experimental vsock reset gate. The RAM-loading
path uses existing QEMU VM templates and Linux file paging, without a new
RAM loader patch or external pager.

The full lifecycle checked source-process exit, restored private mappings,
independent RAM/disk writes in two copies, nonzero-to-zero changes, another
checkpoint before the application read all its original RAM, a second
file-mapped restore and an unchanged original checkpoint.

## Memory and comparison limits

Process RAM is PSS, which divides resident shared pages among mappings.
Q35 used about 3 MiB more than microvm in these runs. That does not establish
the per-sandbox cost at scale. The runner retained 4,383 to 4,386 MiB of memory
warm and 2,947 to 2,959 MiB cold-entry, mostly file cache. The two-generation
checkpoint test peaked near 9.1 GiB for both machines.

Warm/cold controls apply to the named snapshot files. The loop filesystem's
backing file can remain cached. No global cache setting changed. Network
traffic, sparse/random application reads and concurrent VM capacity remain
untested here. Host CPU idle was 84.6% to 86.3%, with no memory-limit event,
OOM kill, swap or CPU-quota throttling. All four test processes, containers
and loop mounts were removed.

The order was microvm warm, q35 warm, q35 cold-entry, microvm cold-entry.
The earlier Firecracker pilot used the same guest fixture but did not run
in this rotation. Keep those results separate from this machine comparison.

## What this changes

The [RHEL review](RHEL-QEMU.md) found the memory mechanism in
RHEL 9.4+ and RHEL 10, while microvm and qboot are absent from the x86 RPM.
This smoke test gives us a reason to try its existing q35 configuration
before requesting another supported machine profile. The actual RHEL binary,
firmware, device settings and downstream machine still need a lifecycle test.

Ask the RHEL team for a supported suspend/resume lifecycle and interface,
snapshot compatibility, vsock correctness and efficient repeated saves.
Keep microvm packaging as a conditional request if broader measurements
show enough benefit. No team contact has occurred.

The [next-save experiment](NEXT-CHECKPOINT.md) still starts
with a matched Firecracker second Full save. Q35 does not remove our
temporary-VM conversion or the roughly 2.6-second integrity-sealing cost.

## Evidence

[The data](data/q35-file-mapping.json) contains the four checked runs, phase
and request timings, memory/cache samples, asset hashes and raw-archive
checksums. From this report repository, run:

```sh
python3 data/check_q35_file_mapping.py
```

The private source report contains the prepared-host commands and raw-data
validation commands. The laptop backup retains the exact runner, firmware,
commands and logs. The earlier file-mapping backup retains the identical
QEMU binary and guest fixtures. Saved guest RAM and disposable workload disks
are excluded. No RHEL source or packaging checkout changed.

A preflight machine-list query exited with status 139 under Podman's
standard security settings. It passed with the existing test container
settings. The cause was not investigated; the four measured VM lifecycles
all passed. This is not a production security qualification.
