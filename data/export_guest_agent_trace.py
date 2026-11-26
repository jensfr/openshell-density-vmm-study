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

"""Export timings and trace markers from the local guest-agent log archive."""

import argparse
import csv
import hashlib
import io
import json
import re
import tarfile


SERIES = ("agt06", "agt07", "agt08", "agt09", "agt10")
ATTEMPT = re.compile(r"GetGuestDetails exit=(\d)\n(.*?)(?=GetGuestDetails exit=|\Z)", re.S)
READ = re.compile(r"probe_io read ([0-9.]+) ([0-9]+) (true|false)")
MARKER = re.compile(r"TRACE_VSOCK[^\r\n]*")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", help="laptop backup without VM RAM or disk images")
    args = parser.parse_args()
    with open(args.archive, "rb") as stream:
        archive_hash = hashlib.file_digest(stream, "sha256").hexdigest()
    runs = []
    with tarfile.open(args.archive, "r:gz") as archive:
        members = set(archive.getnames())

        def read(name):
            if name not in members:
                return ""
            return archive.extractfile(name).read().decode("utf-8", errors="replace")

        for series in SERIES:
            settings = dict(line.split("=", 1) for line in
                            read(f"{series}/trace-settings.txt").splitlines())
            image_hash = next((line.split()[0] for line in
                               read(f"{series}/source.sha256").splitlines()
                               if "trace-guest-20261126/image" in line), None)
            status = csv.DictReader(io.StringIO(read(f"{series}/status.tsv")), delimiter="\t")
            for row in status:
                base = row["path"]
                result_text = read(f"{base}/result.json")
                result = json.loads(result_text) if result_text else {}
                stages = read(f"{base}/resumed/probe-stages.log")
                console = read(f"{base}/resumed/console.log")
                source_console = read(f"{base}/source/console.log")
                attempts = []
                for exit_code, block in ATTEMPT.findall(stages):
                    match = READ.search(block)
                    if not match:
                        raise ValueError(f"missing read stage: {base}")
                    attempts.append({"success": exit_code == "0",
                                     "read_seconds": float(match.group(1)),
                                     "read_bytes": int(match.group(2))})
                if result and not attempts:
                    raise ValueError(f"missing RPC attempt: {base}")
                runs.append({"series": series, "run": base.rsplit("/", 1)[-1],
                             "status": int(row["status"]),
                             "agent_log": settings["agent_log"],
                             "guest_image_sha256": image_hash,
                             "checkpoint_seconds": result.get("checkpoint_seconds"),
                             "first_response_seconds": result.get("first_response_seconds"),
                             "guest_dispatch_count": console.count("get_guest_details"),
                             "trace_markers": MARKER.findall(source_console + console),
                             "attempts": attempts})
    print(json.dumps({"host": "virtlab2400", "raw_archive_sha256": archive_hash,
                      "runs": runs}, indent=2))


if __name__ == "__main__":
    main()
