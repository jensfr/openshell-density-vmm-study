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

"""Check exported lifecycle counters; raw hashes were checked before export."""

import json
from pathlib import Path

from check_resume_profile import require


def main():
    rows = json.loads(Path(__file__).with_name("deferred-load.json").read_text())["runs"]
    require(len(rows) == 4, "expected four pilot lifecycles")
    require({(row["mode"], row["cache"]) for row in rows} == {
        (mode, cache) for mode in ("deferred", "eager-control")
        for cache in ("warm", "cold-entry")}, "missing loading/cache control")
    for name in ("qemu", "kernel", "image", "disk", "probe", "qboot"):
        require(len({row["assets_sha256"][name] for row in rows}) == 1, f"asset differs: {name}")
    for row in rows:
        require(row["lifecycle"] == "passed" and all(row["checks"].values()), "lifecycle check")
        require(row["memory_limit_events"] == 0 and row["swap"] is False, "memory constraint")
        require(0 < row["runner_peak_memory_bytes"] < row["runner_memory_max_bytes"], "memory budget")
        require(row["full_read_method"] == "verified growing prefixes", "validation method")
        require(row["checkpoint_2_seconds"] > row["checkpoint_2_drain_seconds"] > 0, "drain timer")
        require(row["termination_returncode"] in (0, -15), "forced process cleanup")
        require(set(row["restores"]) == {"resumed", "generation-2", "terminated", "retry"}, "restores")
        for name, restore in row["restores"].items():
            points = restore["points"]
            require([point["scheduled_seconds"] for point in points] == [0, 0.25, 1, 5, 30], "samples")
            require(all(point["vmm_pss_kib"] > 0 and point["collection_seconds"] > 0
                        for point in points), "memory observation")
            if row["mode"] == "deferred":
                require(all(point["migration_status"] == "postcopy-active" for point in points), "deferred state")
            else:
                require(points[-1]["migration_status"] == "completed", "eager state")
            if name in ("generation-2", "retry"):
                reads = restore["prefix_reads"]
                require([read["prefix_mib"] for read in reads] == [64, 128, 256, 512, 768, 1024], "prefixes")
                require(restore["full_check_seconds"] >= sum(read["seconds"] for read in reads), "read timers")
    print("Checked four lifecycles, 16 restores and eight full RAM validations.")


if __name__ == "__main__":
    main()
