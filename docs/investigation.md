# Why the K11+ kept leaving Wi-Fi

[Project overview](../README.md) · [Build](build.md) · [USB installation](installation.md)

## A strong signal and a very regular disconnect

Our K11+ used a 2.4 GHz IoT network with two UniFi access points. Home Assistant had both Matter and SwitchBot Bluetooth integrations. The firewall blocked outbound internet traffic, and Pi-hole denied DNS lookups for the robot. We left both restrictions in place.

UniFi recorded four consecutive disconnects 121, 119 and 120 seconds apart. Sometimes the robot changed access points, but it also disconnected from and rejoined the same one with a strong signal. That made roaming an incomplete explanation. We started a one-second ping capture and compared the gaps with the access point events.

Ping could show a gap in reachability. It couldn't tell us whether the robot had rebooted, dropped its Wi-Fi association or simply missed a reply. The vacuum’s USB diagnostic export supplied the missing evidence.

| Elapsed time in one cycle | What the vacuum recorded |
| --- | --- |
| 0 s | The controller logged `Disconnected timeout, retry to conncet wifi` in `iot_impl.cpp:153`. |
| About 5 s | NetworkManager began deactivating an active connection for a new activation request. |
| About 6 s | The Wi-Fi supplicant reported `reason=3 locally_generated=1`. |
| 120 s | The same controller timeout fired again. |

We saw eight consecutive controller timeouts at this cadence. The robot initiated the disconnections. A full reboot every two minutes wasn't necessary to explain them.

## Finding the timer

We obtained the version offered for this unit through the SwitchBot app, then downloaded the robot firmware from the vendor’s distribution host. We used the K11+ robot release, separate from the dock and the version that Matter reports. We couldn't obtain the exact older application.

The application component contains an ARM64 executable named `control_center_runner`. We traced the log message back to a callback, then followed the callback to the queued worker and the calls that schedule it.

1. With saved Wi-Fi settings, the controller initializes a repeating timer with an interval of 120,000 ms.
2. Startup and loss of the cloud connection can arm the timer. Cloud connection cancels it.
3. When the timer fires, the worker checks whether network provisioning is underway. Outside provisioning, it can call `connectWifi` even though the LAN still works.

We considered a conditional retry based on local connection state. That would have required adding new logic to the controller. Instead, we used the existing cancel operation at both sites that arm this particular timer. The [build notes](build.md) explain the two changed bytes and how we tested them. This is a Wi-Fi retry timer. We made no changes to motor, battery or safety controls.

## The first installation failed

A combined package passed the robot’s checksum and model checks. The first of five components was the Bluetooth microcontroller. It entered update mode, then the internal serial transfer logged eleven `NAK on sector` messages followed by `Retry Count Exceeded` and `Transfer incomplete`. The update status still showed the bootloader, kernel, application and root filesystem as idle.

An earlier attempt with the original vendor package had failed at the same stage. The two Bluetooth component checksums matched. We do not know why the microcontroller rejected the transfer. Reformatting the USB drive wouldn't explain an error after the robot had already copied and validated the file.

## Comparing the two releases

An older successful update had left component checksums for `1.1.107.250912` in the upgrade log. The updater includes the version line in each checksum, so comparing the original hash strings alone would make every component look different.

For each stock `1.1.116.260508` component, [check_history.py](../tools/check_history.py) first verifies the reference checksum. It then substitutes the older version line **in memory** and compares the resulting checksum with the one logged during the older installation.

| Component | Consistent with the older checksum |
| --- | --- |
| Bluetooth microcontroller | Yes |
| Bootloader | Yes |
| Kernel | Yes |
| Application | No |
| Base filesystem | Yes |

This gave us a reason to try an application-only package. The comparison is indirect. We didn't read back the older flash partitions, and we couldn't test the older updater in emulation.

## What we measured after installation

We captured 591 consecutive one-second probes across the application update. We matched replies by sequence number, including late replies. This avoids counting a delayed response as lost just because `ping -O` reported it outstanding.

| Phase | ICMP sequences | Replies | Observation |
| --- | --- | ---: | --- |
| Original application | 1–190 | 188/190 | Probes 47 and 166 went unanswered. |
| Installation | 191–207 | 0/17 | The last reply before the gap and the first after it were 18.37 seconds apart. |
| After recovery | 208–591 | 384/384 | 383.7 seconds between first and last replies. |

Home Assistant received a fresh Bluetooth advertisement showing `soc_version` **1.1.116**. The UniFi client history checked during the observation showed no further disconnects. The version confirms the application upgrade. Stock and modified builds report the same version, so the change in behavior matters too.

We changed application versions and applied the patch together. We did not run stock 1.1.116 on this vacuum as a separate control. Our ARM64 test compared stock and modified 1.1.116 with the same simulated startup conditions. The stock timer expired 30 times in a simulated hour. The modified controller never scheduled it, so there was no timer queue to advance. The physical observation was much shorter.

We didn't establish an effect on nearby audio, Bluetooth or Zigbee devices. We also haven't tested prolonged loss of the access point or established long-term Matter reliability.
