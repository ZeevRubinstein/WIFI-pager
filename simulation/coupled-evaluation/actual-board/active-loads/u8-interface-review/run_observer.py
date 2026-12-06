"""Read-only SPI observations while the existing application drives actual board nets.

No new backend or network tunnel. This is a configuration/transport-path check,
not a nanosecond electrical U8 model or a claim of real display latency.
"""
from pathlib import Path
import hashlib
import json
import math
import os
import select
import shutil
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
ACTIVE = HERE.parent
ROOT = ACTIVE.parents[3]
sys.path.insert(0, str(ACTIVE))
from active_circuit import ActiveCircuit

OUT = HERE / "startup-observation"
PRIVATE = HERE / "private"
assert not OUT.exists(), "Preserve the previous run; do not silently overwrite it"
OUT.mkdir()
PRIVATE.mkdir(mode=0o700, exist_ok=True)
os.chmod(PRIVATE, 0o700)
shutil.copyfile(ACTIVE / "private/ap.txt", PRIVATE / "ap.txt")
os.chmod(PRIVATE / "ap.txt", 0o600)
baseline = json.loads((HERE / "protected-before.json").read_text())
assert all(hashlib.sha256((ROOT / p).read_bytes()).hexdigest() == h for p, h in baseline.items())
original = (ACTIVE.parent / "build/pager.bin").read_bytes()
image = (ACTIVE / "private/pager.bin").read_bytes()
assert image[:0x7e0000] == original[:0x7e0000]
assert image[0x7f0000:] == original[0x7f0000:]
assert (HERE / "observer/src/environment.rs").read_bytes() == (ACTIVE / "bridge/src/environment.rs").read_bytes()

spi_names = ["cycles", "transfers", "ctrl", "clock", "user", "user1", "user2", "data_length", "misc", "dma_conf", "clk_gate"]
start = time.monotonic()
p = None
c = None
t = 0.0
rows = 0

def cmd(value):
    p.stdin.write(value + "\n")
    p.stdin.flush()
    if not select.select([p.stdout], [], [], 30)[0]:
        raise TimeoutError("Observer command timeout: " + value.split()[0])
    line = p.stdout.readline().strip()
    if not line:
        raise RuntimeError("Observer ended during " + value.split()[0])
    return line

def signals(r):
    for pin, net in [(1, "BAT_ADC"), (2, "VBUS_ADC")]:
        assert -0.001 <= r[net] <= 3.3, (net, r[net])
        cmd(f"adc {pin} {max(0, r[net])}")
    for pin, net in [(7, "CHARGING_N"), (8, "POWER_GOOD_N"), (37, "CC_OUT1"), (38, "CC_OUT2")]:
        assert not 0.25 * r["+3V3"] < r[net] < 0.75 * r["+3V3"], (net, r[net])
        cmd(f'gpio {pin} {int(r[net] > 0.75 * r["+3V3"])}')
    for pin, net in c.keys.items():
        cmd(f'gpio {pin} {int(r[net] > 0.5 * r["+3V3"])}')
    assert r["EN"] > 0.75 * r["+3V3"]
    assert 2.5 < r["LCD_2V8"] < 3.0
    assert r["VSYS"] >= 2.4
    cmd(f'power {r["LCD_2V8"]}')

try:
    with (OUT / "serial-spi.log").open("w") as serial, (OUT / "trace.jsonl").open("w") as trace:
        c = ActiveCircuit(50, method="trap")
        c.cmd("alter Vcell = 3.4")
        c.inputs(False, 5, 22000, 10000, 0, 0, False, False, 0.1)
        c.peripherals(0, 0, 3.3)
        (OUT / "actual-power.cir").write_text(c.deck)
        held = c.initial()
        offset = held["time_s"]
        p = subprocess.Popen([
            str(HERE / "observer/target/release/pager-u8-observer"),
            str(ACTIVE.parents[1] / "roms/esp32s3_rev0_rom.elf"),
            str(ACTIVE / "private/pager.bin"),
            str(ACTIVE.parent / "build/firmware.elf"),
            str(PRIVATE),
        ], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=serial, text=True, bufsize=1)
        assert select.select([p.stdout], [], [], 30)[0], "observer did not start"
        assert p.stdout.readline().strip() == "ready"
        signals(held)
        lat = enable = 0
        tx_until = rx_until = 0.0
        awake = True
        busy = False
        last_pixels = 0
        while t < 3.0:
            if time.monotonic() - start > 180:
                raise TimeoutError("180-second run watchdog")
            load = 0.355 if t < tx_until else 0.145 if t < rx_until else 0.1
            c.inputs(False, 5, 22000, 10000, held["+3V3"] if lat & (1 << 12) else 0,
                     held["+3V3"] if lat & (1 << 13) else 0,
                     bool(enable & (1 << 12)), bool(enable & (1 << 13)), load)
            c.peripherals(lat, enable, held["+3V3"], awake, busy)
            r = c.advance(offset + t + 0.005)
            target = math.ceil((r["time_s"] - offset) * 1e6)
            state = list(map(int, cmd(f"run {target}").split()[1:]))
            cyc, lat, enable, br, bn, vr, vn, ins, c0, c1 = state
            t = cyc / 240e6
            raw = cmd("spi").split()
            assert raw[0] == "spi" and len(raw) == len(spi_names) + 1
            spi = dict(zip(spi_names, map(int, raw[1:])))
            activity = cmd("activity").split()
            pixels, spi_bytes, sleeping, on, bad, tx, rx, resets = map(int, activity[1:9])
            assert bad == 0, "Wrong SPI pin route"
            if tx:
                tx_until = t + 0.02
            if rx:
                rx_until = t + 0.02
            busy = pixels > last_pixels
            last_pixels = pixels
            awake = not sleeping
            trace.write(json.dumps(dict(mcu_s=t, spi=spi, state=state, pixels=pixels,
                                       spi_bytes=spi_bytes, bad_routes=bad, tx=tx, rx=rx,
                                       sleeping=sleeping, lcd_resets=resets, circuit=r)) + "\n")
            rows += 1
            signals(r)
            held = r
            if rows == 1 or int(t) > int((cyc - 1200000) / 240e6):
                print(json.dumps(dict(sim_s=t, transfers=spi["transfers"], pixels=pixels,
                                      clock=hex(spi["clock"]), dma_conf=hex(spi["dma_conf"]))), flush=True)
        assert spi["transfers"] > 0
        cmd("frame " + str(OUT / "startup.rgb565"))
        p.stdin.write("quit\n")
        p.stdin.flush()
        assert p.wait(timeout=10) == 0
    unchanged = all(hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == h for name, h in baseline.items())
    assert unchanged
    result = dict(completed=True, simulated_s=t, wall_s=time.monotonic()-start,
                  rows=rows, transfers=spi["transfers"], spi_bytes=spi_bytes, pixels=pixels,
                  unchanged_protected_files=len(baseline), observer_exit_code=p.returncode,
                  scope="actual firmware startup with actual power/key nets; SPI configuration observations only")
    (OUT / "result.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2), flush=True)
except Exception as exc:
    (OUT / "failure.json").write_text(json.dumps(dict(error=repr(exc), simulated_s=t, rows=rows), indent=2) + "\n")
    raise
finally:
    if p and p.poll() is None:
        p.terminate()
        p.wait(timeout=10)
    if c:
        (OUT / "ngspice.log").write_text("\n".join(c.lines))
