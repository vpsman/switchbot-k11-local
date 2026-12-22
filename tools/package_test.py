"""Rehearse the fixed K11+ package using pinned 1.1.116 code in temporary storage."""
import os
from pathlib import Path
import subprocess
import tempfile
import zipfile

from slot_test import (BIN, CANDIDATE, EXPECTED, HERE, OTA, OTA_HASH, STOCK_APP, UPDATER,
                       arm, check, check_selected, digest, snapshot)

PACKAGE = HERE / "ota-app-K11Plus-LOCAL-retry-off-1.1.116.260508.img"
APP_HASH = "db05ee5fe29e04d357d031f1ecee1cf8385002dca4f0667ecebd04b0dee76fb6"
USB_HASH = "5646392d723077738e84b97923fc69c246ecdd88e3e9b078ea5dff8a52dbab95"
VERSION = "1.1.116.260508"


def read_source(stock, name, expected):
    src = subprocess.check_output(["unsquashfs", "-cat", str(stock),
                                   "opt/wlab/sweepbot/bin/" + name])
    check(digest(src) == expected, "Unexpected firmware script")
    return src.decode()


def functions(src, names):
    blocks = []
    for name in names.split():
        pos = src.index("function " + name)
        end = src.index("\n}", pos)
        blocks.append(src[pos:end + 2])
    return "\n".join(blocks) + "\n"


def scripts(stock):
    usb = read_source(stock, "usb_event_proc.sh", USB_HASH)
    src = read_source(stock, "update-robotic", UPDATER)
    # Only the commands required by the pinned routines. No external PATH,
    # no devices, no mounting, no real service operations or power controls.
    base = """
set -eE
tool() { "$EMU" -L "$SYS" "$SYS/usr/bin/busybox" "$@"; }
sync() { :; }
sleep() { :; }
log() { :; }
LogToConsole() { :; }
LogToFile() { :; }
"""
    for command in "awk expr cut md5sum tail head sed wc cat basename find ls".split():
        base += command + '() { tool ' + command + ' "$@"; }\n'
    frontend = functions(usb, "disk_check do_ota")
    frontend = frontend.replace("/data/", "lab/").replace("/dev/iio/robot_leds/led_ctl", "lab/led")
    frontend = frontend.replace("/mnt", "media")
    start = usb.index("if [ -d /mnt/ota ]; then")
    end = usb.index("\nfi", usb.index("   do_ota ", start)) + 3
    usb_selector = usb[start:end].replace("/mnt", "media")
    front = base + """
DEV_NAME=absent
mpg123() { :; }
umount() { [[ "$1" == media ]]; }
df() { printf 'fixture\\na b c %s\\n' "$FREE_KB"; }
cp() {
  [[ "$1" == media/* && "$2" == lab/cache/ ]] || exit 80
  tool cp "$@"
}
""" + frontend + """
OTA_DIR_NAME=
""" + usb_selector + "\nexit 89\n"
    names = ("IsZipCompress IsSquashXzComperss Md5Check DeviceTypeCheck SectorCheck "
             "GetVersion NoteExpectVersion UpgradeApp UpgradeProcess CheckUpgradeResult")
    update = functions(src, names)
    update = update.replace("/overlay", "slots").replace("/meta/", "fixture/")
    constants = ("HEAD_LINE DATA_LINE OLD_TYPE SU1_SN MODEL_K11 MODEL_K20 MODEL_K20_PRO "
                 "RET_OK RET_ERROR RET_MD5_ERROR RET_TYPE_ERROR RET_SECTOR_ERROR RET_UPGRADING "
                 "STATUS_SUCCESS STATUS_UPGRADE").split()
    declarations = "\n".join(next(l for l in src.splitlines() if l.startswith(key+"="))
                              for key in constants)
    harness = base + declarations + """
RET_VALUE=$RET_OK
HEAD_FILE=lab/header
UPGRADE_FILE=lab/application
RESULT_FILE=lab/result
EXPECT_VERSION_FILE=lab/expect
REAL_VERSION_FILE=lab/version
UPGADE_SUCC_FILE=lab/version_ok
StopService() { echo stop-requested >> lab/events; }
NoteUpdateStatus() { :; }
DeleteUpgradePackage() { :; }
CleanAppOverlayUpper() { echo overlay-cleanup-requested >> lab/events; }
systemctl() { [[ "$*" == reboot ]] || exit 82; echo reboot-requested >> lab/events; }
chmod() { [[ "$*" == "777 lab/version_ok" ]] || exit 83; }
hexdump() { "$EMU" -L "$SYS" "$SYS/usr/bin/hexdump" "$@"; }
unzip() { "$EMU" -L "$SYS" "$SYS/usr/bin/unzip" "$@" 2>lab/zip-probe; }
rm() {
    case "$*" in
        "-rf slots/app1.img"|"-rf slots/app2.img") tool rm -f "$2" ;;
        "lab/expect -f") tool rm -f lab/expect ;;
        "lab/cache/"*) [[ "$1" == "$INPUT_FILE" && $# == 1 ]] || exit 84; tool rm "$1" ;;
        *) exit 85 ;;
    esac
}
mv() {
    [[ "$1" == lab/application && ( "$2" == slots/app1.img || "$2" == slots/app2.img ) ]] || exit 86
    tool mv "$@"
}
""" + update
    transaction = harness + """
INPUT_FILE=$(cut -d= -f2 lab/upgrade/upgrade_request)
[[ "$INPUT_FILE" == lab/cache/* && -f "$INPUT_FILE" ]] || exit 87
UpgradeProcess 1 1
[[ "$SECTOR" == app && "$APP_STATUS" == success ]] || exit 88
"""
    return front, transaction, harness + "\nCheckUpgradeResult\n"


def shell(work, source, allowed=(0,)):
    result = arm(work, [BIN/"bash", "--noprofile", "--norc", "-s"], source)
    if result.returncode not in allowed:
        raise RuntimeError((result.returncode, result.stdout, result.stderr))
    for line in result.stderr.splitlines():
        # The stock Bash function contains a redundant 'break' outside its loop.
        if "break: only meaningful" not in line:
            raise RuntimeError(line)
    return result.returncode


def cycle(work, routines, package, active, label, free=65536, wrong_model=False):
    front, install, post = routines
    lab = work/"lab"
    media = work/"media"/("OTA" if active == 1 else "ota")
    slots = work/"slots"
    for folder in [lab/"cache", lab/"upgrade", media, work/"fixture"]:
        folder.mkdir(parents=True)
    (work/"fixture/model").write_text("S-K11\n")
    (work/"fixture/sn").write_text("TEST-OTHER\n" if wrong_model else "SY6-FIXTURE\n")
    filename = PACKAGE.name if label != "stock" else "ota-app-K11Plus-stock-test.img"
    (media/filename).write_bytes(package)
    before = snapshot(slots)
    shell(work, f"FREE_KB={free}\n"+front)
    request = lab/"upgrade/upgrade_request"
    if free < 4096:
        check(not request.exists() and not any((lab/"cache").iterdir())
              and before == snapshot(slots), "Unexpected transfer")
        print("PASS insufficient space, no transfer or slot change")
        return
    check(request.read_text().strip() == "file=lab/cache/"+filename, "No USB handoff")
    check((lab/"cache"/filename).read_bytes() == package, "Staging mismatch")
    status = shell(work, install, allowed=(0,1))
    result = (lab/"result").read_text().strip()
    if label in ("damaged", "wrong-family"):
        expected = 1 if label == "damaged" else 2
        check(status == 1 and result.endswith(f"ret={expected}") and before == snapshot(slots)
              and not (lab/"expect").exists() and (lab/"events").read_text().splitlines() == ["stop-requested"],
              "Invalid candidate did not stop as expected")
        print("PASS", label, "rejected after service stop request, neither slot changed")
        return
    check(status == 0 and result == "upgrade app success, ret=0", "Application update failed")
    check((lab/"events").read_text().splitlines() ==
          ["stop-requested","overlay-cleanup-requested","reboot-requested"], "Unexpected effects")
    check((lab/"expect").read_text().strip() == VERSION, "Expected version not written")
    selected = 3-active
    check((slots/".INFO").read_text().splitlines() ==
          [f"APP_DIR=app{selected}", "app1_status=okay", "app2_status=okay"], "Slot mismatch")
    after = snapshot(slots)
    check(after[f"app{active}.img"] == before[f"app{active}.img"], "Original changed")
    check(after[f"app{selected}.img"] != before[f"app{selected}.img"], "Target slot unchanged")
    check(after[f"app{selected}.img"] == digest(package[155:]), "Readback mismatch")
    print(f"PASS {label} selected from {media.name}, staged, validated and selected slot {selected} from slot {active}")
    local = label == "local"
    check_selected(work, selected, local)
    tree = work/("readback-local" if local else "readback-stock")
    (lab/"version").write_bytes((tree/"opt/wlab/sweepbot/VERSION").read_bytes())
    shell(work, post)
    check((lab/"version_ok").read_text().strip() == f"version={VERSION};", "Version mismatch")
    print("PASS expected version matches extracted VERSION")


def main():
    os.umask(0o077)
    check(digest(OTA.read_bytes()) == OTA_HASH and digest(CANDIDATE.read_bytes()) == EXPECTED,
          "Unknown files")
    with zipfile.ZipFile(OTA) as archive:
        original = archive.read("06_app_update.img")
    candidate = PACKAGE.read_bytes()
    check(digest(original) == STOCK_APP and digest(candidate) == APP_HASH, "Wrong release")
    check(candidate[155:] == CANDIDATE.read_bytes(), "Local payload mismatch")
    print("K11+ ARM64 offline package rehearsal using 1.1.116 and a synthetic SY6 model fixture")
    print("Pinned inputs only. Storage capacity, service stops, overlay cleanup, reboot and sync simulated.")
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        stock = base/"stock.sqfs"
        stock.write_bytes(original[155:])
        routines = scripts(stock)
        for label, start in [("space",1),("damaged",1),("wrong-family",2),("local",1),("local",2)]:
            work = base/f"{label}-{start}"
            slots = work/"slots"
            slots.mkdir(parents=True)
            (slots/".INFO").write_text(f"APP_DIR=app{start}\napp1_status=okay\napp2_status=okay\n")
            for n in (1,2):
                (slots/f"app{n}.img").write_bytes(original[155:])
            payload = candidate[:-1] if label == "damaged" else candidate
            cycle(work, routines, payload, start, label, 1024 if label == "space" else 65536,
                  wrong_model=(label == "wrong-family"))
            if label == "local":
                for folder in ["lab","media","fixture"]:
                    (work/folder).rename(work/("previous-"+folder))
                # The old active slot still holds stock. Seed it with the local
                # image so selecting it without writing stock cannot pass.
                (slots/f"app{start}.img").write_bytes(candidate[155:])
                cycle(work, routines, original, 3-start, "stock")
    print("PASS offline 1.1.116 package rehearsal. No live upgrade, boot or 1.1.107 compatibility test.")


if __name__ == "__main__":
    main()
