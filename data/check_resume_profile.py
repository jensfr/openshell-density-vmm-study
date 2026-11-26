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

"""Check the separate resume profiling dataset using only the standard library."""

import json
import math
from pathlib import Path
import statistics


def require(condition, message):
    if not condition:
        raise ValueError(message)


def stats(values):
    ordered = sorted(values)
    return {"count": len(values), "p50": statistics.median(values),
            "p95": ordered[math.ceil(0.95 * len(values)) - 1],
            "min": min(values), "max": max(values)}


def main():
    data = json.loads(Path(__file__).with_name("resume-profile.json").read_text())
    records = data["records"]
    expected_counts = {"rtw10": 20, "rcw05": 10, "rcc05": 10}
    if "rcw30" in data["aggregates"]:
        expected_counts.update(rcw30=60, rcc30=60, rcc31=2)
    require(set(data["aggregates"]) == set(expected_counts), "unexpected series")
    require(len(records) == sum(expected_counts.values()), "unprofiled run count")
    for field in ("kernel", "image", "probe", "disk"):
        require(len({row["assets_sha256"][field] for row in records}) == 1,
                f"guest asset differs: {field}")
    for series, expected in expected_counts.items():
        rows = [row for row in records if row["series"] == series]
        aggregate = data["aggregates"][series]
        require(len(rows) == aggregate["attempted"] == expected, f"count: {series}")
        require(sum(row["accepted"] for row in rows) == aggregate["accepted"], "accepted count")
        require(sum(not row["accepted"] for row in rows) == len(aggregate["excluded"]), "exclusion count")
        for row in rows:
            require(row["status"] == 0, "lifecycle did not pass")
            if not row["accepted"]:
                require(row["excluded"] == "host idle below 70%" and row["host_idle_percent"] < 70,
                        "unexpected exclusion")
                continue
            order = row["resume_order"]
            times = [order[key] for key in (
                "resume_start_ns", "resume_return_ns", "rpc_start_ns", "rpc_return_ns")]
            require(order["clock"] == "monotonic_ns" and times == sorted(times), "API order")
            require(abs((times[1] - times[0]) / 1e9 - row["resume_api_seconds"]) < 1e-9,
                    "API duration")
            require(row["host_idle_percent"] >= 70, "host-idle gate")
            for cached_file in row["snapshot_cache"].values():
                if row["cache"] == "cold-entry":
                    require(cached_file["resident_pages"] == 0, "snapshot is not cold")
                else:
                    require(cached_file["resident_data_pages"] == cached_file["data_pages"],
                            "snapshot data is not warm")
            require(row["instrumentation"] == aggregate["instrumentation"], "profile differs")
            require(not any(value for key, value in row["instrumentation"].items()
                            if key != "private-disk-cache"), "profiled timing")
            operations = {op["name"]: op for op in row["operations"]}
            require(set(operations) == {"initial_start", "checkpoint_1", "resume"}, "operations")
            for operation in operations.values():
                require(operation["completed"], "incomplete operation")
                for phase in operation["phases"]:
                    require(phase["completed"] and operation["start_ns"] <= phase["start_ns"]
                            <= phase["end_ns"] <= operation["end_ns"], "phase order")
            resume = operations["resume"]
            first = next(p for p in resume["phases"] if p["name"] == "first_sample")
            require(abs((first["end_ns"] - resume["start_ns"]) / 1e9
                        - row["first_response_seconds"]) < 0.001, "first-response boundary")
            if row["backend"] == "qemu":
                require(row["first_rpc_failures"] == 0, "first-RPC retry")
                require("virtio-net-device" in row["devices"] and
                        "virtio-balloon-device" in row["devices"], "QEMU device profile")
            else:
                require(row["device_api_paths"] == ["/drives/rootfs", "/drives/containers",
                                                     "/vsock", "/entropy"], "Firecracker device profile")
        for backend in ("qemu", "fc"):
            attempted = [row for row in rows if row["backend"] == backend]
            require(len(attempted) == expected // 2, "unpaired attempt count")
            subset = [row for row in attempted if row["accepted"]]
            for field in ("checkpoint_seconds", "first_response_seconds"):
                require(stats([row[field] for row in subset]) ==
                        aggregate["backends"][backend][field], f"aggregate: {field}")
            for field in ("resume_api_seconds", "resume_protocol_seconds", "agent_rpc_wait_seconds"):
                require(stats([row[field] for row in subset]) ==
                        aggregate["resume_parts"][backend][field], f"aggregate: {field}")
    for cache, comparison in data.get("paired_comparisons", {}).items():
        selected = {(row["series"], row["run"]) for row in comparison["selected_records"]}
        rows = [row for row in records if (row["series"], row["run"]) in selected]
        require(len(rows) == len(selected) == 60 and all(row["accepted"] for row in rows), "paired selection")
        keys = {(row["series"], row["iteration"]) for row in rows}
        require(len(keys) == comparison["paired_rounds"] == 30, "paired rounds")
        for key in keys:
            require({row["backend"] for row in rows if (row["series"], row["iteration"]) == key}
                    == {"qemu", "fc"}, "incomplete selected pair")
        for backend, fields in comparison["backends"].items():
            subset = [row for row in rows if row["backend"] == backend]
            require(all(row["cache"] == cache for row in subset), "comparison cache")
            for field, aggregate in fields.items():
                require(stats([row[field] for row in subset]) == aggregate, f"paired aggregate: {field}")
    profiles = data["diagnostic_profiles"]
    require(len(profiles["rst05-default-cache"]["cache_drop_calls"]) == 2, "default trace")
    require(not profiles["rsc01-private-cache"]["cache_drop_calls"], "private-cache trace")
    require(data["lifecycle"]["status"] == "passed", "lifecycle")
    for attempts in data["lifecycle"]["first_agent_rpc"].values():
        require(len(attempts) == 1 and attempts[0]["success"], "lifecycle RPC retry")
    policy = data["firecracker_cache_policy"]
    require(policy["default"] == "Unsafe" and policy["explicit_writeback"] == "Writeback", "cache defaults")
    require(not any(policy["restore_cache_discard_calls"].values()), "Firecracker cache discard")
    print(f"PASS: {len(records)} unprofiled runs, shared guest assets, API order, aggregates and diagnostic counts")


if __name__ == "__main__":
    main()
