# Mapped RAM: the Bad address failure

1 December 2026. Five small KVM save/load cases. These checks do not boot an
application or measure workload performance.

The installed RHEL QEMU has two bugs when `mapped-ram` and
`x-ignore-shared` are enabled together. Both already have upstream fixes.
Our existing upstream build passes the save/load checks for both cases.
The installed RHEL binary has not been patched or replaced.

## Failure and cause

The recovered `mram18` log says:

```text
Failed to write bitmap to file: Unable to write to file: Bad address
```

A bitmap records which RAM pages are present in the snapshot. With
`x-ignore-shared`, QEMU leaves shared file-backed RAM outside the migration
snapshot. The caller must preserve that RAM file separately. The affected
code skips allocating its bitmap, then tries to write that missing bitmap.
The host reports an invalid buffer address. This is not evidence that a
guest used a bad physical RAM address.

The related reader bug affects the same flags even with anonymous RAM,
which is ordinary RAM without a named backing file. The writer adds an
eight-byte address field. The reader skips consuming that field before
parsing the mapped-RAM header, shifting the later reads. Our control saved
successfully but failed to reload with:

```text
Error reading ramblock pc.ram pages, region has bad alignment
```

## Existing fixes

Apply these together, in this order, when preparing a RHEL backport:

1. `b043f6df273fd276317e39ce58188a84c7bf8ebb`,
   `migration: fix parsing snapshots with x-ignore-shared flag`.
2. `0b510b51b6340c5c3caead653195711a2a798e96`,
   `migration: Fix writing mapped_ram + ignore_shared snapshots`.

Pawel Zmarzly authored both fixes. Their commit messages describe the two
observed failures. The writer fix skips ignored RAM blocks and marks their
header offsets as zero. The reader fix consumes the extra address field
before selecting the mapped-RAM parser. Both are present in our upstream
source base `a7ae6d28cc50d93ca12fdc82f5cbbaeee04285b4`.

These fixes are separate from Aadeshveer Singh's Fast Snapshot Load work.
No new QEMU patch was written for this diagnosis.

The public bug records are the patch discussions on qemu-devel:

- [Reader failure and fix](https://lore.kernel.org/r/20251126121233.542473-1-pzmarzly0@gmail.com).
- [Writer failure and fix](https://lore.kernel.org/r/20251126154734.940066-1-pzmarzly0@gmail.com).

The commits link those discussions. No separate issue-tracker or Red Hat
bug number was established by this investigation. No new report was filed.

## Checks performed

Each case starts a fresh, paused q35 KVM VM with 64 MiB of RAM. No guest
instructions run. A completed save is loaded in another fresh paused
process after the source ends.

| Binary | RAM | Ignore shared | Save | Reload |
|---|---|---|---|---|
| RHEL 10.1.0-17.el9_8.5 | Shared file | On | Bad address | No usable save |
| Same RHEL binary | Shared file | Off | Passed | Passed |
| Same RHEL binary | Anonymous | On | Passed | Bad alignment |
| Existing upstream 11.1.91 build | Shared file | On | Passed | Passed |
| Same upstream build | Anonymous | On | Passed | Passed |

The RHEL executable hash matches the prior lifecycle tests. The upstream
executable is our existing build with the experimental vsock reset patch;
it also contains the two older migration fixes. Comparing these different
versions confirms that the upstream build handles the reproducer. It is
not an isolated test of a two-patch RHEL backport.

The old benchmark runtime image was removed from the host. The upstream
control uses a new private container made from the cached Debian base with
its needed shared libraries. Package versions and the image ID are
recorded. RHEL runs natively. This runtime difference and the absence of
an application make these correctness checks unsuitable for a timing
comparison. No host package or host setting was changed.

The temporary container image was no longer present when records were
archived. Its recorded ID and package-install log remain. The cause of its
removal was not investigated. Recreate and retain a test runtime before
attempting the full application test.

An initial diagnostic run stopped at the reader failure. Its logs remain
under `runs/`. The completed five-case check is under `runs2/`. The older
`mram18` shell probe returned zero despite its migration failure, so its
completion marker is not proof of a usable checkpoint. The new probe checks
migration results and attempts reload rather than trusting that marker.

## What this changes in the plan

Continue the experiment with the existing upstream build before rebuilding
RHEL. First run the full Kata workload through mapped-RAM save and restore,
including changed pages, zeroed pages, untouched data and independent
copies. Only then compare complete checkpoint cost with the temporary-VM
conversion and Firecracker's Full save.

Do not enable `x-ignore-shared` on restored private RAM to avoid saving it.
Private writes are absent from the original backing file and must be
captured. Fixing this bitmap error does not solve that storage contract or
prove that conversion can be removed safely.

If this path wins the full lifecycle and resource checks, test a private
RHEL build with both fixes. That becomes a concrete backport request. Keep
the successful older file-template path as the control.

The new runner is `tools/qemu-prototype/probe_mapped_bitmap.py`. Recovered
source, original failure logs, regression records and upstream patches are
under `tools/qemu-prototype/results/mapped-ram-recovery-20261201/`.
All newly started QEMU processes and containers were removed by the test.
No community communication or publication occurred.
