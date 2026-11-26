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

"""Export packet and reset ordering without guest RPC bodies or kernel addresses."""

import argparse
import csv
import hashlib
import io
import json
import re
import tarfile

from export_guest_agent_trace import ATTEMPT, READ


EVENT = re.compile(
    r"\s([0-9]+\.[0-9]+): (virtio_transport_recv_pkt|virtio_transport_alloc_pkt|"
    r"reset_work|reset_socket|connected|accept|accept_return): (.*)")
PACKET = re.compile(r"(\d+):(\d+) -> (\d+):(\d+) len=(\d+).* op=(\w+)")
SOCKET = re.compile(r"\bsk=(?:0x)?([0-9a-f]+)")


def trace_events(console, sockets=None):
    events = []
    if sockets is None:
        sockets = {}
    for line in console.splitlines():
        match = EVENT.search(line)
        if not match:
            continue
        seconds, name, detail = match.groups()
        event = {"guest_seconds": float(seconds), "event": name}
        if packet := PACKET.search(detail):
            src_cid, src_port, dst_cid, dst_port, length, op = packet.groups()
            event.update(src_cid=int(src_cid), src_port=int(src_port),
                         dst_cid=int(dst_cid), dst_port=int(dst_port),
                         length=int(length), op=op)
        if socket := SOCKET.search(detail):
            address = socket.group(1)
            event["socket_address_id"] = sockets.setdefault(address, f"address_{len(sockets) + 1}")
        if name == "accept_return":
            event["return"] = detail.split("ret=", 1)[1]
        events.append(event)
    return sorted(events, key=lambda event: event["guest_seconds"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", help="raw laptop archive, without VM RAM or disks")
    parser.add_argument("--series-prefix", default="vsk", help="prefix of diagnostic series directories")
    args = parser.parse_args()
    with open(args.archive, "rb") as stream:
        archive_hash = hashlib.file_digest(stream, "sha256").hexdigest()
    runs = []
    with tarfile.open(args.archive, "r:gz") as archive:
        names = set(archive.getnames())

        def read(name):
            if name not in names:
                return ""
            return archive.extractfile(name).read().decode("utf-8", errors="replace")

        series_names = sorted(name.split("/")[0] for name in names
                              if re.fullmatch(re.escape(args.series_prefix) + r"\d+/status.tsv", name))
        for series in series_names:
            settings = dict(line.split("=", 1) for line in
                            read(f"{series}/trace-settings.txt").splitlines())
            rows = csv.DictReader(io.StringIO(read(f"{series}/status.tsv")), delimiter="\t")
            for row in rows:
                base = row["path"]
                result = json.loads(read(f"{base}/result.json") or "{}")
                experiment = json.loads(read(f"{base}/experiment.json"))
                console = read(f"{base}/resumed/console.log")
                ready = "TRACE_VSOCK_READY" in read(f"{base}/source/console.log")
                attempts = []
                for code, block in ATTEMPT.findall(read(f"{base}/resumed/probe-stages.log")):
                    reads = [{"seconds": float(t), "bytes": int(n), "success": ok == "true"}
                             for t, n, ok in READ.findall(block)]
                    call = re.search(r"probe_stage rpc ([0-9.]+) (true|false)", block)
                    if not reads or not call:
                        raise ValueError(f"missing RPC trace: {base}")
                    attempts.append({"success": code == "0", "reads": reads,
                                     "rpc_seconds": float(call.group(1))})
                sockets = {}
                held = json.loads(read(f"{base}/held-vsock.json") or "null")
                source_events = trace_events(read(f"{base}/source/console.log"), sockets) if held else []
                events = trace_events(console, sockets)
                requests = [e for e in events if e["event"] == "virtio_transport_recv_pkt"
                            and e.get("op") == "REQUEST" and e.get("dst_port") == 1024]
                resets = [e for e in events if e["event"] == "reset_work"]
                if result and (not ready or not requests or not resets or not attempts):
                    raise ValueError(f"incomplete guest trace: {base}")
                error_count = console.count("Transport endpoint is not connected")
                runs.append({"series": series, "run": base.rsplit("/", 1)[-1],
                             "status": int(row["status"]), "settings": settings,
                             "assets_sha256": experiment["contract"]["assets"],
                             "trace_ready": ready, "attempts": attempts,
                             "first_response_seconds": result.get("first_response_seconds"),
                             "guest_dispatch_count": console.count("get_guest_details"),
                             "agent_enotconn_count": error_count,
                             "reset_minus_first_request_seconds":
                             resets[0]["guest_seconds"] - requests[0]["guest_seconds"]
                             if resets and requests else None,
                             "events": events})
                if held:
                    runs[-1]["held_source_connection"] = held
                    runs[-1]["source_events"] = source_events
    if not runs:
        raise ValueError("archive has no completed vsock diagnostic records")
    print(json.dumps({"host": "virtlab2400", "raw_archive_sha256": archive_hash,
                      "scope": "debug guest kernel; diagnosis, not performance",
                      "clock": "guest trace_clock=mono; do not compare with host timestamps",
                      "socket_ids": "kernel addresses mapped to labels; addresses can be reused after close",
                      "runs": runs}, indent=2))


if __name__ == "__main__":
    main()
