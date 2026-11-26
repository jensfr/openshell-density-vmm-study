# How the restore times changed

We began by checking that a saved application could continue in a new VM
process. We then made the workload larger, compared QEMU with Firecracker,
and investigated the remaining delays. The graph shows that earlier sequence.
The later [matched-device and memory experiment](MATCHED-DEVICES.md) adds
controls for network cards and disk flushes. It also tests RAM after a small
response. Use that report for the latest comparison.

![QEMU and Firecracker first-response times through the experiments](progress.png)

Download the [SVG](progress.svg) or [PDF](progress.pdf) for slides. The image
and documents use seconds. A median is the middle time. p95 is a time by
which at least 95% of the selected measured runs finished.

## Before the connected lines

The first small QEMU test used a 512 MiB VM and a small application probe.
Three warm restores took 0.989 to 0.994 s. That proved one setup could save
and restore; it was not a comparison with Firecracker.

With 1 GiB of application data in a 1.5 GiB VM, the earlier QEMU path loaded
all RAM before continuing. Firecracker loaded pages as used and answered
sooner. These older setups also used different container storage paths.
The gray boxes keep that context separate from the later comparison.

## The three connected stages

1. **Let the application run while RAM still loads.** We built QEMU Fast
   Snapshot Load and moved the application files onto the same type of
   virtual disk used by Firecracker. QEMU could answer before all RAM
   arrived. Warm p95 reached 0.830 s, but cold p95 remained 3.563 s.
2. **Find why cold requests sometimes waited two seconds.** VM event logs
   showed a restore reset closing a new management connection. The first
   request then waited for its deadline. An experimental QEMU patch ordered
   reset before new traffic. Cold p95 reached 1.574 s, near Firecracker's
   1.594 s. The patch still needs wider isolation and failure tests.
3. **Find the remaining warm delay.** Tracing found about 190 ms spent
   discarding cached disk pages. Our unchanged base image and private
   writable disk copies let us use QEMU's existing `drop-cache=false`
   option. The median resume command fell from 180 to 20 ms. Warm p95
   reached 0.614 s, versus Firecracker's 0.498 s. Cold p95 stayed close.

Warm means the saved snapshot files were already cached in host RAM. Cold
means those file pages were removed and checked before restoring. Neither
case empties the whole host cache or measures a newly booted server.

## What the graph does and does not show

The connected points use the same guest software and container-disk image,
but come from separate series. They are not one run changed in place, and
their differences cannot be added into a precise total speedup. Stage 1 uses
35 accepted QEMU / 34 Firecracker warm runs and 35 cold runs each. Stages 2
and 3 use 30 complete accepted pairs per cache condition.

The response checks 64 KiB of a synthetic application's memory after agent
reconnection, clock/random-state repair and application continuation. It is
not a completed OpenShell agent task. The graph uses the earlier profiles
with different devices and guest flush settings. The linked follow-up
controls those differences and adds the memory pilot. The full save of
memory, disk and checked checkpoint files still takes about five seconds.
Memory capacity, security and a real OpenShell action remain to be tested.

## Sources and regeneration

The detailed [measurement history](RESULTS.md#how-qemu-closed-the-first-response-gap)
records the early tests. The connected values are read from the existing
aggregate JSON files by [the chart script](data/create_progress_chart.py).
It also writes [the plotted values and source filenames](data/progress.json).
No measurements are changed when drawing the chart.

From this repository's root, with Python ReportLab and Poppler installed:

```sh
python3 data/create_progress_chart.py
pdftoppm -scale-to 1920 -png -singlefile progress.pdf progress
```
