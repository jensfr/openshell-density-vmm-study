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

"""Export the first QEMU agent-RPC timing without request or response bytes."""

import csv
import json
import re
from pathlib import Path

ROOT = Path("/var/home/core/qemu-lifecycle-20261121")
SERIES = {
    "rpco1": ("2s", False, 0),
    "rpco2": ("2s", False, 0),
    "rpco5": ("5s", False, 0),
    "rpcfast": ("200ms", False, 0),
    "rpcpr1": ("2s", True, 0),
    "rpcdl1": ("2s", False, 20),
}
FLOAT = r"[0-9]+(?:\.[0-9]+)?"


def event(block, name):
    match = re.search(rf"probe_(?:stage|io) {name} ({FLOAT}) ([0-9]+|true|false) (true|false)?", block)
    if not match:
        return None
    value = {"seconds": float(match.group(1))}
    if name in ("read", "write"):
        value["bytes"] = int(match.group(2))
        value["success"] = match.group(3) == "true"
    else:
        value["success"] = match.group(2) == "true"
    return value


def main():
    runs = []
    for series, (timeout, prime, delay_ms) in SERIES.items():
        with (ROOT / series / "status.tsv").open() as stream:
            for entry in csv.DictReader(stream, delimiter="\t"):
                directory = ROOT / entry["path"] / "resumed"
                timings = [json.loads(line) for line in
                           (directory / "probe-timings.jsonl").read_text().splitlines()]
                timings = [item for item in timings
                           if item.get("mode") == "rpc" and item.get("method") == "GetGuestDetails"]
                blocks = re.findall(r"GetGuestDetails exit=(?:0|1)\n.*?(?=GetGuestDetails exit=|\Z)",
                                    (directory / "probe-stages.log").read_text(), re.S)
                if len(blocks) != len(timings):
                    raise ValueError("attempt count mismatch")
                attempts = []
                for block, timing in zip(blocks, timings):
                    attempts.append({"success": timing["success"], "seconds": timing["seconds"],
                                     "connect": event(block, "connect"),
                                     "write": event(block, "write"),
                                     "read": event(block, "read"),
                                     "rpc": event(block, "rpc")})
                result = json.loads((ROOT / entry["path"] / "result.json").read_text())
                runs.append({"series": series, "run": Path(entry["path"]).name,
                             "timeout": timeout, "prime": prime, "delay_ms": delay_ms,
                             "status": int(entry["status"]),
                             "lifecycle": result["lifecycle"],
                             "first_response_seconds": result["first_response_seconds"],
                             "guest_dispatch_count": (directory / "console.log").read_text(
                                 errors="replace").count("get_guest_details"),
                             "attempts": attempts})
    print(json.dumps({"host": "virtlab2400", "runs": runs}, indent=2))


if __name__ == "__main__":
    main()
