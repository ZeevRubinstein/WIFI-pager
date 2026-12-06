Native interactive pager console — 6 December 2026

Open http://127.0.0.1:18793/ on this Mac. If the console server is stopped,
from the WIFI-pager directory run:
    node simulation/coupled-evaluation/interactive/server.mjs

Press Start native simulation. Wait for Device HTTPS request, send a message,
then Next -> OK -> OK to select, confirm and send a reply. Previous returns
to the message; Back cancels confirmation. USB disconnect/reconnect operates
the circuit input while the battery remains attached. Stop ends the owned
emulator and backend; the console server stays available for another run.
The old Wokwi console at port 18792 links here and remains separate.

This is computationally slow. The acceptance run took 254.22 wall seconds
for 12.00 simulated seconds. Allow roughly 1–2 minutes for boot/contact and
tens of wall seconds for a message. These are observed host timings, not
pager latency. Each session has a local resource limit of 110 simulated
seconds or 25 wall-clock minutes. No hosted subscription quota or public
tunnel is used. The first threshold reached ends the run.

WHAT RUNS
- The existing actual ESP32-S3 application binary, with only isolated test
  NVS configuration. Production source and both PCB layouts are unchanged.
- The previously tested isolated SPI FIFO bridge, not the older uncorrected
  active-loads executable. Byte-buffer delivery occurs after wire timing;
  the LCD image is decoded from its real RGB565 SPI framebuffer.
- Virtual WPA2 networking and the actual Mac API/renderer/SQLite service,
  authenticated over verified local HTTPS with the project's test CA.
- Existing ActiveCircuit/ngspice power and key nets, including U4. MCU GPIO
  drives the circuit; solved ADC/status/key nodes feed back into the MCU.
  Buttons close modeled switches (GPIO18/17/16/15); they do not inject
  fabricated page events or replace the firmware.
- A fixed 3.4 V cell source, battery impedance and prior load/model envelope.
  The battery-terminal reading is solved; it is not a state-of-charge model.

ACCEPTANCE EVIDENCE
validation.json: 19 passing checks. Session
interactive-20261206142114176-f474e3, page
453a706a-1efc-44f3-91fb-f03cdcffdca2. Full 76,800 message pixels matched the
backend bitmap. Reply views compare 66,880 content pixels, excluding footer.
All four keys, cancel/confirm, battery-only operation, USB attach/remove/
replug, U4 supply collapse/recovery, ADC conversion activity and independently
stored SQLite reply were checked. Stop terminated both owned children and
closed port 18443. The 40 pinned inputs at that run remained unchanged.
The browser was separately inspected: actual LCD, stored Received reply,
rails and USB transition plot were visible. Last frames/readings after Stop
are explicitly labeled retained, not live.

acceptance-source/ preserves the exact console/worker/validator source for
that run. Subsequent changes whitelist the USB request to its attached
boolean and add the existing rasterizer executable to inputs.json. Neither
changes firmware/circuit execution. control-validation.json records a
separate live regression with an attempted action/ID override.

validation-final-state.json holds the final sampled data. Detailed traces,
actual-power.cir, framebuffer, PCAP, serial and cleanup receipts are in:
../actual-board/active-loads/private/<session>/
The separate SQLite database is ../actual-board/active-loads/private/<session>.sqlite.
API request records are ../actual-board/active-loads/runs/<session>/backend.jsonl.
Private credentials and licensed geometry must not enter supplier packages.

Reproduce the full acceptance (stops any active native session):
    .tools/geometry/bin/python -u simulation/coupled-evaluation/interactive/validate.py
Read status only:
    .tools/geometry/bin/python simulation/coupled-evaluation/interactive/validate.py --observe
Stop a session:
    .tools/geometry/bin/python simulation/coupled-evaluation/interactive/validate.py --stop

SCOPE LIMITS — NO MANUFACTURING OR PRINT RELEASE
Power ICs retain the earlier limited models; U3/U8/U10 electrical qualification
remains open. LCD bytes do not traverse an analog, per-bit U8 path. Functional
power/loading feedback is not switching-regulator/EMI/thermal/RF validation.
Physical brownouts, tolerances, battery depletion/16-hour runtime, real Wi-Fi
reliability and five-second physical delivery remain unproven. The earlier
Wokwi/Cloudflare TLS fault is not repaired by this independent console.
Hold Back is available but not covered by this acceptance run. The 25-minute
timeout was not exercised to expiry. A real assembled board is still needed.

ACCESS AND CLEANUP
Both services bind loopback only. Control requests require the exact Host,
Origin and a custom header; no credentials are returned to the browser.
Port 18443 must be free. Every start owns a unique DB, AP/PCAP and output
folder. Start rejects a second session. Stop has a process-group watchdog.
Server restart clears its display state; previous evidence remains on disk.
Existing credentials are reused only locally. No new external service,
account, public route, vendor message, order or payment is created here.
