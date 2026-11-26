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

"""Print host-side run measurements without guest data or file contents."""

import csv
import json
import re
from pathlib import Path

ROOT = Path("/var/home/core/qemu-lifecycle-20261121")
STATUS_SERIES = (
    "fmw30", "fmw05", "fmc35", "chw35", "chc35",
    "first-w30a", "first-c30a",
    "kata-series-match30a", "kata-series-oci30a",
    "qemu-migration-qm30b",
    "diff-w30b", "diff-c30b", "diff-lw30", "diff-lc30",
    "diff-fp30c", "diff-fp3c", "prm35b", "efr35", "gtw30", "gtc30",
)
CACHE_SERIES = ("cache-d2", "cache-c1")
NAME = re.compile(r"[A-Za-z0-9_.-]+\Z")
CACHE_RUN = re.compile(r"r[0-9]+-(full|verity)-(warm|cold)\.json\Z")


def safe_name(value):
    if not isinstance(value, str) or not NAME.fullmatch(value):
        raise ValueError("unexpected label")
    return value


def idle_percent(samples):
    if len(samples) < 2:
        return None
    start = samples[0].get("host", {}).get("cpu_ticks")
    end = samples[-1].get("host", {}).get("cpu_ticks")
    if not start or not end:
        return None
    delta = [new - old for old, new in zip(start[:8], end[:8])]
    return 100 * delta[3] / sum(delta) if sum(delta) > 0 else None


def phases(items):
    return [{"name": safe_name(item["name"]), "seconds": item["seconds"],
             "completed": item["completed"]} for item in items]


def operations(items):
    return [{"name": safe_name(item["name"]), "seconds": item["seconds"],
             "completed": item["completed"], "phases": phases(item["phases"])}
            for item in items]


def status_run(series, entry):
    relative = Path(entry["path"])
    directory = (ROOT / relative).resolve()
    if not directory.is_relative_to(ROOT.resolve()):
        raise ValueError("run path outside source")
    status = int(entry["status"])
    run = {"series": series,
           "run": safe_name(entry.get("name") or directory.name),
           "iteration": int(entry["iteration"]) if "iteration" in entry else None,
           "backend": safe_name(entry.get("backend", "fc" if series.startswith("diff-") else "qemu")),
           "profile": safe_name(entry["profile"]) if "profile" in entry else None,
           "status": status}
    result_file = directory / "result.json"
    report_file = directory / "measurements.json"
    if not result_file.is_file() or not report_file.is_file():
        run["accepted"] = False
        run["excluded"] = "result or measurements missing"
        return run
    result = json.loads(result_file.read_text())
    report = json.loads(report_file.read_text())
    samples = report.get("resource_samples", [])
    lifecycle = result.get("repeated_checkpoint") if run["backend"] == "ch" and series.startswith("kata-series-") else result.get("lifecycle")
    run.update(lifecycle=safe_name(lifecycle or "unknown"),
               resources_complete=report.get("resources_complete"),
               host_idle_percent=idle_percent(samples),
               memory_peak_bytes=max((sample.get("cgroup", {}).get("memory_peak_bytes", 0)
                                      for sample in samples), default=0),
               operations=operations(report.get("operations", [])))
    for field in ("checkpoint_seconds", "first_response_seconds", "full_response_seconds"):
        if field in result:
            run[field] = result[field]
    if status:
        run["excluded"] = "run failed"
    elif run["lifecycle"] != "passed":
        run["excluded"] = "lifecycle failed"
    elif not run["resources_complete"] or run["host_idle_percent"] is None:
        run["excluded"] = "resource sample incomplete"
    elif run["host_idle_percent"] < 70:
        run["excluded"] = "host idle below 70%"
    elif any(not item["completed"] or any(not phase["completed"] for phase in item["phases"])
             for item in run["operations"]):
        run["excluded"] = "operation incomplete"
    run["accepted"] = "excluded" not in run
    if series in ("fmw30", "fmw05", "fmc35", "prm35b", "efr35", "gtw30", "gtc30") and run["backend"] == "qemu":
        attempts_file = directory / "resumed" / "probe-timings.jsonl"
        if attempts_file.is_file():
            attempts = [json.loads(line) for line in attempts_file.read_text().splitlines()]
            run["first_agent_rpc"] = [
                {"seconds": attempt["seconds"], "success": attempt["success"]}
                for attempt in attempts
                if attempt.get("mode") == "rpc" and attempt.get("method") == "GetGuestDetails"
            ]
            if series in ("prm35b", "efr35"):
                run["vsock_prime"] = [
                    {"seconds": attempt["seconds"], "success": attempt["success"]}
                    for attempt in attempts if attempt.get("mode") == "connect-only"
                ]
        order_file = directory / "resumed" / "vsock-order.json"
        if order_file.is_file():
            order = json.loads(order_file.read_text())
            run["qmp_cont_seconds"] = (order["cont_return_ns"] - order["cont_start_ns"]) / 1e9
    if series in ("gtw30", "gtc30"):
        experiment = json.loads((directory / "experiment.json").read_text())
        run["assets_sha256"] = experiment["contract"]["assets"]
        run["memory_mib"] = experiment["memory_mib"]
        run["vcpus"] = experiment["contract"]["vcpus"]
        run["working_set_mib"] = experiment["working_set_mib"]
        run["cache"] = experiment["cache"]
        if run["backend"] == "qemu":
            run["vsock_prime_enabled"] = (ROOT / series / "vsock-prime.txt").read_text().strip() == "1"
    return run


def cache_runs(series):
    for backend in ("qemu", "ch", "fc"):
        directory = ROOT / series / backend
        if not directory.is_dir():
            continue
        for path in sorted(directory.iterdir()):
            if not CACHE_RUN.fullmatch(path.name):
                continue
            record = json.loads(path.read_text())
            yield {"series": series, "run": safe_name(path.stem),
                   "backend": backend, "arm": safe_name(record["arm"]),
                   "status": 0, "accepted": record["accepted"],
                   "excluded": None if record["accepted"] else "host idle below 70%",
                   "seconds": record["seconds"],
                   "host_idle_percent": record["host_idle_percent"],
                   "phases": phases(record["phases"])}


def main():
    for series in STATUS_SERIES:
        with (ROOT / series / "status.tsv").open() as stream:
            for entry in csv.DictReader(stream, delimiter="\t"):
                print(json.dumps(status_run(series, entry), sort_keys=True))
    for series in CACHE_SERIES:
        for run in cache_runs(series):
            print(json.dumps(run, sort_keys=True))


if __name__ == "__main__":
    main()
