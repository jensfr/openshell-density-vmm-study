# Mapped-RAM fixes: full workload validation

1 December 2026. One warm mapped-RAM lifecycle and one fresh stream control.
Both passed. These are correctness pilots, not percentile measurements.

The [bitmap regression](qemu-mapped-ram-bitmap-results.md) identified two
existing upstream fixes for RHEL's save and reload failures. The full test
used our existing upstream QEMU 11.1.91 binary. No RHEL binary was changed.
Both paths still use the temporary-QEMU conversion.

Both runs used q35, the same guest kernel, Rust kata-agent, OCI disk and
probe. Each VM had one vCPU, 1536 MiB RAM, a 1024 MiB application working
set, one NIC and no balloon. Guest disk flushes remained enabled. The runner
called kata-agent directly, without the Kata shim, libvirt or OpenShell.

A new private container supplies Python and QEMU libraries. Its base,
package versions, image ID and exported OCI archive are retained. Both
runs used that runtime; the stream control followed the mapped run.

| Run | Migration format | First reply, s | Process PSS at 30 s, MiB | First complete save, s | Second complete save, s |
|---|---|---:|---:|---:|---:|
| mmw01 | Mapped RAM | 0.727 | 79.281 | 4.185 | 8.101 |
| msw01 | Stream | 0.583 | 79.613 | 4.173 | 8.258 |

First reply includes private disk copying, a new QEMU process, device-state
loading, agent reconnection, clock/entropy repair, thawing and checking
64 KiB. It excludes the later observation. Process PSS is not worker RAM
or density. These single runs do not update the earlier p95 comparison.

Mapped RAM enables `mapped-ram` and `x-ignore-shared`, with `postcopy-ram`
and `multifd` off. This is not Fast Snapshot Load. Both paths restore RAM
through private flat-file mappings. The snapshot contract records the format.

Both runs ended the source before publication, restored in a fresh process,
held the container paused during repair and kept two copies independent.
The candidate changed 2 MiB and zeroed 1 MiB, then saved before reading all
original application RAM. Another process restored the second checkpoint,
verified zero pages and checked the full 1 GiB. The original remained intact.

All seven mapped-test VMs recorded the expected initial capabilities.
Data, device, cache and resource checks passed. Host idle time was
91.1%/94.7% for mapped/stream. No quota throttling or memory-limit event
affected these runs. Test processes, containers and loop mounts were removed.

The second mapped save still uses a temporary paused QEMU to produce a new
flat RAM file. Loading that VM took 1.210 seconds; integrity sealing took
2.675 seconds. No overall speed gain is established by these single pilots.
Next investigate direct RAM/device capture, preserving the same data checks
and keeping this conversion as the control.

The older Firecracker Full second-save pair measured 5.514 seconds versus
QEMU's 8.565 seconds. It is separate from this new-runtime comparison.

Raw records: `tools/qemu-prototype/results/mapped-workload-20261201/`.
Validators: `summarize_mapped_workload.py`, `summarize_q35_file_mapping.py`.
No community issue or message was created.
