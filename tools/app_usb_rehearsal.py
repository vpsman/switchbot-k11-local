"""Build and check the fixed USB application archive entirely offline."""
from pathlib import Path
import tempfile
import zipfile
import os

from slot_test import ROOT, STOCK_APP
from package_test import (HERE, OTA, OTA_HASH, PACKAGE, APP_HASH, cycle, scripts,
                          digest, check, shell)

ARCHIVE = HERE.parent / "K11-Plus-LOCAL-1.1.116-APP-ONLY-USB.zip"
ENTRY = "ota/" + PACKAGE.name


def boot_selector():
    init = (ROOT / "usr/sbin/init").read_bytes()
    check(digest(init) == "fd45d9c04e71e6c995e81fb344021a69dd6fddf5b36b74a974c4e19cb5d3787d",
          "Unexpected boot script")
    src = init.decode()
    body = src[src.index("        eval `cat ${MOUNT_INFO}"):src.index("            if [ -d ${MUSIC_DIR} ]; then")]
    # Only the .INFO selection and format branch. Log the mount request instead of doing it.
    tool = """
set -e
OVERLAY_PART=slots
MOUNT_INFO=slots/.INFO
tool() { "$EMU" -L "$SYS" "$SYS/usr/bin/busybox" "$@"; }
hexdump() { "$EMU" -L "$SYS" "$SYS/usr/bin/hexdump" "$@"; }
cat() { tool cat "$@"; }
awk() { tool awk "$@"; }
sed() { tool sed "$@"; }
grep() { tool grep "$@"; }
rm() { exit 91; }
unzip() { exit 92; }
mount() { echo "$*" > lab/boot-selection; }
"""
    return tool + "\n".join(l for l in src.splitlines() if l.startswith('IMG_TYPE_'))+'\n'+body+'\nfi\n'


def run():
    os.umask(0o077)
    check(digest(OTA.read_bytes()) == OTA_HASH and digest(PACKAGE.read_bytes()) == APP_HASH,
          "Unrecognized input")
    with zipfile.ZipFile(OTA) as z:
        stock = z.read('06_app_update.img')
    check(digest(stock) == STOCK_APP, "Unexpected reference component")
    with tempfile.TemporaryDirectory(dir=HERE) as tmp:
        base = Path(tmp)
        stage = base / ARCHIVE.name
        with zipfile.ZipFile(stage,'x') as z:
            member = zipfile.ZipInfo(ENTRY,date_time=(2026,12,22,0,0,0))
            member.external_attr = 0o100600 << 16
            z.writestr(member,PACKAGE.read_bytes())
        with zipfile.ZipFile(stage) as z:
            check(z.namelist()==[ENTRY] and z.testzip() is None,"Bad USB tree")
            app = z.read(ENTRY)
        check(digest(app)==APP_HASH and app[155:159]==b'hsqs' and
              app.split(b'\n')[1:4]==[b'type=SY', b'sector=app', b'version=1.1.116.260508'],
              "Wrong payload")
        print('PASS one application image',ENTRY,len(app),'bytes SHA256',digest(app))
        print('No Bluetooth, bootloader, kernel, root filesystem or dock component.')
        fs = base/'stock.sqfs'
        fs.write_bytes(stock[155:])
        front,install,post=scripts(fs)
        front=front.replace('DEV_NAME=absent','DEV_NAME=media').replace('mpg123() { :; }', """
mpg123() {
  echo "${1##*/}" >> lab/prompts
  if [[ "$1" == */U003.mp3 ]]; then DEV_NAME=absent; fi
  return 0
}""")
        install = """
UpgradeAll() { exit 93; }
UpgradeMcu() { exit 94; }
UpgradeBtMcu() { exit 95; }
UpgradeUboot() { exit 96; }
UpgradeKernel() { exit 97; }
UpgradeRootfs() { exit 98; }
""" + install
        for active in (2,1):
            work = base / str(active)
            slots = work/'slots'
            slots.mkdir(parents=True)
            (slots/'.INFO').write_text(f'APP_DIR=app{active}\napp1_status=okay\napp2_status=okay\n')
            for n in (1,2):
                (slots/f'app{n}.img').write_bytes(stock[155:])
            cycle(work,(front,install,post),app,active,'local',free=73000)
            check((work/'lab/prompts').read_text().splitlines()==['U007.mp3','U003.mp3','U004.mp3'],
                  'Unexpected prompt order')
            shell(work,boot_selector())
            selected=(work/'lab/boot-selection').read_text().strip()
            check(selected == f'slots/app{3-active}.img /app','Boot selector mismatch')
            print('PASS copy, remove, update prompts and verified boot script selection',selected)
        print('Offline ARM64 emulation, 1.1.116 update routines. Temporary slots and simulated mount requests.')
        print('No 1.1.107 updater executable, physical boot, automatic rollback or live Matter test.')
        if ARCHIVE.exists():
            check(ARCHIVE.read_bytes()==stage.read_bytes(),'Unexpected existing output')
        else:
            stage.rename(ARCHIVE)
        print('ZIP SHA256',digest(ARCHIVE.read_bytes()))


if __name__ == '__main__':
    run()
