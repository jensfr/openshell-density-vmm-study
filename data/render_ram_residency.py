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

"""Draw resident RAM pages for one eight-VM cold-entry restore group."""

import argparse
import csv
import gzip
from pathlib import Path
from statistics import median
from xml.sax.saxutils import escape

GROUP, RUN = "r0n8s1", {"qemu": "dqdc", "firecracker": "dfdc"}
PALETTES = {"qemu": ("#FFFFFF", "#F8D7D3", "#EA8B83", "#C94A41", "#8F211B"),
            "firecracker": ("#FFFFFF", "#DCEBFA", "#8FC4EF", "#347EBD", "#175388")}
WIDTH, HEIGHT = 1600, 720


def read_map(root, backend):
    local = root / f"{backend}-verified/guest-page-maps.csv"
    if local.exists():
        stream = local.open(newline="")
    else:
        stream = gzip.open(root / f"distinct-{backend}-guest-page-maps.csv.gz", "rt", newline="")
    rows = {index: [0]*96 for index in range(8)}
    counts = {index: [0]*96 for index in range(8)}
    with stream:
        for item in csv.DictReader(stream):
            if (item["run"], item["group"], item["stage"]) != (RUN[backend], GROUP, "ready"):
                continue
            vm, address = int(item["vm"]), int(item["guest_ram_bin_mib"])
            if vm not in rows or not 0 <= address < 1536 or item["pages_per_bin"] != "256":
                raise ValueError("unexpected page map dimensions")
            column = address // 16
            rows[vm][column] += int(item["resident_pages"])
            counts[vm][column] += 1
    if any(n != 16 for count in counts.values() for n in count):
        raise ValueError("missing one-MiB bins")
    return rows


def label(x, y, value, size=18, color="#222831", weight="normal", anchor="start"):
    return (f'<text x="{x}" y="{y}" font-family="Arial, sans-serif" font-size="{size}" '
            f'font-weight="{weight}" fill="{color}" text-anchor="{anchor}">{escape(str(value))}</text>')


def level(pages):
    fraction = pages / (16*256)
    if fraction == 0: return 0
    if fraction <= .01: return 1
    if fraction <= .05: return 2
    if fraction <= .20: return 3
    return 4


def draw(root):
    blocks = {backend: read_map(root, backend) for backend in RUN}
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" '
           f'viewBox="0 0 {WIDTH} {HEIGHT}" role="img" aria-label="Resident guest RAM ranges after the first reply">',
           '<rect width="1600" height="720" fill="#FAFAF8"/>',
           '<rect x="52" y="48" width="8" height="80" fill="#B42318"/>',
           label(80, 81, "Which RAM pages were resident when eight VMs woke?", 32, weight="bold"),
           label(80, 121, "Each row is one VM. Each square is 16 MiB of its 1.5 GiB guest RAM. Color shows how many pages were resident at first reply.", 18),
           label(80, 157, "Cold-entry, separate snapshots, first repeat per backend", 17, "#535E68")]
    for panel, backend in enumerate(("qemu", "firecracker")):
        x0 = 130 + panel*748
        palette = PALETTES[backend]
        out.append(label(x0, 218, "QEMU q35" if backend == "qemu" else "Firecracker", 24, palette[4], "bold"))
        totals = [sum(blocks[backend][vm])*4096/(1 << 20) for vm in range(8)]
        out.append(label(x0 + 663, 218, f"{median(totals):.1f} MiB / VM", 19, "#35404B", anchor="end"))
        for vm in range(8):
            y = 248 + vm*38
            out.append(label(x0-14, y+17, f"{vm+1:02d}", 15, "#56616C", anchor="end"))
            for bin_, pages in enumerate(blocks[backend][vm]):
                x = x0 + bin_*6.9
                out.append(f'<rect x="{x:.1f}" y="{y}" width="6.1" height="23" rx="1" '
                           f'fill="{palette[level(pages)]}" stroke="#D8DDE0" stroke-width=".35"/>')
        for mib in (0, 384, 768, 1152, 1536):
            x = x0 + (mib/16)*6.9
            out.append(label(x, 573, str(mib), 14, "#56616C", anchor="middle"))
        out.append(label(x0 + 330, 599, "Guest RAM address (MiB)", 15, "#56616C", anchor="middle"))
    legend = [("0%", 0), ("0–1%", 1), ("1–5%", 2), ("5–20%", 3), (">20%", 4)]
    out.append(label(81, 626, "Resident fraction, same thresholds in both panels", 16, "#35404B", "bold"))
    for i, (name, value) in enumerate(legend):
        x = 430 + i*175
        out.append(f'<rect x="{x}" y="644" width="26" height="22" fill="{PALETTES["qemu"][value]}" stroke="#CBD1D6"/>')
        out.append(label(x+36, 662, name, 16, "#4C5661"))
    out.append(label(81, 695, "This maps VM pages, not whole-host RAM. Linux file cache and disk images also consumed memory.", 17, "#4C5661"))
    out.append('</svg>')
    return "\n".join(out) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("output exists")
    args.output.write_text(draw(args.root))


if __name__ == "__main__":
    main()
