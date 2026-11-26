# Manual QEMU demo helpers

Run these scripts on the already prepared `virtlab2400` host using
[DEMO.md](../DEMO.md). They start a VM and test containers, pause the
application, save its memory and disk state, end the original QEMU process,
then restore in a new process and check the application data.

QMP is QEMU's host-side management protocol. The scripts use it to stop, save,
load and continue the VM. They call kata-agent separately inside the VM to
control the containers. These helpers keep the original unpatched QEMU and
cache policy. The latest patched comparison is the first runnable example in
[DEMO.md](../DEMO.md#run-the-latest-qemu-and-firecracker-comparison).
