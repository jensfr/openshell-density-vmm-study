# Data catalogue

The JSON files are unmodified aggregate outputs from the private runners.
They contain host-side timings, sizes, resource counters, sample counts and
exclusions. They do not contain guest RAM, disk contents, credentials or raw
guest logs. The source file paths are listed below so the numbers can be
checked against the working tree. All timing fields use seconds unless a key
states another unit. The reports round values to three decimal places.

| File prefix | Source series | Meaning |
|---|---|---|
| `matched-fast-` | `matched-fast-20261125` | Latest 1 GiB same-disk QEMU, Firecracker and CH warm/cold comparison. |
| `matched-small-oci.json` | `match30a` | 30-round 512 MiB direct Kata OCI comparison. |
| `qemu-formats.json` | `qm30b` | 30 rounds each of QEMU stream, mapped RAM and multifd4. |
| `earlier-oci.json` | `oci30a` | Earlier 30-round direct Kata OCI comparison. |
| `verified-cache.json` | `verified-cache-20261125` | Verified local cache hit series. |
| `firecracker-diff-` | `firecracker-diff-20261125` | Packed Diff and layered userfaultfd warm/cold series. |

`matched-fast-warm.json` contains one excluded Firecracker run. The cold
file has none. CH's results are in separate `matched-fast-ch-*` files because
CH did not run in the same rotation. The Firecracker faster-poll cold series
has one idle-gate exclusion in `firecracker-diff-fp30c.json`; the short
follow-up accepted three more runs. See [Results](../RESULTS.md) for the
reported combined count.

The records on `virtlab2400` also include per-run measurements, QMP/API
records, guest logs and VM snapshots. Some of those contain guest data.
They are not copied here. The source reports in the Substrate prototype
working tree record the test commands, asset hashes and evidence locations.
The published files preserve every aggregate currently present in that
working tree. One-off checks without a local aggregate appear in
[Results](../RESULTS.md) with their sample counts and limits.
