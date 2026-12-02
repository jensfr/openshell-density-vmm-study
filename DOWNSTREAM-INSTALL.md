# Scratch QEMU installed on virtlab2400

1 December 2026. The RPMs from Brew scratch task 72590934 are installed
and active on virtlab2400. This is a test build with two upstream migration
fixes. It is not a release build. See the [build report](DOWNSTREAM-BUILD.md)
for patch IDs, build provenance and the earlier container workload test.

The three packages now use version `10.1.0-17.el9_8.5.bitmapfix1.x86_64`:

- `qemu-kvm-core`
- `qemu-kvm-common`
- `qemu-img`

The RHEL CoreOS host was updated through `rpm-ostree override replace`,
then `rpm-ostree apply-live --allow-replacement`. No reboot occurred.
The OpenShift node was Ready after activation, and its boot ID was unchanged.
Comparing full RPM inventories confirmed that only these three package
versions changed. The existing Kata package stayed at
`kata-containers-3.31.0-6.rhaos4.22.el9.x86_64`.

The active `/usr/libexec/qemu-kvm` SHA256 is:

```text
1e8d5a3e4c0fcea75ac2ecd9076889cc58582f9cd11484673fe362d23ec47792
```

## Checks after installation

The installed binary and installed firmware passed three paused 64 MiB
KVM save/load checks. Each check stopped the source process before loading
the saved state into a new process:

| RAM configuration | Result |
|---|---|
| Shared file, `x-ignore-shared=on` | Passed |
| Shared file, `x-ignore-shared=off` | Passed |
| Anonymous RAM, `x-ignore-shared=on` | Passed |

These checks exercise the migration failures without booting a guest OS.
The same binary had already passed the full Kata-agent/container lifecycle
while extracted from its RPM. That full workload was not rerun after host
installation. All VMs started by the post-install checks were terminated.

## Rollback saved

The original deployment is pinned:

```text
83b018077d7bf1f8d5fd74115c0e0c1562c57b5b228a69a6fd943d3453f0d69b
```

The new deployment is staged and its files are active in the current boot:

```text
e017783b844f093075812d3b8b91100f068fe147868104eb160c6741d3debced
```

Rollback has not been executed. During this boot,
`sudo rpm-ostree apply-live --reset` restores the original booted filesystem.
`sudo rpm-ostree override reset qemu-kvm-core qemu-kvm-common qemu-img`
removes the requested overrides for future deployments. After a reboot
into the new deployment, `apply-live --reset` would reset to that newer
booted tree; the pinned original deployment remains the fallback.

## Evidence and next experiment

Local records are in
`tools/qemu-prototype/results/downstream-install-20261201/`. The archive
contains all three RPMs, transaction logs, package inventories, deployment
states, firmware hashes, runner source and migration results. Its SHA256 is:

```text
4c119a48f6d5f030ca18106b2c7d3038d22704ce66d16267aa2af588dcce822a
```

Installation establishes a working downstream test binary. It adds no new
performance result. Next, test whether QEMU can capture changed RAM and
matching CPU/device state directly, removing the temporary conversion VM
from the second checkpoint. The [experiment plan](NEXT-CHECKPOINT.md)
defines data-preservation checks and the later matched comparison.
