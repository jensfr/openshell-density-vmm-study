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

"""Check the four exported pilots and print their individual measurements."""

import json
import math
from pathlib import Path


def require(condition, message):
    if not condition:
        raise ValueError(message)


def main():
    data = json.loads(Path(__file__).with_name("file-mapping.json").read_text())
    runs = data["runs"]
    require(len(runs) == 4 and {(r["backend"], r["cache"]) for r in runs} ==
            {(b, c) for b in ("qemu", "fc") for c in ("warm", "cold-entry")}, "pilot set differs")
    for asset in ("kernel", "image", "disk", "probe"):
        require(len({r["assets_sha256"][asset] for r in runs}) == 1, "guest assets differ")
    print("backend cache first_response_s first_reads_s repeat_reads_s pss_30s_mib save_1_s save_2_s")
    for run in runs:
        require(run["state_checks"]["lifecycle"] == "passed", "failed lifecycle")
        require(run["host_idle_percent"] >= 70, "host load rule failed")
        phases = run["operations"]["restore"]["phases"]
        first = next(p for p in phases if p["name"] == "first_sample")
        # Operation entry precedes its first phase by a few microseconds.
        phase_time = (first["end_ns"] - phases[0]["start_ns"]) / 1e9
        require(0 <= run["first_response_seconds"] - phase_time < 0.001, "first response differs")
        for repeat, key in (("first", "first_prefix_sequence_seconds"),
                            ("repeat", "repeat_prefix_sequence_seconds")):
            require(math.isclose(sum(p[f"{repeat}_seconds"] for p in run["reads"]),
                                 run[key], abs_tol=1e-9), "prefix total differs")
        samples = run["idle_samples"]
        require([p["scheduled_seconds"] for p in samples] == [0, 0.25, 1, 5, 30], "idle samples differ")
        require(samples[-1]["vmm_pss_kib"] / 1024 == run["pss_30s_mib"], "PSS differs")
        if run["backend"] == "qemu":
            for key in ("zero_pages_verified", "independent_clone_writes", "second_save_before_full_read",
                        "second_restore_file_mapped", "source_destroyed"):
                require(run["state_checks"][key] is True, "QEMU lifecycle proof missing")
            require(run["checkpoint_2_seconds"] == run["operations"]["checkpoint_2"]["seconds"],
                    "second checkpoint differs")
        print(run["backend"], run["cache"], *(f"{run[k]:.3f}" for k in
              ("first_response_seconds", "first_prefix_sequence_seconds", "repeat_prefix_sequence_seconds",
               "pss_30s_mib", "checkpoint_1_seconds")),
              "n/a" if run["checkpoint_2_seconds"] is None else f"{run['checkpoint_2_seconds']:.3f}")


if __name__ == "__main__":
    main()
