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

"""Export demand-load counters and perf metadata without raw stack contents."""

import argparse
import json
from pathlib import Path
import re


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    data = json.loads((args.evidence / "summary.json").read_text())
    for row in data["runs"]:
        if row["perf_record"]:
            raise ValueError("CPU profile entered the control data")
        for read in row["reads"]:
            groups = {}
            for thread in read.pop("threads"):
                group = groups.setdefault(thread["name"], {})
                for key, value in thread.items():
                    if key not in ("name", "tid"):
                        group[key] = group.get(key, 0) + value
            read["thread_groups"] = groups
    (args.destination / "qemu-demand-profile.json").write_text(json.dumps(data, indent=2) + "\n")
    root = args.evidence / "perf-raw/dpf02"
    runs = json.loads((root / "perf-analysis/runs.json").read_text())
    exported = []
    functions = ("postcopy_ram_fault_thread", "qemu_ufd_copy_ioctl",
                 "qio_channel_preadv_all_eof", "kvm_vcpu_halt", "kvm_mmu_page_fault")
    for row in runs:
        name = row["run"]
        overall = (root / "perf-analysis" / f"{name}-overall.txt").read_text()
        if "exclude_guest = 1" not in overall:
            raise ValueError("perf guest-execution scope changed")
        lost = int(re.search(r"Total Lost Samples: (\d+)", overall)[1])
        if lost:
            raise ValueError("perf lost samples")
        log = (root / name / "resumed/perf.log").read_text()
        samples = int(re.search(r"\((\d+) samples\)", log)[1])
        stacks = (root / "perf-analysis" / f"{name}-stacks.txt").read_text()
        shares = {}
        for function in functions:
            matches = re.findall(r"^\s*(\d+\.\d+)%\s+\d+\.\d+%\s+[^\n]*\[.\]\s+"
                                 + re.escape(function) + r"\s", stacks, re.MULTILINE)
            if len(matches) != 1:
                raise ValueError(f"missing or ambiguous perf function: {function}")
            shares[function] = float(matches[0])
        exported.append({"cache": row["cache"], "state_checks": "passed",
            "samples": samples, "reported_lost_samples": lost,
            "host_idle_percent": row["host_idle_percent"],
            "assets_sha256": row["assets_sha256"],
            "first_reads_seconds": row["totals_by_repeat"]["1"]["seconds"],
            "repeat_reads_seconds": row["totals_by_repeat"]["2"]["seconds"],
            "reported_inclusive_share_percent": shares})
    result = {"format": 1, "scope": "separate QEMU CPU profiles; not timing controls",
        "tool": "perf 6.12.118", "event": "cpu-clock", "frequency_hz": 199,
        "clock": "CLOCK_MONOTONIC", "user_stack_bytes": 8192,
        "exclude_guest": True,
        "interpretation": "Inclusive shares overlap and must not be added. CPU samples do not measure blocked time.",
        "raw_archive_sha256": "62aa604fd574f0b93f519658033f721f8a8c615feedf698d04bcb01d11aae382",
        "runs": exported}
    (args.destination / "qemu-demand-perf.json").write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
