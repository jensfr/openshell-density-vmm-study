#!/usr/bin/env python3
# Copyright 2026 The Agent Substrate Authors
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Draw every first checked reply from the eight-VM cold distinct-snapshot runs."""

import argparse
import csv
import gzip
from pathlib import Path
from statistics import median
from xml.sax.saxutils import escape

WIDTH, HEIGHT = 1600, 900
LEFT, RIGHT = 250, 1280
SCALE = (RIGHT - LEFT) / 14
COLORS = {"qemu": "#B42318", "firecracker": "#1460A8"}


def read_events(root, backend, run):
    local = root / f"{backend}-verified/events.csv"
    published = root / f"distinct-{backend}-events.csv.gz"
    if local.exists():
        stream = local.open(newline="")
    else:
        stream = gzip.open(published, "rt", newline="")
    with stream:
        rows = [row for row in csv.DictReader(stream) if row["run"] == run and row["group"].endswith("n8s1")]
    groups = {}
    for row in rows:
        group = groups.setdefault(row["group"], {"ready": {}})
        name = row["name"]
        if name == "vm_ready":
            if row["completed"] != "True" or row["vm"] in group["ready"]:
                raise ValueError("failed or duplicated VM reply")
            group["ready"][row["vm"]] = int(row["time_ns"])
        elif name in ("group_start", "all_ready"):
            if name in group:
                raise ValueError("duplicated group event")
            group[name] = int(row["time_ns"])
    if len(groups) != 3:
        raise ValueError("expected three independent eight-VM groups")
    result = []
    for group_name, group in sorted(groups.items()):
        start = group["group_start"]
        times = sorted((time - start) / 1e9 for time in group["ready"].values())
        if len(times) != 8 or times[0] <= 0 or abs((group["all_ready"] - start) / 1e9 - times[-1]) > .05:
            raise ValueError("missing or out-of-order replies")
        result.append((group_name, times))
    return result


def text(x, y, label, size=20, color="#20252B", weight="normal", anchor="start"):
    return (f'<text x="{x}" y="{y}" font-family="Arial, sans-serif" font-size="{size}" '
            f'font-weight="{weight}" fill="{color}" text-anchor="{anchor}">{escape(str(label))}</text>')


def render(root):
    data = [(backend, read_events(root, backend, run))
            for backend, run in (("qemu", "dqdc"), ("firecracker", "dfdc"))]
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" '
           f'viewBox="0 0 {WIDTH} {HEIGHT}" role="img" aria-label="Cold restore: first and last verified replies of eight distinct VMs">',
           '<rect width="1600" height="900" fill="#FAFAF8"/>',
           '<rect x="52" y="58" width="8" height="84" fill="#B42318"/>',
           text(78, 91, "Eight VMs, one cold restore", 35, weight="bold"),
           text(78, 132, "Most of the wait passed before any VM answered", 27, "#404854"),
           text(78, 178, "Each dot is one verified first reply. Three separate runs per hypervisor; each VM had its own saved RAM and disk.", 19),
           text(LEFT, 244, "Seconds since the eight restores began", 18, "#46515C")]
    for t in range(0, 15, 2):
        x = LEFT + t*SCALE
        svg.append(f'<line x1="{x:.2f}" y1="264" x2="{x:.2f}" y2="745" stroke="#DBDFE3" stroke-width="1"/>')
        svg.append(text(x, 771, t, 19, "#46515C", anchor="middle"))
    svg.append(text(1390, 244, "FIRST / LAST", 16, "#46515C", "bold"))
    ys = [315, 385, 455, 565, 635, 705]
    for index, (backend, groups) in enumerate(data):
        color = COLORS[backend]
        title = "QEMU q35" if backend == "qemu" else "Firecracker"
        y0 = ys[index*3]
        svg.append(text(79, y0-38, title, 22, color, "bold"))
        for ordinal, (_, times) in enumerate(groups):
            y = ys[index*3+ordinal]
            first, last = times[0], times[-1]
            first_x, last_x = LEFT + first*SCALE, LEFT + last*SCALE
            svg.extend((text(80, y+6, f"Run {ordinal+1}", 19, "#404854"),
                        f'<line x1="{LEFT}" y1="{y}" x2="{first_x:.2f}" y2="{y}" stroke="#BEC5CB" stroke-width="6" stroke-linecap="round"/>',
                        f'<line x1="{first_x:.2f}" y1="{y}" x2="{last_x:.2f}" y2="{y}" stroke="{color}" stroke-width="6" stroke-linecap="round" opacity=".5"/>'))
            offsets = (0, -9, 8, -5, 6, -9, 9, 0)
            for dot, (time, offset) in enumerate(zip(times, offsets)):
                x = LEFT + time*SCALE
                radius = 10 if dot in (0, 7) else 7
                svg.append(f'<circle cx="{x:.2f}" cy="{y+offset}" r="{radius}" fill="{color}" stroke="#FAFAF8" stroke-width="2"/>')
            svg.append(text(1390, y+6, f"{first:.2f}s  /  {last:.2f}s", 19, "#20252B"))
    svg.extend(('<line x1="78" y1="510" x2="1522" y2="510" stroke="#CED3D8" stroke-width="2"/>',
                text(80, 819, "Cold entry: the runner evicted the named snapshot files from Linux page cache before restoring.", 17, "#4B5561"),
                text(80, 847, "The host stayed up. Disk-controller cache was not cleared. Synthetic Kata workload; no OpenShell request.", 17, "#4B5561"),
                text(1522, 847, "Source: 3 Dec 2026 raw VM-ready events", 15, "#77818B", anchor="end"),
                '</svg>'))
    return "\n".join(svg) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("output exists")
    args.output.write_text(render(args.root))


if __name__ == "__main__":
    main()
