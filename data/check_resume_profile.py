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
    require(len(records) == 40, "expected 40 unprofiled runs")
    for field in ("kernel", "image", "probe", "disk"):
        require(len({row["assets_sha256"][field] for row in records}) == 1,
                f"guest asset differs: {field}")
    for series, expected in (("rtw10", 20), ("rcw05", 10), ("rcc05", 10)):
        rows = [row for row in records if row["series"] == series]
        aggregate = data["aggregates"][series]
        require(len(rows) == aggregate["accepted"] == expected, f"count: {series}")
        require(not aggregate["excluded"], f"excluded runs: {series}")
        for row in rows:
            require(row["accepted"] and row["status"] == 0, "run did not pass")
            order = row["resume_order"]
            times = [order[key] for key in (
                "resume_start_ns", "resume_return_ns", "rpc_start_ns", "rpc_return_ns")]
            require(order["clock"] == "monotonic_ns" and times == sorted(times), "API order")
            require(abs((times[1] - times[0]) / 1e9 - row["resume_api_seconds"]) < 1e-9,
                    "API duration")
            require(row["host_idle_percent"] >= 70, "host-idle gate")
            require(not any(value for key, value in row["instrumentation"].items()
                            if key != "private-disk-cache"), "profiled timing")
            if row["backend"] == "qemu":
                require(row["first_rpc_failures"] == 0, "first-RPC retry")
        for backend in ("qemu", "fc"):
            subset = [row for row in rows if row["backend"] == backend]
            require(len(subset) == expected // 2, "unpaired series")
            for field in ("checkpoint_seconds", "first_response_seconds"):
                require(stats([row[field] for row in subset]) ==
                        aggregate["backends"][backend][field], f"aggregate: {field}")
            for field in ("resume_api_seconds", "resume_protocol_seconds", "agent_rpc_wait_seconds"):
                require(stats([row[field] for row in subset]) ==
                        aggregate["resume_parts"][backend][field], f"aggregate: {field}")
    profiles = data["diagnostic_profiles"]
    require(len(profiles["rst05-default-cache"]["cache_drop_calls"]) == 2, "default trace")
    require(not profiles["rsc01-private-cache"]["cache_drop_calls"], "private-cache trace")
    require(data["lifecycle"]["status"] == "passed", "lifecycle")
    for attempts in data["lifecycle"]["first_agent_rpc"].values():
        require(len(attempts) == 1 and attempts[0]["success"], "lifecycle RPC retry")
    print("PASS: 40 unprofiled runs, shared guest assets, API order, aggregates and diagnostic counts")


if __name__ == "__main__":
    main()
