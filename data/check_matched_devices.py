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

"""Check the matched-device dataset using only the standard library."""

import json
from pathlib import Path

from check_resume_profile import require, stats


def main():
    data = json.loads(Path(__file__).with_name("matched-devices.json").read_text())
    rows = data["records"]
    indexed = {(row["series"], row["run"]): row for row in rows}
    require(len({(row["series"], row["run"]) for row in rows}) == len(rows), "duplicate run")
    for name in ("kernel", "image", "probe", "disk"):
        require(len({row["assets_sha256"][name] for row in rows}) == 1, f"guest asset: {name}")
    for row in rows:
        require(row["status"] == 0, "failed lifecycle")
        require(row["memory_mib"] == 1536 and row["working_set_mib"] == 1024, "guest size")
        require(row["accepted"] == (row["host_idle_percent"] >= 70), "host-idle selection")
        if not row["accepted"]:
            require(row["excluded"] == "host idle below 70%", "unexpected rejection")
        else:
            require(row["device_profile"] == data["devices"]["name"], "device profile")
            if row["backend"] == "qemu":
                require(row["first_rpc_failures"] == 0, "QEMU first-RPC retry")
        for member in row["snapshot_cache"].values():
            require(member["resident_pages"] == 0 if row["cache"] == "cold-entry" else
                    member["resident_data_pages"] == member["data_pages"], "cache state")
    for cache, aggregate in data["timings"].items():
        subset = [row for row in rows if row["series"] in aggregate["series"]]
        require(len(subset) == aggregate["attempted"], "timing run count")
        accepted = [row for row in subset if row["accepted"]]
        pairs = {(row["series"], row["iteration"]) for row in accepted
                 if {partner["backend"] for partner in accepted
                     if (partner["series"], partner["iteration"]) ==
                     (row["series"], row["iteration"])} == {"qemu", "fc"}}
        require(len(pairs) == aggregate["paired_rounds"] == 30, "timing pair count")
        for backend, fields in aggregate["paired_backends"].items():
            selected = [row for row in accepted if row["backend"] == backend
                        and (row["series"], row["iteration"]) in pairs]
            require(len(selected) == fields["accepted"] == 30, "selected backend count")
            require(all(row["cache"] == cache for row in selected), "timing cache")
            for field, expected in fields.items():
                if field != "accepted":
                    require(stats([row[field] for row in selected]) == expected, f"timing: {field}")
    for cache, aggregate in data["idle"].items():
        require(len(aggregate["runs"]) == 10 and aggregate["paired_rounds"] == 5, "memory pilot count")
        pairs = {}
        for row in aggregate["runs"]:
            source = indexed[(row["series"], row["run"])]
            require(source["accepted"] and source["cache"] == cache, "memory source selection")
            require(all(source[key] == value for key, value in row.items() if key != "points"),
                    "memory source record differs")
            pair = pairs.setdefault((row["series"], row["iteration"]), [])
            pair.append(row["backend"])
            require([point["scheduled_seconds"] for point in row["points"]] ==
                    [0, 0.25, 1, 5, 30], "observation times")
            require(all(point["seconds_after_response"] >= point["scheduled_seconds"]
                        and point["sample_seconds"] > 0 for point in row["points"]),
                    "observation timing")
            require(row["full_response_seconds"] > row["first_response_seconds"] + 30,
                    "full read before observation ended")
        require(len(pairs) == 5 and all(sorted(pair) == ["fc", "qemu"]
                                       for pair in pairs.values()), "memory pairs")
        for backend, group in aggregate["backends"].items():
            selected = [row for row in aggregate["runs"] if row["backend"] == backend]
            require(len(selected) == group["runs"] == 5, "memory backend count")
            require(all(row["accepted"] and row["cache"] == cache for row in rows
                        if row["series"] in aggregate["series"]), "memory validation")
            for offset, fields in group["samples"].items():
                points = [point for row in selected for point in row["points"]
                          if point["scheduled_seconds"] == float(offset)]
                for field, expected in fields.items():
                    if field == "migration_statuses":
                        require([point["migration_status"] for point in points] == expected,
                                "migration states")
                    else:
                        require(stats([point[field] for point in points]) == expected, f"memory: {field}")
    print(f"PASS: {len(rows)} runs; 30 timing pairs and five memory pairs per cache condition")


if __name__ == "__main__":
    main()
