# UMI bring-up

Target: Xiaomi Mi 10 (`umi`, Snapdragon 865 / SM8250).

The `xnu.yml` workflow selects `MACHINE_CONFIG=UMI` on this branch. Pushes touching this directory trigger the UMI build. The first build is diagnostic: it checks patch application and XNU compilation; a successful kernel build is not proof that iOS userspace boots on device.
