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

"""Draw the study's measured progression using ReportLab and stored results."""

import json
from pathlib import Path

from reportlab.graphics import renderPDF, renderSVG
from reportlab.graphics.charts.lineplots import LinePlot
from reportlab.graphics.shapes import Circle, Drawing, Line, Rect, String
from reportlab.lib.colors import HexColor

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
BLUE = HexColor("#1261a0")
ORANGE = HexColor("#b64e10")
INK = HexColor("#152a3b")
GRAY = HexColor("#506270")
PALE = HexColor("#f0f4f7")
GREEN = HexColor("#126149")


def read(name):
    return json.loads((DATA / name).read_text())


def series(name):
    data = read(name)
    return {key: data["backends"][key]["first_response_seconds"]["p95"]
            for key in ("qemu", "fc")}


def collect():
    latest = read("resume-profile.json")["paired_comparisons"]
    stages = []
    for title, prefix in (("Run while RAM loads", "matched-fast"),
                          ("Repair reset order", "qemu-reset-gate")):
        stages.append({"change": title,
                       "warm": series(f"{prefix}-warm.json"),
                       "cold": series(f"{prefix}-cold.json")})
    stages.append({"change": "Keep private disk cache", **{
        label: {key: latest[source]["backends"][key]
                ["first_response_seconds"]["p95"] for key in ("qemu", "fc")}
        for label, source in (("warm", "warm"), ("cold", "cold-entry"))}})
    return {"date": "2026-11-26", "metric": "first_response_seconds",
            "statistic": "p95", "units": "seconds", "stages": stages,
            "sources": ["matched-fast-warm.json", "matched-fast-cold.json",
                        "qemu-reset-gate-warm.json", "qemu-reset-gate-cold.json",
                        "resume-profile.json"],
            "limits": ["Separate series, not additive speedups.",
                       "Device and guest disk-flush policies differ.",
                       "Synthetic 64 KiB check, not a real OpenShell action."]}


def text(drawing, x, y, value, size=14, color=INK, bold=False):
    drawing.add(String(x, y, value, fontSize=size, fillColor=color,
                       fontName="Helvetica-Bold" if bold else "Helvetica"))


def box(drawing, x, y, width, height, fill=PALE):
    drawing.add(Rect(x, y, width, height, rx=10, ry=10,
                     fillColor=fill, strokeColor=None))


def plot(drawing, stages, cache, x, y, width, height, maximum, step):
    chart = LinePlot()
    chart.x, chart.y, chart.width, chart.height = x, y, width, height
    chart.data = [[(i, stage[cache][key]) for i, stage in enumerate(stages)]
                  for key in ("qemu", "fc")]
    chart.xValueAxis.valueMin = -0.15
    chart.xValueAxis.valueMax = 2.15
    chart.xValueAxis.valueSteps = [0, 1, 2]
    chart.xValueAxis.labelTextFormat = lambda v: str(int(v) + 1)
    chart.xValueAxis.labels.fontSize = 13
    chart.yValueAxis.valueMin = 0
    chart.yValueAxis.valueMax = maximum
    chart.yValueAxis.valueStep = step
    chart.yValueAxis.labelTextFormat = "%.2f" if cache == "warm" else "%.1f"
    chart.yValueAxis.labels.fontSize = 11
    chart.yValueAxis.visibleGrid = True
    chart.yValueAxis.gridStrokeColor = HexColor("#dce4e9")
    chart.xValueAxis.strokeColor = chart.yValueAxis.strokeColor = GRAY
    for i, color in enumerate((BLUE, ORANGE)):
        chart.lines[i].strokeColor = color
        chart.lines[i].strokeWidth = 3 if i == 0 else 2
    drawing.add(chart)
    for i, stage in enumerate(stages):
        px = x + (i + 0.15) / 2.3 * width
        for key, color in (("qemu", BLUE), ("fc", ORANGE)):
            value = stage[cache][key]
            py = y + value / maximum * height
            drawing.add(Circle(px, py, 4.5, fillColor=color, strokeColor=None))
            offset = 13 if key == "qemu" else -22
            text(drawing, px - 19, py + offset, f"{value:.3f}", 13, color, True)


def draw(data):
    d = Drawing(1280, 1050)
    d.add(Rect(0, 0, 1280, 1050, fillColor=HexColor("#ffffff"), strokeColor=None))
    text(d, 45, 1005, "How QEMU got closer to Firecracker", 30, bold=True)
    text(d, 45, 975, "Save the application, end its VM process, then restore and check a small response.", 16, GRAY)

    box(d, 45, 850, 555, 98)
    text(d, 62, 925, "FIRST PROOF: SMALL 512 MiB VM", 12, GRAY, True)
    text(d, 62, 895, "QEMU: about 0.99 s warm", 22, bold=True)
    text(d, 62, 870, "Three functional runs. Smaller workload; no Firecracker comparison.", 12, GRAY)
    box(d, 620, 850, 615, 98)
    text(d, 638, 925, "THEN: 1 GiB OF APPLICATION DATA, OLD STORAGE PATHS", 12, GRAY, True)
    text(d, 638, 897, "QEMU p95: 1.865 s warm / 3.535 s cold", 18, BLUE, True)
    text(d, 638, 872, "Firecracker: 0.266 / 0.778 s. Different disks; not a fair final comparison.", 12, GRAY)
    text(d, 45, 823, "The setup changed here. Earlier numbers are context, not points on the lines below.", 13, GRAY)
    d.add(Line(45, 808, 1235, 808, strokeColor=HexColor("#c7d1d9"), strokeDashArray=[4, 4]))

    text(d, 45, 773, "SAME VM SOFTWARE AND CONTAINER DISK: THREE STAGES", 17, bold=True)
    text(d, 45, 748, "Seconds to first 64 KiB response, p95. Lower is faster. Panels use different vertical scales.", 13, GRAY)
    for x, color, label in ((905, BLUE, "QEMU"), (1055, ORANGE, "Firecracker")):
        d.add(Line(x, 776, x + 30, 776, strokeColor=color, strokeWidth=3))
        text(d, x + 39, 770, label, 14, color, True)

    text(d, 80, 710, "Snapshot files already in host RAM (warm)", 16, bold=True)
    text(d, 720, 710, "Snapshot files absent from host cache (cold)", 16, bold=True)
    plot(d, data["stages"], "warm", 80, 417, 475, 255, 1.0, 0.25)
    plot(d, data["stages"], "cold", 720, 417, 475, 255, 4.0, 1.0)
    text(d, 80, 377, "Stage number", 12, GRAY)
    text(d, 720, 377, "Stage number", 12, GRAY)

    cards = [
        (45, "1. Run before all RAM loads", [
            "QEMU Fast Snapshot Load + common disk.",
            "Warm response improves, but the first",
            "cold request often waits two seconds."]),
        (450, "2. Repair connection reset order", [
            "VM logs: reset closes the new connection.",
            "Experimental patch removes observed retries.",
            "Cold p95 falls from 3.563 to 1.574 s."]),
        (855, "3. Keep the private disk cache", [
            "Tracing finds about 190 ms of cache discard.",
            "Existing option cuts median resume command",
            "from 180 to 20 ms. Warm p95 reaches 0.614 s."]),
    ]
    for x, title, lines in cards:
        box(d, x, 205, 380, 138, HexColor("#eef5fb"))
        text(d, x + 15, 315, title, 15, BLUE, True)
        for i, line in enumerate(lines):
            text(d, x + 15, 286 - 24 * i, line, 12)

    text(d, 45, 170, "NOW: cold times are close; Firecracker is still faster warm. Complete checkpoint saves still take about five seconds.", 15, GREEN, True)
    text(d, 45, 135, "p95: at least 95% of selected measured runs finished by this time. These are separate series, not additive speedups.", 12, GRAY)
    text(d, 45, 113, "Stage 1: warm 35 QEMU / 34 Firecracker runs; cold 35 each. Stages 2 and 3: 30 complete accepted pairs per condition.", 12, GRAY)
    text(d, 45, 91, "Devices and disk-write completion rules still differ. No real OpenShell request or memory-capacity test yet.", 12, GRAY)
    text(d, 45, 55, "Private study | 26 November 2026 | Source measurements and regeneration script: data/ | Details: RESULTS.md", 11, GRAY)
    return d


def main():
    data = collect()
    (DATA / "progress.json").write_text(json.dumps(data, indent=2) + "\n")
    drawing = draw(data)
    renderPDF.drawToFile(drawing, str(ROOT / "progress.pdf"))
    renderSVG.drawToFile(drawing, str(ROOT / "progress.svg"))
    print("Created progress.pdf, progress.svg and data/progress.json")


if __name__ == "__main__":
    main()
