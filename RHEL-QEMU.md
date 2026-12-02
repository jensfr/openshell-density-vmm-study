# RHEL QEMU: file mapping and microvm packaging

27 November 2026. Local source and RPM packaging review, followed by an
[installed RHEL 9.8 q35 test](RHEL-Q35-RESULTS.md). Both warm/cold-entry
lifecycles passed. No support commitment was obtained. RHEL 10 was not run.

The RAM mechanism used by our latest experiment is present in RHEL 9.4 and
later local branches, and in RHEL 10. The packaged x86 configuration does
not include the `microvm` machine and removes qboot firmware. Our tested
command line therefore needs packaging changes or a separate q35 variant.

## Code availability

| RHEL branch | QEMU source base | Our read-only RAM-file configuration |
|---|---|---|
| 9.0, 9.1, 9.2, 9.3 | 6.2, 7.0, 7.2, 8.0 | Older private-mapping support exists, but the `rom=off` option is absent. This is not our sealed-file setup. |
| 9.4 | 8.2 | Present |
| 9.5 | 9.0 | Present |
| 9.6, 9.7 | 9.1 | Present |
| 9.8, 9.9 | 10.1 | Present |
| 10.0 | 9.1 | Present |
| 10.1 | 10.0 | Present |
| 10.2, 10.3 | 10.1 | Present |

These are the local dist-git branch contents, not a list of installed or
currently supported releases. The source bases contain:

- Shared file-backed source RAM and `x-ignore-shared` for separate CPU/device
  state. Private destination RAM support dates to upstream commit
  `b17fbbe55cb`, from 2019.
- `readonly=on,rom=off,share=off`, added by upstream commit `e92666b0ba4` and
  included in QEMU 8.2. QEMU opens the file read-only while allowing the guest
  to write private copies of its pages.
- The VM-template documentation, file-based migration transport and Linux
  `memory-backend-file` build support.

This uses Linux file paging. It does not require QEMU's newer Fast Snapshot
Load feature or our deferred-UFFD experiment. It does not add an efficient
second checkpoint by itself. The vsock patch in our test binary is separate
work and is not part of this availability finding.

The [installed-package check](RHEL-Q35-RESULTS.md#this-did-not-test-the-newer-fast-snapshot-load-code)
confirmed that Aadeshveer Singh's August 2026 Fast Snapshot Load series is
absent from the tested RPM. Its successful lazy restore uses the older
file-mapping mechanism described above.

## What the RPM excludes

The RHEL spec configures `--without-default-devices` and supplies the custom
`x86_64-rh-devices` configuration. It enables Q35 and PCI virtio devices but
does not enable `CONFIG_MICROVM`. The spec also removes `qboot.rom` before
packaging. Both checks hold across the inspected RHEL 9 and RHEL 10 branches.

For the checked-out RHEL 10.0 tree, the relevant files are:

- `qemu-kvm.spec`: version at line 145, disabled default devices at 1389,
  custom device configuration at 1414, and qboot removal at 1682.
- `0005-Enable-disable-devices-for-RHEL.patch`: x86 machine/device selection.
- `0017-Add-support-statement-to-help-output.patch`: direct command-line
  use is outside the stated support boundary; libvirt is the stable interface.

`x-ignore-shared` is also marked experimental in upstream QAPI. Code
availability therefore does not establish a supported product interface.

## Proposed request to the RHEL team

If the density worker retains the machine we measured, ask for a supported
minimal `microvm` configuration and qboot packaging. Define the required
KVM, block, network, console, RNG and vsock devices. The current workload
does not require GPU, VFIO, virtiofsd or balloon devices.

The request must also cover the lifecycle: a supported control interface,
snapshot compatibility, private restored copies, repeated checkpoints,
source teardown, isolation and failure cleanup. Review the experimental
vsock reset repair. Identify a way to save a new flat RAM file and matching
device state without our full temporary-QEMU conversion. Treat changed-page
snapshots as separate work.

Do not frame this as asking the team to invent lazy restore. The core
mechanism already exists. The missing work is a qualified configuration,
supported lifecycle and efficient repeated saves.

An alternative is to keep RHEL's q35 machine. Its memory backend supports
the same mechanism, but firmware, PCI devices and chipset state differ.
The [q35 smoke test](QEMU-Q35.md) passed with the same
experimental upstream binary as the microvm control. First responses were
close and process PSS differed by about 3 MiB. The later
[packaged RHEL pilot](RHEL-Q35-RESULTS.md) also passed without our patch:
0.655/1.437 seconds warm/cold-entry and about 94 MiB process PSS. Keep q35 as
the next product candidate. These pilots do not qualify a supported lifecycle.

This is private preparation. No team or community contact has occurred.

## Evidence

The local dist-git path is `/Users/jfreiman/code/rpms/qemu-kvm`.
RHEL 9.4 ref: `063de86f`; RHEL 10.0 ref: `463229cd`.
Their bases are upstream QEMU 8.2.0 and 9.1.0, checked in the local QEMU
repository. Relevant downstream patches were inspected for changes to the
memory backend and migration paths. No backport of `rom` was found in the
older RHEL 9 branches, and no removal was found in the later branches.

`tools/qemu-prototype/research/rhel-file-mapping-20261127/` records all 14
branch hashes, source versions, extracted x86 device configurations, spec
lines and upstream source evidence with checksums. The original repositories
and checkout branches were left unchanged.
