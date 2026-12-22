# How we installed the application over USB

[Project overview](../README.md) · [Investigation](investigation.md) · [Build and test](build.md)

> [!WARNING]
> This describes one successful installation on a K11+ that started on `1.1.107.250912`. It is an unofficial procedure. A different model, updater or starting version could behave differently. We did not verify recovery from a failed boot. Anyone who needs a guaranteed recovery path should stop here.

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

The expected image SHA-256 is `db05ee5fe29e04d357d031f1ecee1cf8385002dca4f0667ecebd04b0dee76fb6`. Stop if it differs. Safely eject the drive from the computer.

We started monitoring **before** inserting the drive. This Linux example uses a local address supplied by the operator.

```sh
read -r -p 'Vacuum IPv4 address: ' vacuum_ip
ping -D -O -n -i 1 -W 1 "$vacuum_ip" | tee k11-ping.log
```

## The three voice prompts

With the vacuum powered on, we inserted the stick into the USB-C port. No button combination or reset was needed. The firmware contains three distinct Chinese recordings.

| Recording | Meaning | What we did |
| --- | --- | --- |
| U007 · 开始拷贝固件 | Copying firmware | Left the stick inserted. |
| U003 · 固件拷贝完成，请移除U盘 | Copy complete, remove the USB drive | Removed the stick when prompted. The request can repeat. |
| U004 · 固件升级中，请勿操作 | Updating firmware, do not operate | Kept the vacuum powered and left it alone. |

The distinction that mattered most was **when to remove the drive**. The USB handler copies the file and waits for removal. After removal it plays the updating announcement and submits the request. We heard that same announcement during the failed full update.

Do not interrupt power, reset the robot or reinsert the drive while an update might be in progress. If the sequence differs, avoid repeating the flash until you know which stage ran. The 18-second interruption was specific to our test. It gives no safe cutoff for interrupting power.

## Verifying the result

1. **Check a fresh Bluetooth advertisement.** We enabled debug logging for SwitchBot Bluetooth in Home Assistant under Settings → Devices & services, let it collect a new advertisement, then disabled logging and searched locally for `soc_version`. It changed from `1.1.107` to `1.1.116`. The Matter version and the Bluetooth `firmware` field describe different components.
2. **Check the connection.** We kept ping running for more than six minutes after recovery and checked UniFi’s client events. Stop ping with Ctrl+C. A quiet period covering several old cycles is useful evidence. Check again over a longer period.
3. **Check local control separately.** Verify that Home Assistant can read live state and send a normal Matter command with the original internet and DNS restrictions still in place. We have no recorded post-update command test.

## If the version stays the same

After the first attempt had finished and normal operation resumed, we used a separate diagnostic pass. A clean FAT32 drive containing only an empty `debug_log` directory at its root triggered collection. We waited for the completion announcement before removal. On our unit the resulting filename included the running application version.

The useful evidence was in the upgrade log, Bluetooth transfer log, system log and controller log. The archive can contain credentials, Matter data, device identifiers, maps and other private information. **Keep the entire archive and its filename private.** Share only individually reviewed and redacted excerpts.

The updater retained the previous application slot in our simulation. We found no verified automatic fallback if the selected application fails to start. Reinstalling stock 1.1.116 in a simulation does not establish a way back to 1.1.107 on hardware.
