# Downstream QEMU bitmap-fix build

1 December 2026. Brew scratch task 72590934 completed successfully. The
server request records `scratch: true` and `arch_override: x86_64`.
The core/common RPMs passed integrity checks. The extracted binary passed
both bitmap regressions and a full warm container lifecycle on virtlab2400.
These first tests used an extracted binary. The RPMs were later
[installed and activated on the host](DOWNSTREAM-INSTALL.md).

Task: https://brewweb.engineering.redhat.com/brew/taskinfo?taskID=72590934

The x86_64 build task is 72590996. Both tasks are closed successfully. The
server-side request and result are retained in `brew-success.json`.

## Source and changes

The isolated dist-git worktree starts at
`922f8ef686461420858c817f3a965d407362f979`. Brew build 4058294 identifies that
same source for the tested `qemu-kvm-10.1.0-17.el9_8.5` package.
The original checkout remains clean on `rhel-10.0`.

Two upstream patches were appended after the original 111 patches:

1. `b043f6df273fd276317e39ce58188a84c7bf8ebb`, snapshot reader repair.
2. `0b510b51b6340c5c3caead653195711a2a798e96`, ignored-RAM bitmap writer repair.

The test release is `17.el9_8.5.bitmapfix1`. The spec changes only that
release, the two patch entries and a test-build changelog entry. This does
not add Fast Snapshot Load, microvm, qboot or the experimental vsock patch.

SRPM:
`tools/qemu-prototype/results/downstream-rpm-20261201/SRPMS/qemu-kvm-10.1.0-17.el9_8.5.bitmapfix1.src.rpm`

SHA256:

```text
e10ddd6e84a72ba387c0f191faa95558b82f06db340dd60ad9cef3985c83e508
```

Binary RPMs are under the result directory's `artifacts/` folder:

- `qemu-kvm-core-10.1.0-17.el9_8.5.bitmapfix1.x86_64.rpm`
- `qemu-kvm-common-10.1.0-17.el9_8.5.bitmapfix1.x86_64.rpm`

The extracted executable SHA256 is
`1e8d5a3e4c0fcea75ac2ecd9076889cc58582f9cd11484673fe362d23ec47792`.
`download-receipt.json` records artifact sizes, hashes and task identity.
The old download hostname failed DNS resolution, and the documented file
endpoint timed out during TLS setup. The artifacts were collected through
Brew's reachable read-only hub API, with TLS verification and size checks.

## Validation

- The QEMU 10.1.0 archive matches the SHA512 in downstream `sources`.
- All 113 patches apply in spec order. The check reads actual diff bodies,
  since one existing patch quotes sample hunks in its commit message.
- The real RPM `%prep` step passed in a Fedora Linux container, using the
  original patch files and `--fuzz=0`.
- The resulting `migration/ram.c` exactly matches the independent patch
  check, SHA256 `9372bc5a78483d4d1914b5db23e194622269fcff5797e57cf11965c0ee18d1a1`.
- SRPM header and payload digests passed. It contains both new patches,
  the modified spec and the original source archive.
- The shell scripts passed shellcheck. The preparation and extracted-binary
  tests did not install a host package.

The first Linux preparation attempt failed while extracting symlinks onto
the macOS shared filesystem. The successful attempt used container-local
Linux storage. Both logs remain in the results directory. An existing
downstream changelog date warning was preserved.

## Brew submission

The verified target is `rhel-9.8.0-z-candidate`, with build tag
`rhel-9.8.0-z-build`. The scratch request selects x86_64 for virtlab2400.
It does not publish or tag a release package.

Renew the ticket interactively in the user's terminal:

```sh
kinit -c /Users/jfreiman/code/rpms/kata-containers/.krb5cc_podman jfreiman@IPA.REDHAT.COM
```

Then, from this Substrate worktree:

```sh
bash tools/qemu-prototype/run-qemu-rpm-client.sh submit
```

The script submits a scratch build, records its task ID and watches that
task. The recorded task is 72590934. Rerunning it resumes watching instead of
submitting another build. The host ticket is mounted read-only; a service
ticket cache exists only inside the temporary client container. Credentials
are excluded from the source RPM and build context.

The first watcher invocation used an unsupported `--fail-fast` option after
submission had succeeded. It was removed, and watching resumed for the
recorded task without a second submission. The server-side scratch request
is saved in `brew-task-confirmation.json`.

## Tests of the scratch-built binary

Three small paused-KVM cases passed save and fresh-process reload: shared
file-backed RAM with ignore-shared on, the same RAM with it off, and
anonymous RAM with it on. The two defective combinations failed with the
original installed binary in the earlier regression test.

The full `rbm01` test used the extracted binary, original RHEL libraries
and firmware, a q35 machine, one vCPU, 1536 MiB RAM and an OCI application
holding 1024 MiB. It called Rust kata-agent directly. There was one NIC,
no balloon and guest disk flushes enabled. It used mapped RAM with
ignore-shared on, postcopy off and multifd off.

All lifecycle checks passed: source teardown before publication, restore
into a new process, repair while the container remained frozen, independent
memory/disk changes in two copies, and a second checkpoint before reading
all application RAM. The second restore verified the changed data, a zeroed
MiB and all 1 GiB. The original snapshot remained unchanged.

| Warm pilot measurement | Result |
|---|---:|
| First checked reply | 0.625 s |
| Process PSS after 30 seconds | 99.586 MiB |
| First complete checkpoint | 4.560 s |
| Second complete checkpoint | 8.800 s |
| Host idle time | 92.1% |

This is one correctness pilot, not a p95 or capacity measurement. First
reply includes private disk copying, process start, state load, agent
repair, thaw and checking 64 KiB. The temporary-QEMU conversion remains in
the second save. No new checkpoint-speed improvement is established here.

During these extracted-binary tests, the installed package stayed
`qemu-kvm-core-10.1.0-17.el9_8.5.x86_64`.
Its executable hash stayed
`e346fe47b4ec22d6bdcb8e4d65e6ab02c95c876f1121a20c6349f59b3fe6ea55`.
Test processes, containers and loop mounts were released. The original
dist-git checkout remains clean on `rhel-10.0`.

Build logs, both RPMs, raw KVM records, exact runner source and the extracted
binary are retained with checksums. The next experiment remains direct
RAM/device capture without the temporary-QEMU conversion. The scratch build
qualifies these two backports for the tested cases, not a supported product
snapshot interface.

The upstream binary already built and tested is QEMU 11.1.91, source base
`a7ae6d28cc50d93ca12fdc82f5cbbaeee04285b4`, executable SHA256
`4063b57d8c82d8feb13f50df084302c92b922b3fe4746ce0ec1bafb9ac660f7b`.
It includes the earlier experimental vsock reset patch. The downstream
scratch build above contains only the two bitmap/parser backports and no
experimental vsock or RAM-loader patch.
