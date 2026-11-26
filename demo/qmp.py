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

"""Send one QMP command or wait for migration during the manual VM demo."""

import argparse
import json
import socket
import time


class QMP:
    def __init__(self, path):
        self.socket = socket.socket(socket.AF_UNIX)
        self.socket.settimeout(120)
        self.socket.connect(path)
        self.stream = self.socket.makefile("rwb", buffering=0)
        if "QMP" not in self.read():
            raise RuntimeError("missing QMP greeting")
        self.sequence = 0
        self.call("qmp_capabilities")

    def close(self):
        self.stream.close()
        self.socket.close()

    def read(self):
        line = self.stream.readline(16 << 20)
        if not line:
            raise EOFError("QMP disconnected")
        return json.loads(line)

    def call(self, command, arguments=None):
        self.sequence += 1
        request = {"execute": command, "id": self.sequence}
        if arguments is not None:
            request["arguments"] = arguments
        self.socket.sendall(json.dumps(request).encode() + b"\n")
        while True:
            reply = self.read()
            if "event" in reply:
                continue
            if reply.get("id") != self.sequence:
                raise RuntimeError(f"unexpected QMP reply: {reply}")
            if "error" in reply:
                raise RuntimeError(f"QMP {command}: {reply['error']}")
            return reply["return"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("socket")
    parser.add_argument("command")
    parser.add_argument("arguments", nargs="?", default="{}")
    args = parser.parse_args()
    qmp = QMP(args.socket)
    try:
        start = time.monotonic()
        if args.command == "wait-migrate":
            wanted = set(args.arguments.split(","))
            deadline = start + 120
            while True:
                result = qmp.call("query-migrate")
                status = result["status"]
                if status in ("failed", "cancelled"):
                    raise RuntimeError(f"migration {status}: {result}")
                if status in wanted:
                    break
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"migration did not reach {sorted(wanted)}: {result}")
                time.sleep(0.05)
        else:
            result = qmp.call(args.command, json.loads(args.arguments))
        print(json.dumps({"return": result, "seconds": round(time.monotonic() - start, 3)}))
    finally:
        qmp.close()


if __name__ == "__main__":
    main()
