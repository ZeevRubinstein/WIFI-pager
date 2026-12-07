# Engineering status — 7 December 2026

## Hardware

The two compact PCB layouts are frozen quote baselines. Firmware and PCB bytes were not changed for publication. Technical BOMs retain U4; inventory is not guaranteed by these files. PCBWay has now priced all 49 submitted BOM lines without listed substitutions, including U4, plus PCB fabrication and assembly for five boards. Shipping still requires a saved delivery address. JLCPCB manual parts selection is Processing. Neither supplier yet has a complete five-board delivered quote. Account records and correspondence remain local.

The enclosure is work in progress. Screen/flex clearance, connector mating/cable paths, battery/harness selection and key/spring tolerances remain unresolved. Earlier prints failed. No final STL/3MF is released and this document authorizes no PCB changes.

The battery envelope review found that a nominal BAK pack box clears the current rear-shell guides, but its datasheet-text maximum box intersects them. The larger TinyTronics maximum box also intersects the guides. Six declared envelope cases were checked against the existing CAD and exported meshes; this is a geometric screen, not physical fit or a selected battery. Exact pack drawings, five-pack availability and delivery remain unverified. No PCB or plastic geometry was changed by this review.

## Software and simulation

- New ten-profile native integration: wrong-password rejection and all ten saved-profile selections passed. The actual firmware connected on profile ten, delivered a full SPI LCD bitmap in 3.232 simulated seconds after backend page creation, and stored the key-confirmed reply in SQLite. A separate saved-evidence audit passed 43 checks with all 508 protected inputs unchanged. This does not qualify RF, full AP security, restart recovery, electrical models or battery endurance. Evidence remains local under `active-loads/wifi-profile-review/verification.json`.

- Firmware includes battery/VBUS ADC reads, charging policy, four-key UI, display sleep/wake, persistent configuration and replies.
- The Mac API supports individual inboxes, role-separated credentials, SQLite persistence and idempotent page creation/replies.
- Earlier local native acceptance recorded 19 checks covering actual firmware, virtual Wi-Fi, verified local HTTPS, real API/SQLite replies, SPI-decoded LCD, four keys and USB/battery transitions including U4.
- That run used limited power models. It does not establish complete electrical correctness, real RF, EMI, thermal behavior, battery life or physical five-second delivery. LCD bytes did not traverse an analog per-bit U8 model.
- U3/U8/U10 qualification remains open. The older Wokwi/Cloudflare TLS problem is separate from the native console.

The earlier U3 **unit** sensitivity study completed four runs and aborted one. Reduced-capacitance runs reached approximately 3.681 V after startup at both tested timesteps. That bench included C32/C33 but omitted other native 3.3 V rail capacitors; this is not evidence that the full PCB overshoots to that voltage.

The follow-up now includes all eight direct 3.3 V capacitors. Both native ngspice TABLE cases failed before the required 3 ms duration: typical capacitance at 0.145 ms and the reduced-capacitance sensitivity at 1.003 ms. An exact piecewise-linear translation passed 385 static checks but its two transient cases also failed, at 0.329 ms and 0.185 ms. Thus TABLE rounding alone does not explain the convergence failure. The named failing node belongs inside the U3 model, not the board's U4 comparator. These partial runs neither validate the rail nor establish a physical PCB fault. No model was promoted.

An independent-solver U3 cross-check is prepared alongside the earlier U10 cases. It has not run; LTspice license acceptance is pending. Comparison results must remain local under the included license restrictions. Full firmware/circuit qualification remains incomplete.

## Publication checks

`repository-review.json` records checks performed for initial publication. Host/static checks are separate from hardware qualification. Private simulation traces, licensed models and historical acceptance artifacts were not republished; earlier acceptance is prior local evidence, not a fresh-clone reproducibility claim.
