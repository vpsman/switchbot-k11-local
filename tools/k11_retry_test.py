"""Exercise the pinned ARM64 retry timer in memory with synthetic network state."""
import hashlib
import io
from pathlib import Path
import struct
import subprocess
import tempfile
import zipfile

from unicorn import Uc, UC_ARCH_ARM64, UC_MODE_ARM, UC_HOOK_CODE
from unicorn.arm64_const import (
    UC_ARM64_REG_LR, UC_ARM64_REG_PC, UC_ARM64_REG_SP, UC_ARM64_REG_X0,
    UC_ARM64_REG_X1, UC_ARM64_REG_X2, UC_ARM64_REG_X3, UC_ARM64_REG_X19,
    UC_ARM64_REG_X20, UC_ARM64_REG_X21,
    UC_ARM64_REG_X22,
)

OTA = Path(__file__).resolve().parents[1] / "stock.img"
OTA_HASH = "d32d271848d9658c260216b3066b09308ae6b1cca7b02560171314047c2b2b6f"
ELF_HASH = "302988b28aaa68395662693c211752eb1c149fa3ef7844dc12332d959723a2dc"


def check(ok, message):
    if not ok:
        raise ValueError(message)


def read_runner():
    image = OTA.read_bytes()
    check(hashlib.sha256(image).hexdigest() == OTA_HASH, "Unexpected OTA, refusing test")
    with zipfile.ZipFile(io.BytesIO(image)) as archive, tempfile.TemporaryDirectory() as tmp:
        app = Path(tmp) / "app.img"
        app.write_bytes(archive.read("06_app_update.img"))
        elf = subprocess.check_output([
            "unsquashfs", "-cat", "-o", "155", str(app),
            "opt/wlab/sweepbot/lib/control_center/control_center_runner",
        ])
    check(hashlib.sha256(elf).hexdigest() == ELF_HASH, "Unexpected control center")
    return elf


def simulate(elf, saved_object=True, *, bound=True, retry_disabled=False):
    cpu = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    cpu.mem_map(0x200000, 0x540000)
    cpu.mem_write(0x200000, elf[0x200000:0x740000])
    cpu.mem_map(0x840000, 0x30000)
    cpu.mem_map(0x900000, 0x10000)

    def put(addr, value):
        cpu.mem_write(addr, struct.pack("<Q", value))

    def get(addr):
        return struct.unpack("<Q", cpu.mem_read(addr, 8))[0]

    # Populate the relevant virtual table entries from the ELF relative relocations.
    for off in range(0x1a7010, 0x1a7010 + 0x62580, 24):
        addr, kind, value = struct.unpack_from("<QQq", elf, off)
        if 0x85f698 <= addr <= 0x85f6d0 or 0x843a10 <= addr <= 0x843a68 or addr == 0x843260:
            check(kind == 1027, "Unexpected relocation type")
            put(addr, value)
    check(get(0x85f6a0) == 0x6a7798 and get(0x85f6a8) == 0x6a773c, "Timer layout changed")
    iot, timer, manager, capture = 0x900000, 0x901000, 0x902000, 0x903000
    put(iot + 360, timer)
    put(iot + 224, manager)
    put(timer, 0x85f698)
    put(timer + 40, 0x904000)
    put(manager, 0x843a10)
    put(capture, iot)
    put(capture + 128, capture)
    put(0x861f00, 0x905000)  # guest stack guard pointer
    calls = []
    starts = []
    # A one-entry event queue for exercising the real expired-timer loop.
    loop, heap, event = 0x904000, 0x904400, 0x904500
    clock_ms = 0
    expired = []
    # A synthetic nlohmann JSON object, either {} or {"wifi_data": {}}.
    # No real network settings. The unmodified parser checks the object type.
    settings, doc, tree, node = 0x906000, 0x907000, 0x907100, 0x907200
    put(settings, 0x8430d0)
    put(doc, 1)
    put(doc + 8, tree)
    if saved_object:
        put(tree + 16, node)
        put(node + 32, node + 48)
        put(node + 40, 9)
        cpu.mem_write(node + 48, b"wifi_data\0")
        put(node + 64, 1)
        put(node + 72, 0x907300)

    # Stub the app's dependency getters. Keep the actual hasWifiData method.
    provider, db, state = 0x908000, 0x908200, 0x908400
    put(iot + 112, provider)
    for obj in (provider, db, state):
        put(obj, obj + 128)
    getters = {0x600100: db, 0x600104: settings, 0x600108: state, 0x60010c: 1}
    put(provider + 128 + 56, 0x600100)
    put(db + 128 + 8, 0x600104)
    put(db + 128 + 24, 0x600108)
    put(state + 128 + 48, 0x60010c)

    def boundary(uc, pc, size, data):
        # Mock the scheduler, temporary object cleanup, logger and actual Wi-Fi operation.
        if pc in (0x37f1b0, 0x38c1c8, 0x3c4ba8):
            starts.append(pc)
        elif pc == 0x20d5e0:
            uc.reg_write(UC_ARM64_REG_X0, clock_ms * 1000000)
        elif pc == 0x61ac18:  # copy the synthetic std::function
            src = uc.reg_read(UC_ARM64_REG_X1)
            uc.mem_write(uc.reg_read(UC_ARM64_REG_X0), bytes(uc.mem_read(src, 32)))
        elif pc == 0x600110:
            expired.append(clock_ms)
        elif pc in getters:
            uc.reg_write(UC_ARM64_REG_X0, getters[pc])
        elif pc == 0x20db20:  # std::string::compare
            left, right = uc.reg_read(UC_ARM64_REG_X0), uc.reg_read(UC_ARM64_REG_X1)
            a = uc.mem_read(get(left), get(left + 8))
            b = uc.mem_read(get(right), get(right + 8))
            uc.reg_write(UC_ARM64_REG_X0, (a > b) - (a < b))
        elif pc == 0x20d860:  # libc memcmp
            n = uc.reg_read(UC_ARM64_REG_X2)
            a = uc.mem_read(uc.reg_read(UC_ARM64_REG_X0), n)
            b = uc.mem_read(uc.reg_read(UC_ARM64_REG_X1), n)
            uc.reg_write(UC_ARM64_REG_X0, (a > b) - (a < b))
        elif pc == 0x6a354c:
            calls.append(("schedule", uc.reg_read(UC_ARM64_REG_X1), uc.reg_read(UC_ARM64_REG_X2)))
            uc.reg_write(UC_ARM64_REG_X0, 1)
        elif pc == 0x6a33c0:
            calls.append("cancel")
        elif pc == 0x52feb8:
            calls.append("connectWifi")
        uc.reg_write(UC_ARM64_REG_PC, uc.reg_read(UC_ARM64_REG_LR))

    def stop_after_defer(uc, pc, size, data):
        uc.emu_stop()

    cpu.hook_add(UC_HOOK_CODE, stop_after_defer, begin=0x600000, end=0x600000)

    for pc in (0x6a354c, 0x6a33c0, 0x6508a4, 0x6b6854, 0x52feb8, 0x20d860, 0x20db20,
               0x20d5e0, 0x61ac18, 0x600110,
               0x37f1b0, 0x38c1c8, 0x3c4ba8, *getters):
        cpu.hook_add(UC_HOOK_CODE, boundary, begin=pc, end=pc)

    def run(start, end, x19=iot):
        cpu.reg_write(UC_ARM64_REG_SP, 0x90f000)
        cpu.reg_write(UC_ARM64_REG_X19, x19)
        cpu.reg_write(UC_ARM64_REG_X22, iot)
        cpu.emu_start(start, end, count=2000)
        check(cpu.reg_read(UC_ARM64_REG_PC) == end, "Unexpected execution path")
        return cpu.mem_read(timer + 49, 1)[0]

    # Enter the wifi_data branch of SettingDataImpl::fromJson with a stale true flag.
    cpu.mem_write(settings + 379, b"\x01")
    cpu.reg_write(UC_ARM64_REG_X20, settings)
    cpu.reg_write(UC_ARM64_REG_X21, doc)
    run(0x4e3604, 0x4e373c, 0x90f000 + 104)
    check(cpu.mem_read(settings + 379, 1)[0] == saved_object, "Settings flag")

    def check_save_branch(present):
        # Stop just before the JSON field is created or at the next field.
        run(0x4e48e8, 0x4e4ddc if present else 0x4e48f0, settings)
        if present:
            name = cpu.reg_read(UC_ARM64_REG_X1)
            check(cpu.mem_read(name, 10) == b"wifi_data\0", "Unexpected field")

    check_save_branch(saved_object)
    check(run(0x364df4, 0x364e18) == 0 and get(timer + 56) == 120000, "Initialization")
    # Inspect the actual function objects just before setCallback and ThreadPool::execute.
    run(0x364e18, 0x364e40)
    check(get(0x90f000 + 104) == 0x3633c8, "Unexpected timer callback")
    cpu.reg_write(UC_ARM64_REG_X3, capture)
    run(0x3634f0, 0x363524)
    worker = get(0x90f000 + 88)
    check(worker == 0x360c28, "Unexpected network worker")
    # Run startup with cloud services stubbed and cloud loss from the Wi-Fi check.
    # The cloud-up block is entered at the existing cancellation call.
    cpu.mem_write(iot + 264, bytes([bound]))
    cpu.reg_write(UC_ARM64_REG_X0, iot)
    cpu.reg_write(UC_ARM64_REG_LR, 0x600000)
    startup = run(0x35fa40, 0x600000)
    check(starts == ([0x37f1b0, 0x38c1c8, 0x3c4ba8] if bound else []), "Cloud startup")
    if startup:
        # addTimer uses the interval, expiry and repeat count at offsets 16/24/32.
        # Populate these from the intercepted scheduling call. The native event loop
        # decides whether to requeue. Count callbacks instead of running a real thread.
        _, period, repeat = calls[0]
        put(loop + 520, heap)
        put(loop + 528, heap + 8)
        put(heap, event)
        put(event + 16, period)
        put(event + 24, period)
        put(event + 32, repeat)
        put(event + 56, 0x600110)
        put(event + 64, 0x600110)
        for n in range(1, 31):
            for clock_ms in (120000 * n - 1, 120000 * n):
                cpu.reg_write(UC_ARM64_REG_X0, loop)
                cpu.reg_write(UC_ARM64_REG_LR, 0x600000)
                run(0x6a3070, 0x600000)
                check(len(expired) == clock_ms // 120000, "Unexpected timer cadence")
        check(get(event + 24) == 3720000, "Missing next event after one hour")
    print("  Account bound", bound, "cloud components started", len(starts),
          f"timer expiries over a simulated hour without cloud events {len(expired)}"
          if startup else "timer not scheduled at startup")
    # Inject a cloud connection and disconnection separately, even in the unbound
    # control case. These two injections test the handlers, not reachability.
    states = [startup, run(0x36dd34, 0x36dd48), run(0x3663f0, 0x366450)]
    off = retry_disabled or not saved_object
    check(states == ([0, 0, 0] if off else [1, 0, 1]), "Unexpected timer states")
    scheduled = ("schedule", 120000, 0)
    check(calls == ([] if off else [scheduled, "cancel", scheduled]), "Scheduler calls")
    print("Local" if retry_disabled else "Stock", "wifi_data object", saved_object,
          "startup / cloud up / cloud down", states, calls)

    if retry_disabled and saved_object:
        # Repeated cloud events must not re-arm the timer, even if a stale
        # timer was active when the first disconnect event arrived.
        cpu.mem_write(timer + 49, b"\x01")
        check(run(0x3663f0, 0x366450) == 0 and calls == ["cancel"],
              "Failed to cancel a previously active timer")
        calls.clear()
        for _ in range(32):
            check(run(0x3663f0, 0x366450) == 0, "Cloud loss armed the retry")
            check(run(0x36dd34, 0x36dd48) == 0, "Cloud recovery armed the retry")
        check(not calls, "Unexpected scheduling during cloud churn")
        print("  Previously active timer cancelled, 32 loss/recovery cycles without rescheduling")

    # Independently invoke the queued worker, even if the timer was suppressed.
    # This verifies the worker and its network-setup guard are unchanged.
    for configuring in (0, 1):
        calls.clear()
        cpu.mem_write(manager + 328, bytes([configuring]))
        cpu.reg_write(UC_ARM64_REG_X0, capture + 128)
        cpu.reg_write(UC_ARM64_REG_LR, 0x600000)
        run(worker, 0x600000)
        check(calls == ([] if configuring else ["connectWifi"]), "Worker dispatch")
        print("  Forced worker, provisioning", bool(configuring), calls)

    if not saved_object:
        # Check the writer with an empty and then a non-empty synthetic SSID.
        # Stop before file IO. No network provisioning or cloud calls are made.
        sample = 0x909000
        put(sample, sample + 16)
        put(sample + 32, sample + 48)
        for length in (0, 3):
            put(sample + 8, length)
            cpu.mem_write(sample + 16, b"lab\0" if length else b"\0")
            cpu.reg_write(UC_ARM64_REG_X0, settings)
            cpu.reg_write(UC_ARM64_REG_X1, sample)
            cpu.reg_write(UC_ARM64_REG_LR, 0x600000)
            # Stub the two std::string assignments. The flag write is native.
            if length:
                cpu.hook_add(UC_HOOK_CODE, boundary, begin=0x20d8f0, end=0x20d8f0)
            run(0x4e5a30, 0x4e5378 if length else 0x600000)
            check_save_branch(bool(length))
            print("  setWifiData with SSID length", length,
                  "would serialize wifi_data", bool(length))


if __name__ == "__main__":
    runner = read_runner()
    simulate(runner)
    simulate(runner, bound=False)
    simulate(runner, saved_object=False)
