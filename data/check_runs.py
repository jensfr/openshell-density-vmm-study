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

"""Check published run counts and headline p95 values against the aggregates."""

import json
import math
import statistics
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).parent


def read(name):
    return json.loads((ROOT / name).read_text())


def p95(values):
    values = sorted(values)
    return values[math.ceil(0.95 * len(values)) - 1]


def main():
    runs = [json.loads(line) for line in (ROOT / "runs.jsonl").read_text().splitlines()]
    assert len(runs) == 1433
    assert len({(run["series"], run["backend"], run["run"]) for run in runs}) == len(runs)
    assert all(run["status"] == 0 for run in runs)
    groups = {
        "matched-fast-warm.json": ("fmw30", "fmw05"),
        "matched-fast-cold.json": ("fmc35",),
        "matched-fast-ch-warm.json": ("chw35",),
        "matched-fast-ch-cold.json": ("chc35",),
        "qemu-prime-cold.json": ("prm35b",),
        "qemu-early-full-cold.json": ("efr35",),
    }
    for name, series in groups.items():
        aggregate = read(name)
        selected = [run for run in runs if run["series"] in series]
        assert len(selected) == aggregate["attempted"]
        accepted = [run for run in selected if run["accepted"]]
        assert len(accepted) == aggregate["accepted"]
        for backend, stats in aggregate["backends"].items():
            matching = [run for run in accepted if run["backend"] == backend]
            assert len(matching) == stats["accepted"]
            fields = ("checkpoint_seconds", "first_response_seconds", "full_response_seconds") \
                if name == "qemu-early-full-cold.json" else \
                ("checkpoint_seconds", "first_response_seconds")
            for field in fields:
                assert abs(p95([run[field] for run in matching]) - stats[field]["p95"]) < 1e-8

    for name, series in (("matched-small-oci.json", "kata-series-match30a"),
                         ("earlier-oci.json", "kata-series-oci30a")):
        aggregate = read(name)
        selected = [run for run in runs if run["series"] == series]
        assert len(selected) == aggregate["total_runs"]
        assert sum(run["accepted"] for run in selected) == aggregate["accepted_runs"]
        for backend, stats in aggregate["backends"].items():
            assert sum(run["accepted"] and run["backend"] == backend for run in selected) == stats["accepted"]

    selected = [run for run in runs if run["series"] == "qemu-migration-qm30b"]
    aggregate = read("qemu-formats.json")
    assert len(selected) == aggregate["total_runs"]
    assert sum(run["accepted"] for run in selected) == aggregate["accepted_runs"]
    for profile, stats in aggregate["profiles"].items():
        assert sum(run["accepted"] and run["profile"] == profile for run in selected) == stats["accepted"]

    for name, series in (("first-use-warm.json", "first-w30a"),
                         ("first-use-cold.json", "first-c30a")):
        aggregate = read(name)
        selected = [run for run in runs if run["series"] == series]
        assert len(selected) == aggregate["runs"]
        assert sum(run["accepted"] for run in selected) == aggregate["accepted"]

    diff = {"firecracker-diff-packed-warm.json": ("diff-w30b",),
            "firecracker-diff-packed-cold.json": ("diff-c30b",),
            "firecracker-diff-warm.json": ("diff-lw30",),
            "firecracker-diff-cold.json": ("diff-lc30",),
            "firecracker-diff-fp30c.json": ("diff-fp30c",),
            "firecracker-diff-fastpoll-cold.json": ("diff-fp30c", "diff-fp3c")}
    for name, series in diff.items():
        aggregate = read(name)
        selected = [run for run in runs if run["series"] in series]
        assert len(selected) == aggregate["runs"]
        assert sum(run["accepted"] for run in selected) == aggregate["accepted"]

    cache = read("verified-cache.json")
    for backend, aggregate in cache.items():
        selected = [run for run in runs if run["series"] in ("cache-d2", "cache-c1")
                    and run["backend"] == backend]
        assert len(selected) == aggregate["attempted"]
        assert sum(run["accepted"] for run in selected) == aggregate["accepted"]
        for arm, stats in aggregate["arms"].items():
            matching = [run["seconds"] for run in selected if run["accepted"] and run["arm"] == arm]
            assert abs(p95(matching) - stats["seconds"]["p95"]) < 1e-8

    cold_pairs = defaultdict(dict)
    for run in runs:
        if run["series"] == "fmc35" and run["accepted"]:
            cold_pairs[run["iteration"]][run["backend"]] = run
    assert len(cold_pairs) == 35
    assert all(set(pair) == {"qemu", "fc"} for pair in cold_pairs.values())
    def has_timeout(pair):
        return any(not attempt["success"] and attempt["seconds"] >= 1.9
                   for attempt in pair["qemu"]["first_agent_rpc"])

    timed_out = [pair for pair in cold_pairs.values() if has_timeout(pair)]
    answered = [pair for pair in cold_pairs.values() if not has_timeout(pair)]
    assert len(timed_out) == 22 and len(answered) == 13
    for group, response, delay in ((timed_out, 3.468, 2.033),
                                   (answered, 1.474, 0.075)):
        assert round(statistics.median(pair["qemu"]["first_response_seconds"]
                                       for pair in group), 3) == response
        assert round(statistics.median(pair["qemu"]["first_response_seconds"]
                                       - pair["fc"]["first_response_seconds"]
                                       for pair in group), 3) == delay

    primed = [run for run in runs if run["series"] == "prm35b" and run["backend"] == "qemu"]
    assert len(primed) == 35 and all(run["accepted"] for run in primed)
    assert all(len(run["vsock_prime"]) == 1 and run["vsock_prime"][0]["success"]
               for run in primed)
    assert sum(not attempt["success"] for run in primed
               for attempt in run["first_agent_rpc"]) == 3
    assert not any(not attempt["success"] and attempt["seconds"] >= 1.9
                   for run in primed for attempt in run["first_agent_rpc"])

    early = [run for run in runs if run["series"] == "efr35"]
    assert len(early) == 70 and all(run["accepted"] for run in early)
    assert all(run["first_response_seconds"] < run["full_response_seconds"]
               for run in early)
    assert all(len(run["vsock_prime"]) == 1 and run["vsock_prime"][0]["success"]
               for run in early if run["backend"] == "qemu")
    for run in early:
        if run["backend"] == "qemu":
            resume = next(op for op in run["operations"] if op["name"] == "resume")
            phases = [phase["name"] for phase in resume["phases"]]
            assert phases.index("full_ram_check") < phases.index("background_ram_load")

    gate = read("qemu-vsock-reset-gate.json")["runs"]
    assert len(gate) == 11
    for run in gate:
        assert run["status"] == 0 and run["trace_ready"]
        assert run["settings"]["prime"] == "0" and run["settings"]["delay_ms"] == "0"
        assert run["settings"]["retry_timeout"] == "2s"
        assert len(run["attempts"]) == 1 and run["attempts"][0]["success"]
        assert run["reset_minus_first_request_seconds"] < 0
        assert run["assets_sha256"]["qemu"] == "4063b57d8c82d8feb13f50df084302c92b922b3fe4746ce0ec1bafb9ac660f7b"
    held = [run for run in gate if "held_source_connection" in run]
    assert len(held) == 1
    control = held[0]
    port = control["held_source_connection"]["host_port"]
    source = control["source_events"]
    index = next(i for i, event in enumerate(source)
                 if event["event"] == "virtio_transport_recv_pkt"
                 and event.get("op") == "REQUEST" and event.get("src_port") == port)
    connected = next(event for event in source[index + 1:] if event["event"] == "connected")
    reset = next(event for event in control["events"] if event["event"] == "reset_socket"
                 and event["socket_address_id"] == connected["socket_address_id"])
    request = next(event for event in control["events"] if event["event"] == "virtio_transport_recv_pkt"
                   and event.get("op") == "REQUEST")
    assert reset["guest_seconds"] < request["guest_seconds"]

    excluded = Counter(run["excluded"] for run in runs if not run["accepted"])
    print(f"Checked {len(runs)} runs; {sum(run['accepted'] for run in runs)} accepted; "
          f"exclusions: {dict(excluded)}")
    print(f"Cold QEMU first RPC: {len(timed_out)} two-second timeouts, "
          f"{len(answered)} without that timeout")
    print("Primed cold QEMU first RPC: 0 two-second timeouts in 35 runs")
    print("Direct full read: 35 cold QEMU/Firecracker pairs checked")
    print("Private reset gate: 11 first-call successes; old source socket reset before new connection")


if __name__ == "__main__":
    main()
