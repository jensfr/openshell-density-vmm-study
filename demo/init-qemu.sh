#!/usr/bin/env bash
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

set -euo pipefail

root=${1:?pass the prototype directory}
series=${2:?pass the demo name}
[[ $# -eq 2 && $root == /* && $series =~ ^[a-z][a-z0-9]{1,6}$ ]] || exit 1
work=$root/$series
qmp=$root/manual-demo-tools/qmp.py
sock=$work/source/qmp.sock
container=manual-qemu-$series-source
probe=/proof/qemu-probe-first-use-amd64
[[ -S $sock && ! -e $work/before.json ]] || {
    echo 'Start a fresh source VM first.' >&2
    exit 1
}

sudo python3 "$qmp" "$sock" query-status | jq -e '.return.status == "running"'
sudo python3 "$qmp" "$sock" migrate-set-capabilities \
    '{"capabilities":[{"capability":"mapped-ram","state":true},{"capability":"multifd","state":false}]}'
sudo python3 "$qmp" "$sock" migrate-set-parameters \
    '{"max-bandwidth":2147483648,"direct-io":false,"multifd-compression":"none"}'

connected=0
for attempt in 1 2 3; do
    if printf '{}\n' | sudo podman exec -i "$container" "$probe" \
        -cid=6800 -mode=rpc -method=GetGuestDetails -timeout=2s |
        jq -e -r '.agentDetails.version'; then
        connected=1
        break
    fi
done
[[ $connected == 1 ]] || { echo 'Kata-agent did not answer.' >&2; exit 1; }
printf '{}\n' | sudo podman exec -i "$container" "$probe" \
    -cid=6800 -mode=init -container-disk=/dev/vdb -working-set-mib=1024

ready=0
for ((attempt=1; attempt<=100; attempt++)); do
    if printf '{"hot_only":true}\n' |
        sudo podman exec -i "$container" "$probe" -cid=6800 -mode=sample 2>/dev/null |
        jq -e '.ram_verified_bytes == 65536' > /dev/null; then
        ready=1
        break
    fi
    sleep 0.1
done
[[ $ready == 1 ]] || { echo 'The OCI workload did not become ready.' >&2; exit 1; }
printf '{"write":"manual-before","hot_only":true}\n' |
    sudo podman exec -i "$container" "$probe" -cid=6800 -mode=sample |
    tee "$work/before.json" > /dev/null
jq -e 'select(.file == "manual-before" and .ram_bytes == 1073741824 and
              .ram_verified_bytes == 65536) |
       {file, nonce, ram_bytes, ram_verified_bytes}' "$work/before.json"
