# Where QEMU demand loading spends time

27 November 2026. Private QEMU experiment for the proposed OpenShell density
worker. Firecracker remains the reference; this experiment changes no
Firecracker code.

QEMU can leave unused RAM unloaded with our private deferred-loading patch,
but accessing that RAM later is expensive. Six diagnostic and control runs
kept about 48 MiB of QEMU process RAM after 30 seconds. Their first passes
through the saved application data took 21.9 to 23.8 seconds. Repeating the
same reads after those pages had loaded took 3.70 to 3.87 seconds.

The counters identify about 263,000 separate 4 KiB page loads. A page is a
small unit of memory. In this QEMU path, an access to a missing page asks a
separate QEMU thread to read it from the snapshot and supply it to the guest
through Linux userfaultfd. The guest can then continue that access.

## What we measured

Each real KVM VM had one vCPU, 1.5 GiB of RAM, one NIC, no balloon and an OCI
container holding 1 GiB of nonzero data. The host called the Rust kata-agent
directly. There was no Kata shim or OpenShell request.

Each run saved a complete checkpoint, ended the source QEMU process, started
a new process from the saved state, checked a small response and observed
memory for 30 seconds. It then asked the application to hash the first 64,
128, 256, 512, 768 and 1,024 MiB. Each request ran twice in succession.
Every hash matched its reference from before the save. The final request
checked the original full 1 GiB. Both VM processes were removed afterward.

The first-read column sums one request at each size. The repeat column sums
the second request at each size. Each column therefore hashes 2,752 MiB,
because larger prefixes read earlier bytes again. Only the first reads need
to load the previously untouched application pages. These totals are not a
single 1 GiB scan, a restore timer, or a p95 result.

| Snapshot files | QEMU binary and counters | First reads, s | Repeat reads, s | Process RAM after 30 s, MiB |
|---|---|---:|---:|---:|
| Warm | Diagnostic binary, counters off | 22.745 | 3.866 | 48.60 |
| Warm | Diagnostic binary, counters on | 23.192 | 3.820 | 48.50 |
| Warm | Previous deferred-loading binary | 21.929 | 3.702 | 48.13 |
| Cold entry | Diagnostic binary, counters on | 23.834 | 3.737 | 48.73 |
| Cold entry | Diagnostic binary, counters off | 22.525 | 3.781 | 48.58 |
| Cold entry | Previous deferred-loading binary | 23.509 | 3.763 | 48.18 |

One run per row. Warm means the snapshot files were in the host file cache.
Cold entry means those file pages were evicted and checked before restore;
subsequent accesses can refill the cache. The whole host cache was not
emptied. Process RAM here is PSS, which divides shared resident pages among
the processes that map them. It excludes other worker and file-cache costs.
The cold instrumented run had 54.6 MiB of its VM-state file cached before
the first large read, then 130.1 MiB after reading 64 MiB. The warm control
deliberately cached the entire file. Neither is a whole-worker memory count.
The loop filesystem's backing file can also retain cached data. At the
30-second sample, the cold instrumented runner still had 1,650 MiB charged,
including 1,597 MiB of file cache. The 54.6 MiB observation covers the inner
VM-state file only. This is not a fully cold storage test or proof of a
48 MiB worker footprint.

All six runs passed. Host CPU idle was 85.1% to 86.3%. No memory-limit event,
OOM kill, swap or CPU-quota throttling occurred. Runner memory peaks were
3.62 to 5.80 GiB, including disk and snapshot caches in the loop-backed test
filesystem. These are single-VM tests, not a capacity result.

## What the counters show

The diagnostic patch counts and times page reads and userfaultfd copies
inside QEMU. It writes no per-page log. The original-binary controls and the
same diagnostic binary with counters disabled also show the slow first
reads. One observation per setup is not enough to estimate the counters'
exact overhead.

| Work during first reads | Warm | Cold entry |
|---|---:|---:|
| Reads from the snapshot | 262,797 | 262,802 |
| Bytes per read | 4,096 | 4,096 |
| Time inside the file-read calls, s | 0.773 | 1.111 |
| Time inside userfaultfd copy/zero calls, s | 1.978 | 1.966 |
| Whole measured page-handler section, s | 3.178 | 3.501 |
| Application request times, s | 23.192 | 23.834 |

The handler time already includes reads and copies. Do not add those three
rows. The copy calls also wake blocked accesses; that time does not isolate
memory copying from kernel wakeup work. Counter intervals include a small
amount of setup around each request.

The QEMU fault thread used 5.30 seconds of CPU in the warm first reads,
including work outside the timed handler section. Its voluntary context
switch count grew by 262,699, close to one per loaded page. A context switch
moves execution from one thread to another. The vCPU thread used 13.83
seconds of CPU, versus 3.28 seconds during repeats, and accumulated 1.99
seconds waiting for a host CPU. Cold results showed the same pattern.

These thread times can overlap. They are not pieces that add up to the
application's elapsed time. The remaining time cannot all be called disk
wait or scheduler wait. CPU profiling is a separate diagnostic below.

## What perf added

We installed Debian's `linux-perf` 6.12.118-1 in a private container derived
from the existing test image. The host kernel remained
`5.14.0-687.55.1.el9_8.x86_64`. No host package or tracing setting changed.
Two separate warm/cold runs recorded the QEMU process with `cpu-clock` at
199 Hz and user-space stack capture. Both passed the same application-data
checks. The recordings contain 5,410 and 5,530 samples, with zero reported
lost samples. Reports select the recorded intervals of individual requests.

Both profiles show these host-side paths:

- The QEMU fault thread reads pages, calls `userfaultfd_copy`, then returns
  to polling for the next missing page.
- The KVM vCPU path handles faults and enters `kvm_vcpu_halt`. Its sampled
  stacks include checking whether the vCPU can run again and reading the
  clock, as well as entering the guest.
- Kernel locking, wakeup and scheduling functions appear around those calls.

This supports reducing the repeated page-fault cycles. It does not identify
one function responsible for the whole elapsed time. CPU samples show where
threads run; they do not measure time while a thread is asleep. The recorded
configuration excludes guest execution, so these profiles do not explain
work inside the guest kernel or application. Some library frames lack names.

The profiled first-read sequences took 25.374 seconds warm and 26.114 seconds
cold. They stay outside the six-run control table. Keep profiling separate
when measuring any later optimization.

The first profiling attempt stopped on a test-script error: perf's control
reply included a trailing zero byte that the script did not accept. A small
protocol check reproduced the reply and the expected SIGINT exit. The
corrected script passed both VM runs. The failed attempt and its exact
runner remain in the backup.

## Next QEMU change to test

The later [source and mailing-list review](QEMU-FILE-MAPPING.md)
changes the order: test QEMU's existing private file-mapping path first.
It lets Linux load snapshot pages without QEMU's UFFD read/copy loop.
The later [file-mapping pilots](QEMU-FILE-MAPPING-RESULTS.md) passed private
writes, another checkpoint and repeated file-mapped restore. Their matched
Firecracker controls are separate from this profiling experiment.

Keep this UFFD experiment as a fallback: test bounded loading of neighboring
pages when accesses are sequential, starting with 16 KiB and 64 KiB windows.
Reuse QEMU's existing page-claim bitmap so a loader cannot overwrite a page the guest has already changed.
Keep each window inside its RAM block and preserve cancellation and the
next-checkpoint drain.

Compare first response, later reads, number of faults, process RAM, whole
runner memory and file-cache residency. Include sparse and random accesses:
loading extra pages can harm density when those pages are never used. Keep
background loading disabled and cap each read-ahead window. A faster scan
only counts as progress if its added memory cost is acceptable.

The measurements support reducing the number of separate page-fault cycles.
They do not yet prove that either window is faster, or that QEMU has reached
Firecracker's demand-loading cost. Firecracker File relies on Linux's file
mapping; it does not use the Python pager from our separate Uffd experiment.

## Reproduction and evidence

The exact six-run source is saved as `runner-v1` in the local evidence
archive. The main files are
`tools/qemu-prototype/profile_demand_load.py`,
`tools/qemu-prototype/run-demand-profile.sh`,
`tools/qemu-prototype/summarize_demand_profile.py` and
`tools/qemu-prototype/patches/profile-fast-load.patch`.
The [diagnostic patch](qemu-demand-profile.patch) applies after the
private deferred-loading patch. The [exported data](data/qemu-demand-profile.json)
contains the six controls; [CPU-profile metadata](data/qemu-demand-perf.json)
keeps the separate perf runs outside that table.

QEMU base: `a7ae6d28cc50d93ca12fdc82f5cbbaeee04285b4`.
Diagnostic binary SHA-256:
`74828a9c9ad9215eef306f69327d21f35edda84e58a6e8d1c5add80a71bc5fd7`.
The guest, probe, disks and both QEMU hashes are in the exported data.
The first build attempt used a patch against the wrong base. It failed
before compilation; its log is retained and contributes no timings.

Local records: `tools/qemu-prototype/results/demand-profile-20261127/`.
The `dp01-records.tar.gz` archive contains commands, replies, guest logs,
counters, exact runners, the diagnostic binary and build records. Its
SHA-256 is
`af659287d5dace40206bbeca32b42252546a176be8fbbce43e4049371434957d`.
VM memory and disposable disk copies are omitted.

The separate CPU-profile archive is `dpf02-records.tar.gz`, SHA-256
`62aa604fd574f0b93f519658033f721f8a8c615feedf698d04bcb01d11aae382`.
It retains both `perf.data` files, kernel symbols, resolved reports, the
profiler installation record and the exact runner and analysis sources.
These raw stack records stay in the private laptop backup.
