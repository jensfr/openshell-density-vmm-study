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
sock=$work/resumed/qmp.sock
container=manual-qemu-$series-resumed
probe=/proof/qemu-probe-first-use-amd64
[[ -f $work/snapshot/vm.state && -f $work/snapshot/containers.ext4 && -f $work/before.json ]] || {
    echo 'The saved VM state, disk and before.json are required.' >&2
    exit 1
}

start_ns=$(date +%s%N)
cp --reflink=never "$work/snapshot/containers.ext4" "$work/resumed/containers.ext4"
bash "$root/manual-demo-tools/start-qemu.sh" "$root" "$series" resumed
for ((attempt=1; attempt<=100; attempt++)); do
    [[ -S $sock ]] && break
    sleep 0.05
done
[[ -S $sock ]] || { echo 'QMP socket did not appear.' >&2; exit 1; }

sudo python3 "$qmp" "$sock" migrate-set-capabilities \
    '{"capabilities":[{"capability":"mapped-ram","state":true},{"capability":"multifd","state":false},{"capability":"postcopy-ram","state":true}]}'
sudo python3 "$qmp" "$sock" migrate-set-parameters \
    '{"max-bandwidth":2147483648,"direct-io":false,"multifd-compression":"none"}'
sudo python3 "$qmp" "$sock" migrate-incoming \
    "{\"uri\":\"file:/proof/$series/snapshot/vm.state\"}"
sudo python3 "$qmp" "$sock" wait-migrate postcopy-active,completed |
    jq -e -c '{status:.return.status, wait_seconds:.seconds}'
sudo python3 "$qmp" "$sock" query-status | jq -e '.return.status == "paused"'
sudo python3 "$qmp" "$sock" cont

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
printf '{}\n' | sudo podman exec -i "$container" "$probe" -cid=6800 -mode=freeze-status |
    jq -e '.frozen == true'
python3 -c 'import json,time; n=time.time_ns(); print(json.dumps({"Sec":n//1000000000,"Usec":(n%1000000000)//1000}))' |
    sudo podman exec -i "$container" "$probe" -cid=6800 -mode=rpc -method=SetGuestDateTime
python3 -c 'import base64,json,os; print(json.dumps({"data":base64.b64encode(os.urandom(512)).decode()}))' |
    sudo podman exec -i "$container" "$probe" -cid=6800 -mode=rpc -method=ReseedRandomDev
printf '{"container_id":"probe"}\n' |
    sudo podman exec -i "$container" "$probe" -cid=6800 -mode=rpc -method=ResumeContainer
printf '{"hot_only":true}\n' |
    sudo podman exec -i "$container" "$probe" -cid=6800 -mode=sample |
    tee "$work/after.json" > /dev/null
jq -e --slurpfile before "$work/before.json" \
    '.file == $before[0].file and .nonce == $before[0].nonce and
     .ram_sha256 == $before[0].ram_sha256 and .ram_verified_bytes == 65536' \
    "$work/after.json"
end_ns=$(date +%s%N)
awk -v delta="$((end_ns - start_ns))" 'BEGIN {printf "first_response_seconds=%.3f\n", delta / 1000000000}'

sudo python3 "$qmp" "$sock" wait-migrate completed | jq -e -r '.return.status'
sudo python3 "$qmp" "$sock" migrate-set-capabilities \
    '{"capabilities":[{"capability":"postcopy-ram","state":false}]}'
printf '{}\n' | sudo podman exec -i "$container" "$probe" -cid=6800 -mode=sample |
    tee "$work/full-after.json" > /dev/null
jq -e '.ram_verified_bytes == 1073741824 and .file == "manual-before"' "$work/full-after.json"
