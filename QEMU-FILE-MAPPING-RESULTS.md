# QEMU file-mapped restore: lifecycle and timing pilot

27 November 2026. Private experiment for the proposed OpenShell density worker.

QEMU's existing VM-template feature passed the warm and cold-entry tests.
It restored saved RAM through a private file mapping, kept unused pages out
of the QEMU process, and saved and restored changed state again. No new RAM
loader patch was needed. The binary still contains our experimental vsock
reset-order patch, which repairs the host-to-guest connection after restore.

First responses and later memory reads were close to Firecracker File in
these four pilots. Repeated checkpointing is the main cost left in this
path: our second save took 8.43 seconds warm and 9.01 seconds cold-entry.
This proves a working lifecycle, not sub-second suspend or worker capacity.

## What ran

Real KVM VMs ran on one Linux amd64 host. Each had one virtual CPU, 1.5 GiB
of RAM, one network card, no balloon device, and guest disk flushes enabled.
An OCI container held 1 GiB of nonzero application data. QEMU and Firecracker
used the same guest kernel, Rust kata-agent, writable container-disk fixture
and test program. The host called kata-agent directly. No Kata shim,
OpenShell request or Agent Sandbox controller participated.

QEMU used `microvm` and qboot. Its devices included block disks, vsock,
console and RNG. The test checked that the network card existed, but sent
no network traffic. It used no virtiofsd, vhost-user device or external pager.
Firecracker used its existing File restore path without code changes.

The source QEMU stored guest RAM in a shared writable file. At checkpoint,
we paused the container, stopped the VM, and saved CPU/device state with
`x-ignore-shared=true`. We ended the source process, captured the writable
disk, flushed and sealed the files with fs-verity, then published them.
Fs-verity prevents later writes and checks file contents as Linux reads them.

A new QEMU mapped the sealed RAM file with:

```text
memory-backend-file,id=ram,size=1536M,mem-path=RAM_FILE,
prealloc=off,share=off,readonly=on,rom=off
```

This gives the VM writable private memory backed by a read-only file.
Linux loads pages on access and can read neighboring pages ahead. Guest
writes create private copies. They cannot change the saved file.
QEMU loaded the separate CPU/device state, ran kata-agent while the container
stayed paused, repaired the clock and random-number state, then continued
the container. Incoming migration was complete before the idle observations.
There was no QEMU background scan loading the remaining saved RAM.

## Pilot results

One successful run per backend and cache condition. These are individual
measurements, not medians or p95 values.

| Snapshot files | Hypervisor | First response, s | First memory-read sequence, s | Repeat sequence, s | Process RAM after 30 s, MiB |
|---|---|---:|---:|---:|---:|
| Warm | QEMU file mapping | 0.558 | 4.552 | 3.625 | 77.4 |
| Warm | Firecracker File | 0.575 | 4.245 | 3.292 | 63.3 |
| Cold entry | QEMU file mapping | 1.569 | 5.425 | 3.619 | 78.1 |
| Cold entry | Firecracker File | 1.460 | 4.876 | 3.280 | 63.4 |

The first-response timer starts before copying the private writable disk and
launching the new hypervisor. It ends after agent reconnection, clock/entropy
repair, container resume and a checked 64 KiB application response. It does
not include the following 30-second observation window.

After that window, the application hashes prefixes of 64, 128, 256, 512, 768
and 1,024 MiB, each twice. Each sequence therefore hashes 2,752 MiB because
the larger requests repeat earlier bytes. The table sums the first request
at each size separately from its immediate repeat. These columns are not
restore times or single 1 GiB scans. All hashes matched the original data.

Our earlier UFFD experiment took 21.9 to 23.8 seconds for this request
pattern. It served missing pages through QEMU's handler one page at a time.
File mapping avoids that path. The older runs used a different probe build,
so they provide diagnostic context; the four rows above are the direct
comparison using the same assets.

Warm means the snapshot files were cached before restore. Cold entry means
we evicted and checked those named files. The loop-backed filesystem can
still cache its backing file, so this is not a fully cold storage test.
We made no global cache or host-kernel setting changes.

## Repeated checkpoints and separate copies

Both QEMU runs also passed these checks:

1. Start two VMs from the same snapshot. Change their RAM and disks
   independently. Check that one VM's writes do not change the other.
2. Change 2 MiB of the candidate VM's RAM, including clearing 1 MiB to zero.
   Save it again before the application reads the remaining original RAM.
3. Restore that second checkpoint through another private file mapping.
   Check the cleared pages and the full 1 GiB, including private writes and
   previously unread bytes.
4. Restore the original checkpoint again and check that it is unchanged.

The second checkpoint must capture private writes. Saving only CPU/device
state and reusing the original RAM file would lose them. We used existing
QEMU commands to prove a complete path: save a full RAM migration stream,
end that VM, then load the stream into a temporary paused QEMU with a fresh
shared RAM file. Save matching CPU/device state, end the temporary QEMU,
and seal the new files. The temporary VM never runs guest instructions.

| Cache label | QEMU first save, s | QEMU second save, s | Firecracker first Full save, s |
|---|---:|---:|---:|
| Warm | 4.395 | 8.426 | 5.751 |
| Cold entry | 4.388 | 9.013 | 5.896 |

These timers include stopping the workload, state capture, source teardown,
disk copies, flushing, integrity sealing and publication. QEMU's second save
also includes the temporary process and full conversion. Full-stream save
took 1.54/2.14 seconds and loading it into that process took 1.77/1.73 seconds.
Sealing the resulting files added 2.65/2.60 seconds. Second-generation first
responses were 0.560 seconds warm and 1.438 seconds cold-entry.

The cache label controls restore preparation. It does not mean the first
save started from cold storage. Shared-source RAM can be written back before
the checkpoint timer starts. QEMU's shorter first-save time therefore does
not prove lower total storage cost. The Firecracker control only measured
the first Full save here; it did not repeat the second-save test or use Diff.

## Memory cost and limits

Process RAM is PSS, which divides shared resident pages among their mappings.
It is not the memory cost of the whole worker. The cold-entry QEMU RAM file
had 168 MiB cached after 30 seconds; Firecracker's had 160 MiB. Both were
below the 1,536 MiB file size, but above process PSS. Linux read-ahead and
cached pages can cost RAM without remaining mapped in the VM process.

| Snapshot files | Hypervisor | Runner memory after 30 s, MiB | File cache within that count, MiB |
|---|---|---:|---:|
| Warm | QEMU | 4,383 | 4,278 |
| Warm | Firecracker | 5,271 | 5,152 |
| Cold entry | QEMU | 2,942 | 2,894 |
| Cold entry | Firecracker | 3,811 | 3,760 |

These counts include files retained from setup and checkpointing, private
disks, and the loop filesystem's two cache layers. Do not add PSS to them or
use them to rank sandbox capacity. The complete QEMU lifecycle peaked near
9.1 GiB while holding two checkpoint generations and doing the full
conversion. Firecracker's shorter control peaked at 4.7 to 5.2 GiB; the
sequences differ, so those peaks are not a matched capacity comparison.

Host CPU idle was 82.7% to 86.6%. No memory-limit event, OOM kill, swap or
CPU-quota throttling occurred. Tests ran sequentially without another test
VM or build. All test containers, VM processes and test loop mounts exited.

This is amd64, one host and a synthetic workload. Random and sparse memory
accesses, real agent actions, concurrent capacity, cross-node restore,
security, file errors and crash recovery remain untested in this path.
Private file-backed RAM also constrains vhost-user and memory-discard
features; see the [source review](QEMU-FILE-MAPPING.md).

## Failures retained and next work

The first setup attempt failed before VM execution because the runner
resolved a relative path after changing directories. The first VM pilot
then passed initial restore and clone checks but failed the second
checkpoint conversion: the temporary destination had `x-ignore-shared=true`
while loading a full RAM stream. QEMU rejected the unexpected RAM blocks.
Setting it to false for the full save/load and back to true for the separate
device-state save fixed the runner. That failed lifecycle remains in the
records and is excluded from the table. Neither fix changed QEMU.

Continue with file mapping as the QEMU density prototype. The next work is
to produce the next flat RAM file without a full temporary-QEMU conversion,
while preserving private writes, zero pages and unread data. Measure the
complete save cost, including sealing. Saving only changed RAM is separate
work; this path does not add Firecracker-style Diff snapshots.

Before a backend decision, test sparse/random reads and concurrent restores
with whole-worker accounting on storage without the extra loop cache layer.
Then run repeated matched latency tests. Keep the experimental vsock patch
and lifecycle failure tests in the qualification plan.

## Data and reproduction

QEMU 11.1.91, source base `a7ae6d28cc50d93ca12fdc82f5cbbaeee04285b4`,
with the private vsock reset gate. Binary SHA-256:
`4063b57d8c82d8feb13f50df084302c92b922b3fe4746ce0ec1bafb9ac660f7b`.
Firecracker v1.18.0. Host kernel: `5.14.0-687.55.1.el9_8.x86_64`.
All guest and hypervisor asset hashes are in [the data](data/file-mapping.json).

From this report repository, check the exported measurements and print the table:

```sh
python3 data/check_file_mapping.py
```

The private laptop backup retains the exact runners, commands, guest logs,
probe source, binaries, original test-image fixture and checksums. It includes
the failed setup and lifecycle attempts. Saved VM RAM and disposable workload
disks are excluded. This repository exports measurements and asset hashes,
without raw guest replies or logs. The source experiment report contains the
prepared-host commands and the raw-data validation command.
