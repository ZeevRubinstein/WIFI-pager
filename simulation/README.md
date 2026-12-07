# Native firmware and circuit research

The current local console is `coupled-evaluation/interactive/server.mjs`, on loopback port 18793. It executes an ESP32-S3 image through a patched esp32sim bridge, exchanges GPIO/ADC values with ngspice, and connects to the real Mac API over verified local HTTPS. Its LCD is decoded from firmware SPI output.

This snapshot contains authored bridges, circuit builders, UI and review scripts. It excludes runtime installations and some inputs. Starting the server alone will not produce a working simulation in a fresh clone.

## Dependencies to restore

1. Install firmware/backend prerequisites from [`docs/DEVELOPMENT.md`](../docs/DEVELOPMENT.md). Build real firmware and renderer. `actual-board/reproduce.sh` records flash assembly using the original local tool paths.
2. Obtain esp32sim at the revision in [`dependencies/esp32sim.json`](dependencies/esp32sim.json). For the interactive bridge, clone it into `coupled-evaluation/actual-board/active-loads/spi-fifo-review/engine`, check out the pinned revision and apply `dependencies/esp32sim-spi-fifo.patch`. Preserve the MIT notice. Older bridges expect a checkout at `coupled-evaluation/esp32sim`.
3. Restore the required Rust/LLVM and ngspice environment. Original scripts use `coupled-evaluation/toolchain`; installations are excluded.
4. Obtain exact manufacturer models under their applicable terms. U4 is required; missing models cannot be omitted. TI models and derived ports, ROM binaries and downloaded CAD are not redistributed.
5. Generate isolated test credentials, CA and NVS using the preparation scripts. Keep them private; never use production credentials for test fixtures.
6. Rebuild and review dependencies before updating `interactive/inputs.json`. It pins original acceptance inputs, including excluded binaries/models. Do not disable the guard to make a new setup appear validated.

The original installation has not been recreated from this public snapshot. Some scripts depend on earlier local reports/artifacts. An independent bootstrap remains unfinished.

## Ten saved Wi-Fi profiles

`coupled-evaluation/actual-board/active-loads/wifi-profile-review/` contains the authored observer and two executed scenarios. The observer reads the firmware's network state/profile symbols and the virtual AP handshake state. It adds no firmware function replacements. The existing peripheral adapter and circuit models are unchanged.

- `wrong-psk`: supply a deliberately incorrect password for the available AP, followed by nine unavailable networks. Observe handshake rejection, no device API requests and advancement to the second profile after the firmware timeout.
- `slot-ten`: supply nine unavailable networks, then the available AP with its correct password. Observe all ten profiles in order, time synchronization, verified HTTPS, the actual SPI LCD output and a key-confirmed reply in the real backend database.

These scripts require the restored dependencies above, the original private test configuration, the pinned flash/ELF and an unused loopback port 18443. NVS generation also needs Python's `cryptography` dependency. Build the new observer from its `bridge/Cargo.toml` before running the two scenarios, then run `verify_profiles.py` to audit their saved evidence. The drivers create dedicated output/private directories and refuse to overwrite an earlier run. Preserve each completed or failed run together with its private fixtures and source revision before another attempt.

The local execution passed 43 independent saved-evidence checks. It retained all 77 modeled native power/key passives and both U4 supply connections. Only test configuration NVS differed from the actual firmware flash. The virtual AP models MAC crypto offload; this is not an over-air CCMP or complete AP-security test. The timing result is simulated time, and the test does not establish restart recovery, full electrical correctness or battery endurance. Private configuration, packet captures, databases and traces are excluded from this repository.

## Scope

`actual-board/models/functional.lib` is an authored approximation with omissions stated in its header. Switching-power, thermal, RF, battery runtime and analog per-bit display-buffer behavior remain unqualified.

The original console's [`README.txt`](coupled-evaluation/interactive/README.txt) records local acceptance and timeout settings. Those are historical observations, not a new run during publication. See [`docs/STATUS.md`](../docs/STATUS.md) for open issues.
