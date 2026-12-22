# Reproducing the application-only build

[Project overview](../README.md) · [Investigation](investigation.md) · [USB installation](installation.md)

The build accepts one exact vendor release and produces a ZIP with one application update. It runs offline in a private temporary directory. No vacuum, USB device, SwitchBot account or network access is needed during the build.

## Inputs

We used the [K11+ SY6 robot image on SwitchBot’s distribution host](https://www.wohand.com/version/wocaotech/firmwareV2/W1113000_ota_SY6/ota-all-SY-1142-1.1.116.260508.img). This is a **full stock update**. Keep it off the USB drive. The project does not redistribute it. If the file changes or becomes unavailable, the build requires a matching local copy. Don't substitute a different model or firmware revision.

Our build environment was Debian 13 on x86-64. We used Bash, GNU coreutils, Rust with the 2021 edition, Python 3.13, Unicorn 2, SquashFS tools 4.6.1 and QEMU user-mode 10.0.13. The build uses the `qemu-aarch64` executable. It checks the resulting files by digest, so a change in compression output can stop the build.

The repeat build on Debian 13 used `liblzma5` 5.8.1-1+deb13u2 and Debian's `python3-unicorn` 2.1.1-2.

Run as an ordinary user in an isolated Linux environment. The tests execute selected vendor ARM64 userspace programs under QEMU. QEMU user mode does not provide a security sandbox. The network monitor test runs a checksum-pinned portion of a vendor script in the host's Bash with simulated inputs and commands.

On Debian, install any missing prerequisites.

```bash
sudo apt-get install curl ca-certificates rustc python3 python3-unicorn squashfs-tools qemu-user coreutils
```

## Download and verify the stock firmware

Run this from the repository root. It saves the full stock image one directory above the checkout. If you already have the file there, skip the download and run just the checksum command.

```bash
curl --fail --location --proto '=https' --remove-on-error \
  --output ../ota-all-SY-1142-1.1.116.260508.img \
  'https://www.wohand.com/version/wocaotech/firmwareV2/W1113000_ota_SY6/ota-all-SY-1142-1.1.116.260508.img' &&
echo 'd32d271848d9658c260216b3066b09308ae6b1cca7b02560171314047c2b2b6f  ../ota-all-SY-1142-1.1.116.260508.img' | sha256sum --check
```

Continue only if the checksum prints `OK`. Keep this full image off the USB drive.

## Build

The build runs compiled Rust tools in a private temporary directory. If `/tmp` is mounted with `noexec`, set `TMPDIR` to an absolute path on a writable filesystem that allows execution.

From the repository root, run the offline build.

```bash
./build.sh ../ota-all-SY-1142-1.1.116.260508.img
```

[build.sh](../build.sh) checks the source, runs the test suite and compares the resulting ZIP with the one used on our vacuum. A successful build ends with `Verified` and the output path.

```text
dist/K11-Plus-LOCAL-1.1.116-APP-ONLY-USB.zip
```

The build copies the ZIP to a temporary file in `dist`, checks it and renames it into place. A second build compares its output with the existing regular file. A mismatch stops the build and leaves the existing file intact. The output contains vendor software. Keep it private.

## How the patch works

1. **Extract the application.** The vendor release contains five components. We read `06_app_update.img`, verify its SHA-256, then export its SquashFS tree with `unsquashfs -pf`. The application header occupies 155 bytes. We also extract the user-mode tools and startup script needed for the offline tests from the stock system image.
2. **Change two timer calls.** [local.rs](../tools/local.rs) verifies the controller’s length, hash, surrounding ARM64 instructions and two existing examples of the cancel operation. Each call loads a method from the timer’s virtual table. Selecting the adjacent cancellation method changes one byte at each of two controller file offsets, `0x35fadd` and `0x366629`. These offsets apply only to this exact binary.
3. **Rebuild the filesystem.** The build uses XZ compression, 128 KiB blocks and a fixed filesystem timestamp. It re-exports the rebuilt filesystem and compares it with the intended change. [verify.py](../tools/verify.py) checks all 192 entries, including names, links and metadata. One executable differs from stock.
4. **Package the application.** [package.rs](../tools/package.rs) first reproduces the original component byte for byte. It then uses the same application container format and integrity checksum for the modified filesystem. The release string remains `1.1.116.260508`. The packaging step does not create a combined update.
5. **Rehearse the USB flow.** The build validates the ZIP entry and runs the application path against disposable slots in both directions. No script mounts a real partition, writes to USB or invokes a real reboot.

## What the tests cover

| Test | Result on the reference build |
| --- | --- |
| [Controller timer](../tools/k11_retry_test.py) | With saved Wi-Fi and no cloud events, stock fired 30 times in a simulated hour. The patched controller never scheduled the timer, even during repeated cloud events. |
| [Separate network monitor](../tools/k11_monitor_test.py) | With cloud access blocked from startup, a responsive gateway caused no interface resets. A silent gateway could trigger resets with a strong signal. Across two periods without IPv4 separated by recovery, the monitor requested a NetworkManager restart only during the first. |
| [Package handling](../tools/package_test.py) | Low space, a damaged file and the wrong device family stopped processing. The tests also exercised both starting slots with stock and modified applications. |
| [USB and boot selection](../tools/app_usb_rehearsal.py) | The archive contained one application image. The test confirmed the three prompts, checked the selected filesystem by reading it back, and verified the boot script’s choice. Calls to other firmware stages would fail the test. |

Unicorn executes selected controller paths with a simulated clock, settings and service boundaries. The QEMU tests use the **1.1.116** updater and synthetic device identity. They simulate mounts, service stops, overlay cleanup and reboot. They cannot establish compatibility across all hardware, guarantee recovery, or confirm that pairing survives an update.

## SHA-256 reference values

| Artifact | SHA-256 |
| --- | --- |
| Full stock input | `d32d271848d9658c260216b3066b09308ae6b1cca7b02560171314047c2b2b6f` |
| Original application component | `fd17d853b5144c23d3ff2ec9bf58b1ec9f87da3451ecc94fee4264a1afea0059` |
| Patched controller | `7b42ecb04d2a7a3078cb2a20ed2253b58b3af12c1aa63ef8a6313594b98901f9` |
| Patched SquashFS | `f030cfbd5cdbec2cbd6ed81f15e16cd17d9bd3566dc3a020776282dc145a0348` |
| Application-only image | `db05ee5fe29e04d357d031f1ecee1cf8385002dca4f0667ecebd04b0dee76fb6` |
| USB ZIP | `6e2e9cfac621d8ebbea958083be04965c61097d8c23ee00001860e6298e8a8c3` |
