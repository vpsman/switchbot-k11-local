# SwitchBot K11+ • Staying on Wi-Fi without the cloud

Our K11+ worked locally through Home Assistant, but every two minutes UniFi logged it leaving Wi-Fi and joining again. Sometimes it came straight back to the same access point at −34 dBm. We wanted to keep local Matter control while denying the vacuum internet access and external DNS.

The clue was a line in the vacuum’s own log, complete with the spelling mistake.

```text
Disconnected timeout, retry to conncet wifi -- iot_impl.cpp:153
```

About six seconds later, the vacuum would disconnect itself. We traced that behavior to a 120-second timer and changed **two bytes** in the application controller. After installing the modified application over USB, the vacuum answered **384 consecutive one-second pings**. The internet and DNS restrictions stayed in place.

![One-second ping timeline showing two missed pings before the installation, a gap during the update, then 384 consecutive replies](docs/ping.svg)

We tested one SwitchBot Robot Vacuum K11+ (`S-K11`, family `SY6`), starting on `1.1.107.250912`. We built from SwitchBot’s `1.1.116.260508` release. The observation after recovery lasted 6 minutes 24 seconds, covering three expected retries. Long-term reliability and post-update Matter commands remain unverified.

> [!WARNING]
> This is an unofficial experiment on one vacuum. A failed installation can leave the robot unable to start. We found two application slots but could not verify automatic rollback. The patch also removes this retry path during a genuine Wi-Fi outage. Read the [installation notes and limitations](docs/installation.md) before considering it.

## What we changed

The controller starts a retry timer when it has saved Wi-Fi settings and arms it again when the cloud connection drops. The callback can call `connectWifi` even while local Wi-Fi is healthy. The normal cloud-connected path already cancels the timer.

Our [Rust patcher](tools/local.rs) selects that same cancellation operation at the two sites that arm the timer. Rust runs on the build computer. The vacuum runs its existing ARM64 controller with those two changes. Within the vendor’s 1.1.116 application image, the Matter executable and all other files are unchanged. The USB package leaves the installed Wi-Fi driver, Bluetooth firmware, kernel, bootloader and base operating system in place.

This patch does **not** prevent the vacuum from trying to reach the cloud. Keep your network policy in place. A separate monitor can still cycle Wi-Fi when the vacuum has an IPv4 address, the signal is strong and the gateway stops answering.

**Recovery after an outage is uncertain.** With the cloud blocked since startup, the monitor never records the network name it needs for rescans. If the vacuum loses its IPv4 address, the monitor requests a NetworkManager restart only once per monitor run, even across repeated outages. We haven't tested whether NetworkManager reconnects on its own after a prolonged outage.

## Why we installed just the application

Our first attempt used a full update. The robot accepted the package, then failed while transferring firmware to its Bluetooth microcontroller. The updater never reached the application. An earlier stock update had failed at the same stage.

The robot’s update history gave us a way to compare builds. After accounting for the release number in each component header, four of the five checksums matched the earlier installation. Only the application differed. We built a USB package containing just that component.

## Explore the project

- [Investigation and evidence](docs/investigation.md) follows the disconnect from the controller log to the Wi-Fi interface and explains the failed Bluetooth transfer.
- [Build and test](docs/build.md) reproduces the application-only ZIP locally using an exact vendor image, Rust, SquashFS, Unicorn and QEMU.
- [USB installation and verification](docs/installation.md) records the prompts, when we removed the drive, and how we distinguished a copy from a successful update.

The repository contains source code and sanitized observations. It includes no vendor images, modified firmware, account details or raw diagnostic bundles. The build runs offline and writes its result locally. It never connects to a vacuum.
