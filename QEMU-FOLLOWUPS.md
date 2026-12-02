# QEMU work for a Red Hat engineering discussion

Update, 1 December 2026: the [mapped-RAM regression](MAPPED-RAM-BITMAP.md)
reproduced two bugs in the tested RHEL package. Existing upstream fixes
`b043f6df273f` (reader) and `0b510b51b634` (writer) address them. The upstream
build passed the reproducer and full workload. The subsequent
[RHEL scratch build](DOWNSTREAM-BUILD.md) passed both too. This is separate
from Fast Snapshot Load and the vsock reset patch. Removing the temporary
QEMU conversion is still the next save-path experiment.

27 November 2026. Private preparation, not an agreed team commitment or an
upstream submission. The goal is memory-preserving suspend/resume for the
proposed OpenShell density worker.

## Current development target

Bring QEMU closer to Firecracker in response time, memory use and snapshot
features. Firecracker File is the lazy-restore reference. Its native Diff
snapshots are the reference for saving changed RAM. Keep their storage and
restore dependencies in the comparison. The Python Uffd pager was a separate
experiment for reading a base and Diff directly; its timings are not the
Firecracker File baseline.

The [demand-loading profile](QEMU-DEMAND-PROFILE.md) found about 263,000
separate 4 KiB loads while checking the saved 1 GiB application state. File
reads consumed 0.77 seconds warm and 1.11 seconds cold-entry; the first
request sequence took about 23 seconds. The same reads repeated after loading
took about 3.8 seconds. Original-binary controls also showed the slow path.

The [file-mapping pilots](QEMU-FILE-MAPPING-RESULTS.md) now pass with QEMU's
existing VM-template feature and Linux file paging. Private writes, zero
pages, separate copies and a second file-mapped generation passed warm and
cold-entry tests. First responses and later reads were close to Firecracker
in these single pilots. The second QEMU checkpoint took 8.43/9.01 seconds.
Next remove its full temporary-VM conversion while preserving the same data
checks. Count the whole worker and both file-cache layers before claiming
capacity. Bounded UFFD read-ahead remains a fallback.

The [next checkpoint test](NEXT-CHECKPOINT.md) adds a Firecracker second
Full save before comparing that cost. The [RHEL review](RHEL-QEMU.md) finds
the required RAM-file mechanism in RHEL 9.4+ and RHEL 10. The packaged x86
configuration omits microvm and qboot. The [q35 smoke test](QEMU-Q35.md)
passed with no large penalty in the single pilots. The later
[packaged RHEL 9.8 q35 test](RHEL-Q35-RESULTS.md) also passed warm/cold-entry
lifecycles without our QEMU patch. Continue with q35. Request microvm
support if broader measurements justify it;
the supported lifecycle and interface remain necessary with either machine.

Firecracker pager optimization and a shared external pager are outside the
current work. The target is QEMU's behavior, regardless of whether its final
implementation uses an internal or external handler.

## Which program loads RAM in these tests?

A pager loads a missing memory page when the VM accesses it. Linux
userfaultfd, or UFFD, lets a separate handler perform that work.

| Tested path | Loader |
|---|---|
| QEMU Fast Snapshot Load | QEMU's own C handler, with private patches for reset ordering and deferred background loading |
| QEMU VM template | Linux loads the privately mapped RAM file; only the earlier vsock reset patch remains |
| Firecracker File | Linux loads pages from the mapped snapshot file; no external pager |
| Firecracker Uffd | Our Python test pager, running as a separate process |

Firecracker also ships Rust example pagers. We did not use those examples in
the reported measurements. Our Python pager implements the documented
Firecracker interface. Its layered version reads pages from a Full base and
a packed Diff without building one merged RAM file first.

The inspected Rust example's `Runtime::new` maps the snapshot with
`MAP_PRIVATE | MAP_POPULATE`. `MAP_POPULATE` asks Linux to load file pages
before the mapping call returns. That can warm the host's snapshot cache and
increase the pager's resident memory before the guest requests those pages.
It does not put every page into the guest. Our Python pager omits this flag.
Changing to the Rust example would therefore change more than the programming
language. Record its setup time, cache state and memory before comparing it.

Example source: Firecracker commit
`fd9fc7a9f164b73002d22065d17c150d8c262d91`,
`src/firecracker/examples/uffd/uffd_utils.rs`, `Runtime::new`.
The experiments used the separately pinned Firecracker v1.18.0 binary.

## Proposed work, in order

1. **Review the vsock reset-order repair.** After restore, the guest could
   accept a new connection before processing its transport reset. That reset
   then closed the connection and left an agent RPC waiting for its deadline.
   The [private patch](qemu-vsock-reset-gate.patch) holds the data queues until
   the guest returns an event buffer after reset handling. Diagnostic traces
   and later comparisons passed. Review whether that signal is valid for all
   supported guests and queue modes. Test cancellation, device reset, a save
   while reset is pending, isolation and failure cleanup before accepting a
   supported repair. Evidence: [connection traces](RPC-TRACE.md).
2. **Qualify private file mappings and define the loading contract.** The
   [private experiment](DEFERRED-LOAD.md) keeps QEMU process RAM near 48 MiB
   after 30 seconds, versus about 1,196 MiB with background loading. Four
   lifecycles passed. Incoming migration stays active and snapshot files remain
   open. Before another full save, the prototype loads the missing pages;
   this added 0.89 seconds warm and 2.80 seconds cold in the pilots. The later
   file-mapping test now passes without a RAM loader patch and keeps process
   PSS near 77/78 MiB warm/cold. The next checkpoint captures private writes
   through a full stream and temporary paused QEMU, adding time and memory.
   Reduce that conversion, then test sparse/random accesses and shared-snapshot
   capacity. If UFFD remains necessary, replace the
   test environment variable and private drain command with a supported
   contract. Test file errors, cancellation and repeated checkpoints in either path.
3. **Evaluate saving only RAM changes.** A new normal QEMU RAM save initially
   marks all pages for transfer. We found no ready-to-use Firecracker-style
   RAM Diff mode in the inspected QEMU commit. Review reuse of migration dirty
   tracking and COLO's repeated checkpoints. The file-mapping pilots pass,
   but this path does not itself add changed-RAM snapshots.
   Any design must preserve unread pages,
   record base dependencies, support private clone writes and recover from
   failed publication. Our current deferred-loading patch still makes a full
   new snapshot after its drain.
4. **Keep an external-pager interface as a later option.**
   This investigation is deferred. Lazy restore already works with
   QEMU's internal handler. Reusing Firecracker's Rust example needs a QEMU
   handoff of UFFD and memory mappings, adaptation to QEMU's RAM offsets and
   page-presence bitmap, and coordination of page ownership and cleanup.
   Define pager failure handling and the next-checkpoint behavior. An external
   pager alone does not add RAM Diff snapshots or prove faster loading.

QEMU source inspected: `a7ae6d28cc50d93ca12fdc82f5cbbaeee04285b4`.
`migration/ram.c:ram_list_init_bitmaps` starts a new save with every page
selected. `migration/savevm.c:qemu_loadvm_run_fast_snapshot_load` starts the
background loader unconditionally. COLO, CPR and VM templating are existing
mechanisms with different contracts. VM templating passed the initial lifecycle
pilots; it is not yet a qualified density-worker backend.
