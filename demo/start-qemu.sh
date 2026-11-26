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
series=${2:?pass a new short demo name}
phase=${3:?pass source or resumed}
[[ $# -eq 3 && $root == /* && $series =~ ^[a-z][a-z0-9]{1,6}$ ]] || exit 1
[[ $phase == source || $phase == resumed ]] || exit 1
[[ -f $root/$series/$phase/containers.ext4 ]] || {
    echo 'Prepare the private container disk before starting QEMU.' >&2
    exit 1
}
[[ -z $(sudo podman ps --format '{{.Names}}') ]] || {
    echo 'Another Podman workload is running.' >&2
    exit 1
}

qemu=fast-snapshot-20261125/build-offline/qemu-system-x86_64
expected=4e49637c035edf4033025ce7b491bbb7fd35767ba056c0543b87befcdcc014ee
actual=$(sha256sum "$root/$qemu")
[[ ${actual%% *} == "$expected" ]] || {
    echo 'The pinned QEMU binary has changed.' >&2
    exit 1
}
image=$(cat "$root/fast-snapshot-20261125/build-image-id")
sudo podman image exists "$image"

guest_disk="/proof/$series/$phase/containers.ext4"
root_block='{"driver":"raw","node-name":"root","read-only":true,"file":{"driver":"file","filename":"/proof/assets/image"}}'
container_block=$(jq -nc --arg path "$guest_disk" '{driver:"raw", "node-name":"containers", "read-only":false, file:{driver:"file", filename:$path}}')
incoming=()
if [[ $phase == resumed ]]; then
    incoming=(-incoming defer -S)
fi

set -x
sudo podman run -d --rm --pull=never --name "manual-qemu-$series-$phase" \
    --network=none --cpus 4 --memory 8g --cap-add ALL \
    --security-opt seccomp=unconfined --security-opt label=disable \
    --device /dev/kvm --device /dev/vhost-vsock --device /dev/userfaultfd \
    --device /dev/net/tun -v "$root:/proof" "$image" \
    "/proof/$qemu" -nodefaults -no-user-config -no-reboot -display none \
    -machine microvm,acpi=off,pcie=off,usb=off,isa-serial=off,x-option-roms=off \
    -accel kvm -cpu host -smp 1 -m 1536 \
    -object memory-backend-ram,id=ram,size=1536M -machine memory-backend=ram \
    -sandbox on,obsolete=deny,elevateprivileges=deny,spawn=deny,resourcecontrol=deny \
    -qmp "unix:/proof/$series/$phase/qmp.sock,server=on,wait=off" \
    -monitor none -serial none \
    -kernel /proof/assets/kernel \
    -append 'root=/dev/vda1 rootfstype=ext4 ro rootwait rootflags=data=ordered,errors=remount-ro init=/usr/bin/kata-agent panic=1 console=hvc0 agent.log=info systemd.unified_cgroup_hierarchy=1 cgroup_no_v1=all' \
    -bios /proof/build-amd64/assets/qboot.rom \
    -blockdev "$root_block" -device virtio-blk-device,drive=root,id=rootdisk \
    -blockdev "$container_block" -device virtio-blk-device,drive=containers,id=containerdisk \
    -device vhost-vsock-device,guest-cid=6800,id=vsock \
    -object rng-random,id=rng,filename=/dev/urandom \
    -device virtio-rng-device,rng=rng,id=rngdev \
    -chardev "file,id=console,path=/proof/$series/$phase/console.log" \
    -device virtio-serial-device,id=serial -device virtconsole,chardev=console \
    -device virtio-balloon-device,free-page-reporting=on,id=balloon \
    -netdev tap,id=net,script=no,downscript=no \
    -device virtio-net-device,netdev=net,id=nic,mac=02:00:00:00:00:01 \
    "${incoming[@]}"
