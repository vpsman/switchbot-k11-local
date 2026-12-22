# How we installed the application over USB

[Project overview](../README.md) · [Investigation](investigation.md) · [Build and test](build.md)

> [!WARNING]
> This describes one successful installation on a K11+ that started on `1.1.107.250912`. It is an unofficial procedure. A different model, updater or starting version could behave differently. We did not verify recovery from a failed boot. Anyone who needs a guaranteed recovery path should stop here.
>
> The patch removes a retry that could help after a genuine Wi-Fi outage. With the cloud blocked from startup, the network monitor requests only one NetworkManager restart per run for IPv4 loss. Later outages may leave the vacuum offline. We haven't tested automatic reconnection after a prolonged outage.

## Before insertion

We used a working, charged, idle vacuum with a stable power source, a FAT32 USB drive and the robot’s recessed USB-C port. The nearby header is marked TX, RX and GND. We left that header and the dustbin contacts alone.

We backed up anything needed from the drive and used a clean volume. We extracted the [verified application-only ZIP](build.md) at the root. The drive contained exactly this layout.

```text
USB root
└── ota/
    └── ota-app-K11Plus-LOCAL-retry-off-1.1.116.260508.img
```

The ZIP is a transport archive. The robot reads the extracted image. We kept the old combined image, stock release, raw SquashFS file and diagnostic folder off the drive. A second update file can prevent the updater from selecting a package.

On Linux, from the mounted drive’s root, these read-only commands show the layout and the image digest.

```sh
ls -A
ls -A ota
sha256sum ota/*.img
```

The expected image SHA-256 is `db05ee5fe29e04d357d031f1ecee1cf8385002dca4f0667ecebd04b0dee76fb6`. Stop if it differs. Change out of the drive’s directory (`cd ~`), then safely eject it from the computer.

We started monitoring **before** inserting the drive. This Linux example uses a local address supplied by the operator.

```sh
read -r -p 'Vacuum IPv4 address: ' vacuum_ip
ping -D -O -n -i 1 -W 1 "$vacuum_ip" | tee k11-ping.log
```

## Recognizing the voice prompts

With the vacuum powered on, we inserted the stick into the USB-C port. No button combination or reset was needed. The Chinese labels below come from comments in the 1.1.116 USB handler (`usb_event_proc.sh`). The spoken wording may vary.

| Recording and script label | Meaning | What we did |
| --- | --- | --- |
| U007 · 开始升级固件 | Starting firmware update | Left the stick inserted. |
| U003 · 固件写入完成，请移除U盘 | File written, remove the USB drive | Removed the stick when prompted. The request can repeat. |
| U004 · 固件升级中，请勿操作 | Updating firmware, do not operate | Kept the vacuum powered and left it alone. |

The distinction that mattered most was **when to remove the drive**. The USB handler copies the file and waits for removal. After removal it plays the updating announcement and submits the request. We heard that same announcement during the failed full update.

The 1.1.116 USB script also identifies three prompts that can occur before copying begins. U002 reports that it found no usable update file, U008 reports multiple update files and U028 reports insufficient space on the robot. Multiple `ota-*.img` matches can fail the initial file check and trigger U002 before the script counts files.

Do not interrupt power, reset the robot or reinsert the drive while an update might be in progress. If the sequence differs, avoid repeating the flash until you know which stage ran. The 18-second interruption was specific to our test. It gives no safe cutoff for interrupting power.

## Verifying the result

Stock and patched 1.1.116 report the same version. A later vendor application update can replace the patch. Check the connection again after any update.

1. **Check a fresh Bluetooth advertisement.** We enabled debug logging for SwitchBot Bluetooth in Home Assistant under Settings → Devices & services, let it collect a new advertisement, then disabled logging and searched locally for `soc_version`. It changed from `1.1.107` to `1.1.116`. The Matter version and the Bluetooth `firmware` field describe different components.
2. **Check the connection.** We kept ping running for more than six minutes after recovery and checked UniFi’s client events. Stop ping with Ctrl+C. A quiet period covering several old cycles is useful evidence. Check again over a longer period.
3. **Check local control separately.** Verify that Home Assistant can read live state and send a normal Matter command with the original internet and DNS restrictions still in place. We have no recorded post-update command test.

## If the version stays the same

The 1.1.116 updater requests that services stop before checking the package checksum and device family. If either check fails, the routine returns without restarting those services or requesting a reboot. Even with both application slots unchanged, cleaning, navigation and Bluetooth services may remain stopped.

We have no tested procedure for restoring those services on hardware. If normal operation doesn't resume, keep the robot powered while an update might still be running. Seek guidance from SwitchBot support before attempting a restart or another installation.

After the first attempt had finished and normal operation resumed, we used a separate diagnostic pass. A clean FAT32 drive containing only an empty `debug_log` directory at its root triggered collection. We waited for the completion announcement before removal. On our unit the resulting filename included the running application version.

The 1.1.116 diagnostic script produces an encrypted `.pack` file. This project doesn't cover decryption. The useful evidence was in the upgrade log, Bluetooth transfer log, system log and controller log. The archive can contain credentials, Matter data, device identifiers, maps and other private information. **Keep the entire archive and its filename private.** Share only individually reviewed and redacted excerpts.

The updater retained the previous application slot in our simulation. We found no verified automatic fallback if the selected application fails to start. Reinstalling stock 1.1.116 in a simulation does not establish a way back to 1.1.107 on hardware.
