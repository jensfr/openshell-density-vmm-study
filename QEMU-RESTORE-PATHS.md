# Why QEMU now looks closer to Firecracker

27 November 2026. This explains the tested paths. It does not add a new
performance claim or establish how many agents fit on a node.

We improved two different things: the delay before the first reply, and the
memory used after that reply. They are separate measurements.

## What reduced the first-reply delay

Our earlier QEMU Fast Snapshot Load tests already used Aadeshveer Singh's
patches in a private upstream build. They let the VM run before loading all
saved RAM. Two other delays remained:

1. A connection reset could close the newly opened agent connection. The
   request waited two seconds before retrying. Our experimental QEMU patch
   changed the reset order and removed the observed retry.
2. QEMU discarded cached disk pages while resuming. For our unchanged base
   image and private writable disks, `drop-cache=false` avoided that work.

The later comparison matched the NIC and disk-flush settings too. These
changes brought first-response times close to Firecracker. The newer
private-file-mapping experiments are separate pilots, not another stage to
append to the earlier p95 timing graph.

## What reduced memory after the reply

The first method continued reading all saved RAM in the background. The VM
could answer quickly, but QEMU eventually held most of that RAM again.

The current method maps a saved flat RAM file as the VM's initial memory.
A flat file stores RAM bytes directly at known file offsets. Linux reads a
page when the VM accesses it. A write gives that VM its own private copy of
the page. Two restored VMs can therefore start from the same saved file and
change their memory independently.

Firecracker's File restore works in this same general way. Our latest QEMU
path needs neither userfaultfd nor Aadeshveer's patches. It works in the
installed RHEL QEMU. It leaves unused pages unloaded by the VM, although
host file cache can still consume RAM. We must count that cache and all
worker processes before claiming a density gain.

## What Aadeshveer's path gives us instead

Both paths can start the VM before all saved RAM is resident. The difference
is how they represent saved state and who loads it.

| | Current private file mapping | Fast Snapshot Load |
|---|---|---|
| Saved RAM | Separate flat RAM file | QEMU mapped-ram migration snapshot |
| Missing page | Linux reads the mapped file | QEMU's userfaultfd handler reads the page |
| Background loading | No QEMU thread reads all remaining RAM | A QEMU thread eventually loads all RAM |
| Next save in our prototype | Full migration save, then temporary VM converts it to a new flat file | QEMU can save another migration snapshot after the prior load completes |
| Tested RHEL package | Available and tested | These patches are absent |

A migration snapshot carries the RAM layout, page metadata and device state
needed by QEMU's save/restore machinery. Loading it directly avoids asking
our runner to produce a separate flat RAM representation for the next
restore. That can simplify repeated saves. It does not itself guarantee a
faster first reply or a smaller memory footprint.

We can prefetch pages in the current file-mapping design without these
patches. Prefetching warms the host cache and consumes memory too. It is a
policy choice, not a feature unique to Fast Snapshot Load.

Planned multifd support would allow parallel RAM I/O in Fast Snapshot Load.
Planned vhost-user support would allow external device processes, such as
virtiofsd, to participate. Private file mapping has its own vhost-user limit:
another process cannot see the VM's private memory writes. The current
block-disk tests do not use vhost-user.

## Why we are measuring the second save

Once a VM changes private RAM, its original saved file is no longer enough
to restore the new state. We must capture the changes and retain untouched
pages too. Our QEMU runner currently saves a full migration snapshot, then
loads it into a temporary paused VM to generate the next flat RAM file.
Firecracker can write the next Full RAM file directly.

The matched test changes 2 MiB, clears 1 MiB to zero, saves before that VM
reads the whole application state, then restores and checks all 1 GiB.
A separate reference copy reads the original RAM first on both backends.
The second-save comparison therefore does not represent fully cold storage.

This test measures the cost of our conversion. The next decision is whether
to improve flat-file saving or revisit the migration-format path. Removing
conversion alone cannot make our complete durable checkpoint sub-second:
integrity sealing already costs about 2.6 seconds.

Sources: the earlier connection/cache traces, file-mapping and RHEL q35
reports; QEMU `docs/system/vm-templating.rst` and
`docs/devel/migration/fast-snapshot-load.rst` at
`a7ae6d28cc50d93ca12fdc82f5cbbaeee04285b4`.
