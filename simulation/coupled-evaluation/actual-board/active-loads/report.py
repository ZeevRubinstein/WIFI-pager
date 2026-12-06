"""Write the evidence report without equating envelope checks to silicon proof."""
import pathlib,json,hashlib
HERE=pathlib.Path(__file__).resolve().parent;PROJECT=HERE.parents[3]
d=json.loads((HERE/'verification.json').read_text());status=json.loads((HERE/'model-status.json').read_text())
lines=['POWER IC MODEL REVIEW AND ACTUAL-FIRMWARE ACTIVITY TESTS','5 December 2026','',
'RESULT: nominal firmware integration tests completed within explicitly bounded models. Full electrical/model qualification is NOT complete.',
f'Functional checks: {d["passed"]}/{d["total"]}. Unresolved automated model qualifications: {len(d["qualification_failures"])}.',
'Both JLCPCB and PCBWay board files, production source files and production application/boot bytes remain unchanged.',
'', '1. POWER IC MODEL VALIDATION',
'']
for p in status['parts']:
 lines.extend([f'{p["ref"]} {p["part"]}: {p["status"]}',p['evidence'],'Primary source: '+p['source'],''])
lines+=['Unresolved qualification results:']+[x['check']+': '+x['reason'] for x in d['qualification_failures']]
lines+=['','2. WI-FI / DISPLAY / MOTOR THROUGH USB REMOVAL AND REATTACHMENT','']
for r in d['runs']:
 lines.extend([r['run'],f'  {r["simulated_s"]:.3f} simulated seconds; {r["pages"]} real pages displayed and replies saved.',f'  MCU rail {r["rail_min_v"]:.4f}..{r["rail_max_v"]:.4f} V; LCD rail {r["lcd_min_v"]:.4f}..{r["lcd_max_v"]:.4f} V.',f'  Peak modeled battery discharge {r["peak_battery_discharge_a"]*1000:.1f} mA; motor {r["peak_motor_a"]*1000:.1f} mA.',f'  {r["tx_packets"]} outgoing and {r["rx_packets"]} incoming Ethernet frames recorded by the virtual Wi-Fi path.',f'  {r["pixels_written"]:,} actual firmware SPI pixels; motor pulse widths '+', '.join(f'{1000*x:.2f} ms' for x in r['motor_width_s']), ''])
lines += ['Each USB cycle run removes USB twice and reconnects once, during firmware motor pulses with backlight and a packet-triggered transmit-load envelope active. The backend runs the project\'s real service, identity, renderer and SQLite code. Normal production firmware joins a synthetic WPA2 network, obtains time and uses verified TLS; only the NVS configuration differs. No diagnostic firmware or test-jumper circuit is used.',
'','3. BATTERY-ONLY OPERATION','',
'The separate battery-only run starts with the external USB cable open, including CC, with a 3.4V cell boundary. Wi-Fi association, complete received bitmap contents, key selection and real backend reply persistence are checked. Both production ADC channels continue converting. This is a short functional test, not a battery capacity/runtime or cold power-on reset qualification.',
'','4. WHAT THE CIRCUIT COUPLING INCLUDES','',
'77 actual power/key R/C/L components, copied with values and nets from the PCB export, plus U2–U10 model instances, Q1/Q2/Q3, D3 and the external display/motor/battery boundaries. Both boards independently match 467 pad connections and component values. The check detects a deliberately removed C2. MCU decoupling, reset RC and four key RC networks were missing from an earlier draft; those runs are retained only as history. Final acceptance runs include them. Keys are actuated as physical switch closures, then sampled through the solved RC nodes.',
'U4 retains the exact previously qualified numerical port and both physical supply connections to VBUS. The MCU drives real charger enable and Q3 current-limit branches, while solved battery/VBUS divider voltages feed actual ADC peripheral conversions. Every accepted analog point after the 250ms startup settling period is checked for valid MCU and LCD supplies. The emulator is not allowed to continue through an undetected modeled supply collapse.',
'SPI route and timing checks use the actual firmware pin configuration. DcsPanel interprets the actual ST7789 byte stream; every 76,800 content pixel of each page and the 66,880 non-footer pixels of each selected choice match the backend bitmap. U8 is a static electrical boundary: individual 10MHz analog edges, ringing and setup/hold margin are NOT simulated in the coupled run.',
'','5. LOAD AND PHYSICAL LIMITS','']
for name,text in status['load_boundaries'].items():lines.extend([name+': '+text,''])
lines+=['Modeling caveats: U2 charging termination/safety timers/thermal behavior, U6 debounce, U9 flying-capacitor switching, U10 fault/retry timing, ESD, regulator ripple, PCB copper/parasitic extraction, RF behavior and motor mechanics are not validated. R10/R11 and D1 USB data/ESD are outside this power/Wi-Fi test; D2 CC ESD leakage/capacitance is not modeled.',
'The heavy-load scenario uses TX 355mA + LCD logic 100mA + U8 dynamic 3mA + all four backlight channels + stalled motor at minimum resistance. Both 50us and 25us trapezoidal runs complete, including both U4 thermal cutoffs. The previous refined run failed at exactly VBUS=3.3V because the authored U2 model omitted documented hysteresis; adding and independently testing that hysteresis resolves this corner. Gear still fails/stalls on attachment, so the supported solver for this combined model is explicitly trapezoidal. This refinement does not cure the unavailable or unqualified vendor models for other ICs. Superseded runs before full passive coverage and model corrections remain in history.',
'','6. REPRODUCTION AND EVIDENCE','',
'Run reproduce.sh using the installed local toolchain. Local-loopback permission is required; no public tunnel or paid simulator is used. Private synthetic WPA2/TLS/NVS material remains under private/ with directory mode 0700. The standalone vendor tests and failed numerical experiments are retained under qualification/. Heavy-load stress refinement failure is deliberately preserved rather than replaced by a reduced load.',
'verification.json: functional checks and separate unresolved qualifications.',
'model-status.json: per-IC scope and primary datasheet sources.',
'passive-coverage.json: exact included net/value mapping and explicit exclusions.',
'runs/*: complete analog/MCU traces, actual circuit decks, serial/network logs, API logs, events and raw SPI frames.',
'active-power-feedback.png / lcd-from-firmware.png: visualizations of those recorded results.',
'evidence-manifest.json: source, model, firmware, PCB and result hashes.']
(HERE/'report.txt').write_text('\n'.join(lines)+'\n')
manifest={}
for f in HERE.rglob('*'):
 if not f.is_file() or any(x in f.relative_to(HERE).parts for x in ['private','target','__pycache__','history']) or f.name=='evidence-manifest.json':continue
 manifest[str(f.relative_to(PROJECT))]=hashlib.sha256(f.read_bytes()).hexdigest()
for f in [PROJECT/'design-studies/compact-radio/electronics/Pager-Compact-direct-jlc.kicad_pcb',PROJECT/'design-studies/compact-radio/electronics/Pager-Compact-direct-pcbway.kicad_pcb',HERE.parent/'build/pager.bin',HERE.parent/'build/firmware.elf',HERE.parent/'usb-removal/TLV7041-ngspice.lib']:
 manifest[str(f.relative_to(PROJECT))]=hashlib.sha256(f.read_bytes()).hexdigest()
for f in [PROJECT/'api/service.mjs',PROJECT/'api/identity.mjs',PROJECT/'api/render.mjs',PROJECT/'api/pager-render',PROJECT/'design-studies/compact-radio/electronics/integrated.net.xml',HERE.parent/'build/source-manifest.json']:
 manifest[str(f.relative_to(PROJECT))]=hashlib.sha256(f.read_bytes()).hexdigest()
(HERE/'evidence-manifest.json').write_text(json.dumps(manifest,indent=2)+'\n');print('Report and',len(manifest),'evidence hashes written')
