"""ARM64 helpers for exercising two disposable application slots under QEMU."""
import contextlib
import hashlib
import io
import os
from pathlib import Path
import subprocess

from verify import HERE, LOCAL_HASH, OTA, OTA_HASH, RUNNER, check, simulate

ROOT = Path(os.environ["ROOTFS"]).resolve()
QEMU = Path(os.environ["QEMU"]).resolve()
CANDIDATE = HERE / "K11-1.1.116-local-app-lab.sqfs"
EXPECTED = "f030cfbd5cdbec2cbd6ed81f15e16cd17d9bd3566dc3a020776282dc145a0348"
STOCK_APP = "fd17d853b5144c23d3ff2ec9bf58b1ec9f87da3451ecc94fee4264a1afea0059"
UPDATER = "ea04deadc4f66931da88d03314ad6ddb27ca151ba9a1ce53d90cadf27230f11b"
ARM = [str(QEMU), "-L", str(ROOT)]
ENV = {"LC_ALL": "C", "PATH": "/nonexistent", "EMU": str(QEMU), "SYS": str(ROOT)}
BIN = ROOT / "usr/bin"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def arm(work, args, stdin=None):
    return subprocess.run(ARM + args, cwd=work, input=stdin, env=ENV,
                          timeout=60, capture_output=True, text=True)


def snapshot(slots):
    return {f.name: digest(f.read_bytes()) for f in slots.iterdir()}


def check_selected(work, selected, local):
    target = work / ("readback-local" if local else "readback-stock")
    proc = arm(work, [BIN/"unsquashfs", "-processors", "2", "-no-progress", "-d",
                      target, work/"slots"/f"app{selected}.img"])
    check(proc.returncode == 0, "ARM64 readback error")
    controller = (target/RUNNER).read_bytes()
    check((digest(controller) == LOCAL_HASH) == local, "Wrong controller")
    with contextlib.redirect_stdout(io.StringIO()) as trace:
        simulate(controller, retry_disabled=local)
    print(trace.getvalue().splitlines()[0].strip())
    lib = target/"opt/wlab/sweepbot/lib"
    for rel in ["control_center/control_center_runner", "matterapp_v2/matterapp_v2",
                "bt_bridge/bt_bridge", "meta_sweepbot/sweepbot"]:
        obj = lib / rel
        result = arm(work, ["-E", f"LD_LIBRARY_PATH={lib}:{ROOT}/usr/lib",
                            ROOT/"usr/lib/ld-linux-aarch64.so.1", "--list", obj])
        check(result.returncode == 0 and not result.stderr and "not found" not in result.stdout,
              f"Unresolved dependencies for {rel}")
        resolved = [line.split("=> ")[1].split(" (")[0] for line in result.stdout.splitlines()
                    if "=> " in line]
        check(resolved and all(Path(f).resolve().is_relative_to((lib if f.startswith(str(lib)) else ROOT).resolve())
                               for f in resolved), "Non-fixture dependency")
        print(f"  {obj.name} resolved {len(resolved)} shared libraries")
