# Packaged RHEL QEMU: q35 lifecycle smoke test

27 November 2026. Two successful Linux amd64 KVM lifecycles, one warm and
one cold-entry. These are individual pilots, not p95 or a capacity test.

The installed RHEL QEMU passed lazy restore, independent copies and a second
checkpoint without applying our experimental QEMU patch. Keep q35 as the
next product candidate. These results do not require adding microvm to RHEL
before continuing the prototype.

## What changed

We used `qemu-kvm-core-10.1.0-17.el9_8.5.x86_64`, its
`pc-q35-rhel9.8.0` machine, and `seabios-bin-1.16.3-5.el9.noarch` firmware.
The binary, firmware and required shared libraries were copied from the
host into the private experiment directory. The RHEL ELF loader, which
starts the executable and loads its libraries, ran QEMU inside the existing
Debian test container. No host package was installed or modified.

RPM verification passed with modification-time checks disabled. The host's
RPM files have changed timestamps; their content and other checked metadata
matched. The archive records package versions and SHA256 hashes. The QEMU
binary hash is
`e346fe47b4ec22d6bdcb8e4d65e6ab02c95c876f1121a20c6349f59b3fe6ea55`.

The guest kernel, image, container disk and probe hashes match the earlier
upstream q35 and microvm pilots. Each VM has one vCPU, 1536 MiB RAM, one NIC,
no balloon, and guest disk flushes enabled. The OCI application holds
1024 MiB of known nonzero data. The Rust kata-agent is called directly.
There is no Kata shim, libvirt, OpenShell or Agent Sandbox controller in the
measured path. The test checks NIC presence, not network traffic.

QEMU uses shared file-backed RAM in the first VM. A restored VM privately
maps the saved RAM file with `share=off,readonly=on,rom=off,prealloc=off`.
Linux loads pages when accessed. Guest writes stay private. CPU/device state
is saved separately with `x-ignore-shared=true`. No userfaultfd pager or
background RAM scan is used.

## Results

| Run | Cache | First checked reply, s | Process PSS at 30 s, MiB | First complete save, s | Second complete save, s |
|---|---|---:|---:|---:|---:|
| rhw01 | Warm | 0.655 | 93.527 | 4.120 | 8.703 |
| rhc01 | Cold entry | 1.437 | 93.590 | 4.535 | 9.319 |

First reply includes private disk copying, a new QEMU process, VM-state
loading, agent reconnection, clock/entropy repair, continuing the application
and checking 64 KiB of its data. It excludes the later 30-second observation.
Cold entry means the named snapshot files were evicted and checked. The
outer loop-filesystem backing file can remain cached, so this is not fully
cold storage.

For context, the earlier upstream q35 pilots replied in 0.599/1.562 seconds
warm/cold, at about 80 MiB PSS. Fresh microvm controls gave 0.570/1.392 seconds
at about 77 MiB. Earlier Firecracker File controls gave 0.575/1.460 seconds
at about 63 MiB. These were separate runs. The RHEL build, libraries, machine
version and firmware differ, so the roughly 14 MiB increase over upstream
q35 cannot be assigned to one change. Do not rank backends from these pilots.

PSS divides shared resident pages among processes that map them. It is not
total worker memory. The test container retained about 4390 MiB warm and
2965 MiB cold at 30 seconds, mostly file cache. Its two-generation lifecycle
peaked at 9.12/9.06 GiB. Capacity remains unmeasured. Host idle time was
82.1/85.2%; resource checks found no quota throttling, memory-limit, OOM or
swap events.

## What passed

Both runs ended the source QEMU before publishing the checkpoint. A new
process restored it and kept the container paused while the agent repaired
time and entropy. Two restored copies changed their memory and disks
independently.

The next checkpoint saved private writes to 2 MiB, including 1 MiB cleared
to zero, before that VM read all original application RAM. A new process
restored that second checkpoint and verified the full 1 GiB, including
untouched pages. The original checkpoint remained unchanged.

All ten restored copies across the two lifecycles completed their first
`GetGuestDetails` RPC in one attempt. Warm RPC calls took 7.6 to 9.0 ms;
cold-run calls took 5.8 to 76.1 ms, excluding connection setup. The earlier
two-second timeout did not recur. This sample does not prove that the reset
race is absent from the packaged QEMU or from every restore path.

The second save still uses our temporary paused QEMU to turn a full migration
stream into a new flat RAM file. Its extra conversion remains. Integrity
sealing took about 2.6 seconds per save. Passing this test does not establish
a sub-second durable checkpoint.

All test VM processes, containers and loop mounts were removed. Raw logs,
command lines, measurements, package runtime and firmware were copied to
the laptop. Saved VM RAM and disposable workload disks are excluded from
the archive. The original shared guest fixture is retained in the earlier
file-mapping backup.

## This did not test the newer Fast Snapshot Load code

The tested RPM does not contain Aadeshveer Singh's Fast Snapshot Load
series, merged upstream on 28 August 2026. Its matching dist-git revision
`922f8ef68646` is from 17 July. The exact package's source and binary still
reject combining `mapped-ram` with `postcopy-ram`, which that series enables.
No such backport was found in the inspected local RHEL 9.4–9.9 or 10.0–10.3
refs. The tested upstream build contains the series, but its file-mapping
pilots also used the older VM-template mechanism.

Fast Snapshot Load uses userfaultfd to load a QEMU migration snapshot on
access, plus a background thread that eventually reads the rest of RAM.
The private file mapping used here lets Linux load a separate flat RAM file
on access. It has no QEMU background RAM loader. The two methods solve
different snapshot-format and restore requirements.

For this block-disk density path, do not prioritize that backport before
fixing the second-save conversion and testing capacity. Planned multifd
support could improve parallel RAM I/O in Fast Snapshot Load. Planned
vhost-user support could allow external devices such as virtiofsd. Neither
adds a demonstrated gain for our current device set. VM templating has its
own vhost-user restriction because another process cannot see private guest
writes. Adding vhost-user to Fast Snapshot Load would not remove that
restriction from this file-mapping design.

Source discussion: [Fast Snapshot Load v5](https://www.mail-archive.com/qemu-devel@nongnu.org/msg1216201.html).
Local source/binary evidence is retained under
`tools/qemu-prototype/research/rhel-q35-20261127/`.

## Product implication and next test

Existing RHEL q35 is a credible starting point for the density prototype.
A supported lifecycle still needs agreement on the control interface,
snapshot compatibility, security, storage and failure cleanup.
`x-ignore-shared` remains experimental. Direct QEMU commands in this test
are not evidence of a supported RHEL product interface. RHEL 10 was reviewed
in source but was not executed here.

Next measure a Firecracker second Full save after the same private writes
and zeroing. Then test removing QEMU's temporary-VM conversion while keeping
the same data and durability checks. Follow with concurrent restores,
whole-worker memory accounting and a real OpenShell agent action.

## Reproduce and inspect

Use `prepare-rhel-file-mapping.sh` once to copy the installed runtime, then
`run-rhel-file-mapping.sh` in a private mount namespace for each cache case.
The scripts check assets and reject another running test VM or build. They
use a separate fs-verity filesystem and remove it after success. Exact
scripts and commands are retained with the raw records.

The analysis command is:

```sh
python3 -B tools/qemu-prototype/summarize_rhel_file_mapping.py \
  tools/qemu-prototype/results/rhel-q35-20261127/rhw01/run \
  tools/qemu-prototype/results/rhel-q35-20261127/rhc01/run \
  --output checked-rhel-q35.json
```

Raw records: `tools/qemu-prototype/results/rhel-q35-20261127/`.
The curated numeric export is `data/rhel-q35.json` in the private study.
No community communication or upload occurred during this experiment.
