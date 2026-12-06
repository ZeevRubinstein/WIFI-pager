"""Cross-check saved observations and preserve the limits of the display evidence."""
from pathlib import Path
import collections
import hashlib
import json
import re
import zipfile

HERE = Path(__file__).resolve().parent
ACTIVE = HERE.parent
ROOT = HERE.parents[4]
run = json.loads((HERE / "startup-observation/result.json").read_text())
rows = [json.loads(s) for s in (HERE / "startup-observation/trace.jsonl").read_text().splitlines()]
log = (HERE / "startup-observation/serial-spi.log").read_text()
transfers = [(int(n), int(rx), int(d,16), int(u,16)) for n,rx,d,u in re.findall(
    r'\[spi2\] transfer tx=(\d+) rx=(\d+): .*?\(dma_conf (0x[0-9a-f]+), user (0x[0-9a-f]+)\)',log)]
assert run["completed"] and run["simulated_s"] >= 3
assert len(rows) == run["rows"]
assert len(transfers) == run["transfers"] == rows[-1]["spi"]["transfers"]
assert sum(x[0] for x in transfers) == run["spi_bytes"] == rows[-1]["spi_bytes"]
assert all(r["bad_routes"] == 0 for r in rows)
assert all(r["spi"]["cycles"] == r["state"][0] for r in rows)
assert all(a["spi"]["transfers"] <= b["spi"]["transfers"] for a,b in zip(rows,rows[1:]))
assert all(a["spi_bytes"] <= b["spi_bytes"] for a,b in zip(rows,rows[1:]))
assert rows[-1]["state"][4] > 0 and rows[-1]["state"][6] > 0
active_rows = [r for r in rows if r["spi"]["transfers"]]
config_names = ["ctrl", "clock", "user", "misc", "dma_conf", "clk_gate"]
configs = {tuple(r["spi"][k] for k in config_names) for r in active_rows}
assert len(configs) == 1
config = dict(zip(config_names, next(iter(configs))))
# Decode the actual installed IDF S3 register definitions, not requested Hz.
assert config["clk_gate"] & 7 == 7  # source=PLL80, active, gate enabled
assert config["clock"] & (1<<31) == 0
pre = ((config["clock"] >> 18) & 15) + 1
n = ((config["clock"] >> 12) & 63) + 1
h = ((config["clock"] >> 6) & 63) + 1
l = (config["clock"] & 63) + 1
freq = 80_000_000 / (pre*n)
assert l == n and h*2 == n
assert config["misc"] & (1<<29) == 0 and config["user"] & (1<<9) == 0
assert config["ctrl"] == 0  # no bit-order/lane changes in sampled configuration
assert all(d & (1<<28) == 0 for _,_,d,_ in transfers)
assert not re.search(r'\[spi2\].*by DMA|\[spi2\] dma data', log)
assert freq == 10_000_000

ibis = (HERE / "sources/scam008.ibs").read_text(encoding="latin1")
corners=[]
for m in re.finditer(r'^\[Model\]\s+(\S+)(.*?)(?=^\[Model\]|^\[End\])',ibis,re.M|re.S|re.I):
    v=re.search(r'^\[Voltage Range\]\s+([^\r\n]+)',m.group(2),re.M|re.I)
    if v:
        corners.append(dict(model=m.group(1),typ_min_max_v=list(map(float,v.group(1).split()))))
assert len(corners) == 9
with zipfile.ZipFile(HERE / "sources/scaj008.zip") as z:
    encrypted = bool(re.search(r'^\.prot\b',z.read("sn74lvc244a_process.lib").decode("latin1"),re.M|re.I))
assert encrypted
routes = json.loads((HERE / "routes.json").read_text())
max_length_difference_mm = 0.0
for name, a in routes["boards"]["jlc"]["nets"].items():
    b = routes["boards"]["pcbway"]["nets"][name]
    for key in ["segment_count", "via_count", "widths_mm", "components"]:
        assert a[key] == b[key], (name,key)
    assert a["by_layer_mm"].keys() == b["by_layer_mm"].keys()
    differences = [abs(a["centerline_mm"]-b["centerline_mm"])]
    differences += [abs(v-b["by_layer_mm"][layer]) for layer,v in a["by_layer_mm"].items()]
    max_length_difference_mm = max(max_length_difference_mm,*differences)
    assert max(differences) <= 1e-9, (name,differences)
protected = json.loads((HERE / "protected-before.json").read_text())
assert all(hashlib.sha256((ROOT/p).read_bytes()).hexdigest()==h for p,h in protected.items())
assert (HERE / "observer/src/environment.rs").read_bytes() == (ACTIVE / "bridge/src/environment.rs").read_bytes()

result = dict(
    status="CONFIGURATION_OBSERVED; DISPLAY_TIMING_AND_U8_ANALOG_PATH_NOT_QUALIFIED",
    simulated_s=run["simulated_s"],wall_s=run["wall_s"],sample_count=len(rows),
    active_register_samples=len(active_rows),transfer_count=len(transfers),
    transfer_bytes=sum(t[0] for t in transfers),dma_tx_transfer_count=0,
    spi_registers_hex={k:hex(v) for k,v in config.items()},
    spi_decode=dict(source_hz=80_000_000,predivider=pre,n=n,h=h,l=l,hz=freq,
                    mode=0,msb_first=True,nominal_period_ns=1e9/freq,
                    nominal_high_ns=1e9*pre*h/80_000_000,nominal_low_ns=1e9*pre*(n-h)/80_000_000,
                    scope="register-derived nominal clock, not measured pin transitions; samples every ~5 ms"),
    actual_board_pin_routes_checked_per_vendor=routes["checked_native_pad_nets_per_board"],
    unchanged_protected_files=len(protected),
    native_route_geometry_comparison="Ten display nets match recorded statistics; summed lengths agree within 1e-9 mm numerical tolerance",
    max_route_sum_difference_mm=max_length_difference_mm,
    modeled_rail_ranges_v={n:[min(r["circuit"][n] for r in rows),max(r["circuit"][n] for r in rows)] for n in ["+3V3","LCD_2V8"]},
    u8_alternatives=dict(ibis_voltage_corners=corners,hspice_process_encrypted=encrypted,
                         exact_2v8_characterization_established=False,alternative_promoted=False),
    nominal_dc_screen=dict(shared_lcd_supply_v=2.8,u8_voh_min_v=2.6,u8_vol_max_v=.2,
                           panel_vih_min_v=1.96,panel_vil_max_v=.84,
                           high_margin_v=.64,low_margin_v=.64,
                           conditions="At common 2.8 V, steady load <=100 uA; TI -40..85 C, panel DC -30..70 C. Not edge/supply-sequence qualification."),
    findings=[
        "Existing spi2_timing delay is implemented only for DMA; all observed firmware transfers use non-DMA FIFO.",
        "Non-DMA transfers reach BoardModel and finish_transfer immediately; nominal serial bit durations are not charged.",
        "BoardModel delivers byte buffers directly to DcsPanel; no SCK/MOSI bit waveform passes through the ngspice U8 channels.",
        "Source topology matches both frozen boards, but that cannot establish analog display integration.",
        "Prior ~2.999 simulated-second message results are functional observations, not five-second physical timing acceptance.",
        "U8 data sheet supports steady logic compatibility; exact 2.8 V edge propagation, ringing and skew remain unqualified."
    ],
)
(HERE / "review.json").write_text(json.dumps(result,indent=2)+"\n")
print(json.dumps({k:result[k] for k in ["status","simulated_s","transfer_count","dma_tx_transfer_count","spi_decode","unchanged_protected_files"]},indent=2))
