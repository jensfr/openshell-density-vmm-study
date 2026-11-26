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
[[ -f $work/before.json && -S $sock && ! -e $work/snapshot/vm.state ]] || {
    echo 'The source VM and before.json are required; use a fresh snapshot directory.' >&2
    exit 1
}

start_ns=$(date +%s%N)
printf '{"container_id":"probe"}\n' |
    sudo podman exec -i "$container" "$probe" -cid=6800 -mode=rpc -method=PauseContainer
printf '{}\n' | sudo podman exec -i "$container" "$probe" -cid=6800 -mode=freeze-status |
    jq -e '.frozen == true'

qmp_start_ns=$(date +%s%N)
sudo python3 "$qmp" "$sock" stop
sudo python3 "$qmp" "$sock" migrate \
    "{\"uri\":\"file:/proof/$series/snapshot/vm.state\"}"
sudo python3 "$qmp" "$sock" wait-migrate completed | jq -e -r '.return.status'
qmp_end_ns=$(date +%s%N)
sudo podman stop -t 1 "$container"
cp --reflink=never "$work/source/containers.ext4" "$work/snapshot/containers.ext4"
sudo sync -f "$work/snapshot/vm.state" "$work/snapshot/containers.ext4"
end_ns=$(date +%s%N)
awk -v qmp="$((qmp_end_ns - qmp_start_ns))" -v total="$((end_ns - start_ns))" \
    'BEGIN {printf "qmp_save_seconds=%.3f\ncheckpoint_demo_seconds=%.3f\n", qmp / 1000000000, total / 1000000000}'
