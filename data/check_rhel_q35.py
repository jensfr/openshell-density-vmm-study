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

"""Check the packaged RHEL q35 smoke-test export and print its table."""

import json
from pathlib import Path

from check_file_mapping import require


def main():
    data = json.loads(Path(__file__).with_name("rhel-q35.json").read_text())
    runs = data["runs"]
    require(len(runs) == 2 and {(r["machine_profile"], r["cache"]) for r in runs} ==
            {(m, c) for m in ("rhel-q35",) for c in ("warm", "cold-entry")}, "run set differs")
    for asset in ("qemu", "kernel", "image", "disk", "probe", "bios", "pvh", "kvmvapic", "loader", "libraries"):
        require(len({r["assets_sha256"][asset] for r in runs}) == 1, "shared asset differs")
    require(data["package"] == "qemu-kvm-core-10.1.0-17.el9_8.5.x86_64" and
            data["experimental_qemu_patch"] is False, "package identity differs")
    print("machine cache first_response_s pss_30s_mib save_1_s save_2_s")
    for run in runs:
        require(run["state_checks"]["lifecycle"] == "passed" and run["host_idle_percent"] >= 70,
                "state or host-load check failed")
        for key in ("full_ram_verified", "zero_pages_verified", "independent_clone_writes",
                    "second_save_before_full_read", "second_restore_file_mapped", "source_destroyed"):
            require(run["state_checks"][key] is True, "lifecycle proof missing")
        require(len(run["reconnection_traces"]) == 5 and all(
                t["rpc_attempts"] == 1 and t["succeeded"] for t in run["reconnection_traces"]),
                "reconnection evidence differs")
        phases = run["operations"]["restore"]["phases"]
        first = next(p for p in phases if p["name"] == "first_sample")
        phase_time = (first["end_ns"] - phases[0]["start_ns"]) / 1e9
        require(0 <= run["first_response_seconds"] - phase_time < 0.001, "response interval differs")
        require(run["idle_samples"][-1]["vmm_pss_kib"] / 1024 == run["pss_30s_mib"], "PSS differs")
        for number in (1, 2):
            require(run[f"checkpoint_{number}_seconds"] == run["operations"][f"checkpoint_{number}"]["seconds"],
                    "checkpoint duration differs")
        print(run["machine_profile"], run["cache"], *(f"{run[key]:.3f}" for key in
              ("first_response_seconds", "pss_30s_mib", "checkpoint_1_seconds", "checkpoint_2_seconds")))


if __name__ == "__main__":
    main()
