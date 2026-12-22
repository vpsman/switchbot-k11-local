"""Read-only comparison of stock and lab app filesystems. No device or USB access."""
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
from k11_retry_test import OTA, OTA_HASH, check, read_runner, simulate
from k11_monitor_test import test_monitor

RUNNER = "opt/wlab/sweepbot/lib/control_center/control_center_runner"
LOCAL_HASH = "7b42ecb04d2a7a3078cb2a20ed2253b58b3af12c1aa63ef8a6313594b98901f9"


def export(fs, pf, offset):
    subprocess.run(["unsquashfs", "-processors", "2", "-no-progress", "-pf", pf,
                    "-o", str(offset), fs], check=True)
    table, sep, body = pf.read_bytes().partition(b"# START OF DATA - DO NOT MODIFY\n#\n")
    check(sep and body, "Incomplete filesystem export")
    entries = {}
    for line in table.decode().splitlines():
        if line.startswith("#") or not line:
            continue
        fields = line.split()
        name, kind = fields[:2]
        check(kind in ("R", "D", "S") and name not in entries, "Unknown entry")
        if kind == "R":
            size, start = map(int, fields[6:8])
            payload = body[start:start+size]
            check(len(payload) == size, "Incomplete contents")
            entries[name] = (fields[1:7] + fields[8:], payload)
        else:
            entries[name] = (fields[1:], None)
    return entries


def main():
    image = Path(sys.argv[1])
    check(sha256(OTA.read_bytes()).hexdigest() == OTA_HASH, "Wrong stock release")
    with tempfile.TemporaryDirectory() as temp:
        temp = Path(temp)
        app = temp / "stock.img"
        with zipfile.ZipFile(OTA) as z:
            app.write_bytes(z.read("06_app_update.img"))
        original = export(app, temp / "stock.pf", 155)
        candidate = export(image, temp / "local.pf", 0)
    check(len(original) == 192 and original.keys() == candidate.keys(), "Tree mismatch")
    check(all(original[f][0] == candidate[f][0] for f in original), "Metadata mismatch")
    check([f for f in original if original[f] != candidate[f]] == [RUNNER], "Unexpected changes")
    before, after = original[RUNNER][1], candidate[RUNNER][1]
    check(before == read_runner() and sha256(after).hexdigest() == LOCAL_HASH, "Wrong build")
    changed = [i for i, (a, b) in enumerate(zip(before, after)) if a != b]
    check(changed == [0x35fadd, 0x366629], "Unexpected controller change")
    print("Application filesystem SHA256", sha256(image.read_bytes()).hexdigest())
    print("All 192 entries retain their metadata, links and names. Two bytes differ in one file.")
    print("Stock baseline")
    simulate(before)
    for bound in [True, False]:
        for saved in [True, False]:
            print("Local controller, bound", bound, "saved Wi-Fi", saved)
            simulate(after, saved_object=saved, bound=bound, retry_disabled=True)
    print("Unchanged independent network monitor")
    test_monitor()
    print("PASS. Offline application tests only. No installation, boot, radio or live Matter test.")


if __name__ == "__main__":
    main()
