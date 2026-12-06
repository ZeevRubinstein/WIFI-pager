# Engineering status — 6 December 2026

## Hardware

The two compact PCB layouts are frozen quote baselines. Firmware and PCB bytes were not changed for publication. Technical BOMs retain U4; inventory is not guaranteed by these files. Neither supplier has supplied a complete five-board delivered quote covering all parts, assembly and shipping. Account records and correspondence remain local.

The enclosure is work in progress. Screen/flex clearance, connector mating/cable paths, battery/harness selection and key/spring tolerances remain unresolved. Earlier prints failed. No final STL/3MF is released and this document authorizes no PCB changes.

## Software and simulation

- Firmware includes battery/VBUS ADC reads, charging policy, four-key UI, display sleep/wake, persistent configuration and replies.
- The Mac API supports individual inboxes, role-separated credentials, SQLite persistence and idempotent page creation/replies.
- Earlier local native acceptance recorded 19 checks covering actual firmware, virtual Wi-Fi, verified local HTTPS, real API/SQLite replies, SPI-decoded LCD, four keys and USB/battery transitions including U4.
- That run used limited power models. It does not establish complete electrical correctness, real RF, EMI, thermal behavior, battery life or physical five-second delivery. LCD bytes did not traverse an analog per-bit U8 model.
- U3/U8/U10 qualification remains open. The older Wokwi/Cloudflare TLS problem is separate from the native console.

The latest U3 **unit** sensitivity study completed four runs and aborted one. Reduced-capacitance runs reached approximately 3.681 V after startup at both tested timesteps. That bench included C32/C33 but omitted other native 3.3 V rail capacitors; this is not evidence that the full PCB overshoots to that voltage. The full rail-capacitor follow-up is prepared but unexecuted. No model was promoted.

## Publication checks

`repository-review.json` records checks performed for initial publication. Host/static checks are separate from hardware qualification. Private simulation traces, licensed models and historical acceptance artifacts were not republished; earlier acceptance is prior local evidence, not a fresh-clone reproducibility claim.
