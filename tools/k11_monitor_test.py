"""Offline K11+ 1.1.116 network-monitor regression tests.

Reads the pinned image and runs only the reviewed NetworkMonitor function with
synthetic inputs in host Bash. External commands are stubbed or replaced
with fixture values and the shell runs with an empty command search path.
"""
from pathlib import Path
import hashlib
import io
import subprocess
import tempfile
import zipfile

from k11_retry_test import OTA, OTA_HASH, check

MONITOR_HASH = "4c527271a6470f15c2891a4c899a77ac875b79f0273e6e1d9c30aa594b7886fd"


def monitor_body():
    image = OTA.read_bytes()
    check(hashlib.sha256(image).hexdigest() == OTA_HASH, "Wrong image")
    with zipfile.ZipFile(io.BytesIO(image)) as z, tempfile.TemporaryDirectory() as work:
        fs = Path(work) / "app"
        fs.write_bytes(z.read("06_app_update.img"))
        data = subprocess.check_output(["unsquashfs", "-cat", "-o", "155", str(fs),
                                        "opt/wlab/sweepbot/bin/network_monitor.sh"])
    check(hashlib.sha256(data).hexdigest() == MONITOR_HASH, "Unreviewed monitor")
    lines = data.decode().splitlines()
    # Keep only variable defaults and the policy function. Replace external
    # input pipelines at the point where they return their parsed results.
    inputs = {
        "ssid": "lab", "ipaddr": '"$test_ip"', "urladdr": "offline.invalid",
        "gatewayIP": "router", "n_ping_ret": '""', "e_ping_ret": '"$test_loss"',
        "wan_dns_ret": "unreachable", "google_ret": "unreachable",
        "url_ret": "unreachable", "ssid_scan": '""', "sig_level": "0",
        "ping_ret": '"$test_loss"', "local result": '"$ping_ret"',
    }
    for i, line in enumerate(lines, 1):
        if not 77 <= i <= 231 or line.lstrip().startswith("#"):
            continue
        if "$(" in line and "$((" not in line:
            field = line.strip().split("=")[0]
            lines[i-1] = field + "=" + inputs[field]
    body = "\n".join(lines[9:14] + lines[76:231])
    body = "\n".join(s for s in body.splitlines() if not s.lstrip().startswith("#"))
    check("$(" not in body.replace("$((", "") and "`" not in body, "Unexpected subprocess")
    return body


HARNESS = r"""
is_net_bind() { return 1; }
is_net_connect() { return 0; }  # the firmware maps 0 to MQTT disconnected
get_wifi_signal() { rssi=$test_rssi; signal_qual=$test_quality; }
LogToFile() { :; }
sleep() { :; }
nmcli() { printf 'scan %d\n' "$cycle"; }
systemctl() {
    [[ $# == 2 && $1 == restart && $2 == NetworkManager ]] || exit 90
    printf 'restart %d\n' "$cycle"
}
ifconfig() { printf '%s %d\n' "$2" "$cycle"; }
test_loss=$2
test_rssi=$3
test_quality=$4
disconnect_cnt=0
for ((cycle=1; cycle<=12; cycle++)); do
    test_ip=$1
    if [[ $5 == two-outages && ( $cycle -le 3 || $cycle -ge 10 ) ]]; then
        test_ip=
    fi
    NetworkMonitor
done
printf 'WAN probe rounds %d\n' "$WAN_PING_CNT"
"""


def test_monitor():
    script = monitor_body() + "\n" + HARNESS
    ip, loss = '192.0.2.1', '100% packet loss'
    for label, args, expected in [
        ("Gateway replies, internet and DNS blocked", (ip, '', -34, 96), []),
        ("Gateway silent, strong signal", (ip, loss, -34, 96),
         [f"{state} {n}" for n in (4, 8, 12) for state in ("down", "up")]),
        ("Gateway silent, lower signal", (ip, loss, -62, 96), []),
        ("Gateway silent, lower quality", (ip, loss, -34, 89), []),
        ("No IPv4 address since boot", ('', loss, -34, 96), ["restart 3"]),
        ("IPv4 absent, restored, then lost again", (ip, '', -34, 96, 'two-outages'), ["restart 3"]),
    ]:
        result = subprocess.run(['/bin/bash', '--noprofile', '--norc', '--posix',
                                 '-s', '--', *map(str, args)], text=True,
                                input=script, env={"PATH": "/nonexistent", "LC_ALL": "C"},
                                capture_output=True, timeout=3, check=True)
        check(not result.stderr, result.stderr)
        rows = result.stdout.splitlines()
        check(rows[:-1] == expected, str(rows))
        check(rows[-1] == f"WAN probe rounds {6 if args[0] else 0}", rows[-1])
        print(label, rows[:-1], rows[-1])


if __name__ == "__main__":
    test_monitor()
