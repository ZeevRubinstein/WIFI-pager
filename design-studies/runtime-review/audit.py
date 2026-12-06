"""Read-only current-build evidence and battery-sizing constraints, not runtime proof."""
from pathlib import Path
import hashlib
import json
import re
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SDK = ROOT / '.tools/pio-core/packages/framework-arduinoespressif32'
BUILD = ROOT / 'simulation/coupled-evaluation/actual-board/build'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    sources = json.loads((BUILD / 'source-manifest.json').read_text())
    for path, expected in sources.items():
        assert sha(ROOT / path) == expected, ('production source changed', path)
    flash = (BUILD / 'pager.bin').read_bytes()
    app = (BUILD / 'firmware.bin').read_bytes()
    assert sha(BUILD / 'pager.bin') == '47c721179b33b5540a41ad4c4214244bb42ae47c067acd286d8f3595b6a9802b'
    assert flash[0x10000:0x10000+len(app)] == app

    objdump = ROOT / '.tools/pio-core/packages/toolchain-xtensa-esp32s3/bin/xtensa-esp32s3-elf-objdump'
    disassembly = subprocess.check_output([str(objdump), '-d', '--disassemble=initArduino', str(BUILD / 'firmware.elf')], text=True)
    assert re.search(r'movi\s+a10, 240\n[^\n]*call8[^\n]*<setCpuFrequencyMhz>', disassembly)
    (HERE / 'initArduino-disassembly.txt').write_text(disassembly)

    config = SDK / 'tools/sdk/esp32s3/sdkconfig'
    config_h = SDK / 'tools/sdk/esp32s3/dio_qspi/include/sdkconfig.h'
    assert '# CONFIG_PM_ENABLE is not set' in config.read_text()
    assert not re.search(r'^#define CONFIG_PM_ENABLE\b', config_h.read_text(), re.M)
    assert not re.search(r'^#define CONFIG_FREERTOS_USE_TICKLESS_IDLE\b', config_h.read_text(), re.M)
    generic = SDK / 'libraries/WiFi/src/WiFiGeneric.cpp'
    tls = SDK / 'libraries/WiFiClientSecure/src/WiFiClientSecure.cpp'
    assert 'return setSleep(enabled?WIFI_PS_MIN_MODEM:WIFI_PS_NONE);' in generic.read_text()
    assert re.search(r'WiFiClientSecure::~WiFiClientSecure\(\)\s*\{\s*stop\(\);', tls.read_text())
    main = (ROOT / 'firmware/src/main.cpp').read_text()
    transport = (ROOT / 'firmware/src/transport.cpp').read_text()
    assert 'WiFi.setSleep(true);' in transport
    assert 'WiFiClientSecure tls;' in transport and 'HTTPClient http;' in transport
    assert 'millis()-issueAt<2500' in main and 'issueAt=millis();' in main
    assert 'now-lastTouch>30000' in main

    capacities = []
    # These are constraints for selection and measurement, not estimates of the device.
    for capacity in [1200, 1350, 1500, 2000]:
        nominal_voltage, usable_fraction, efficiency, hours = 3.7, .8, .9, 16
        available_wh = capacity / 1000 * nominal_voltage * usable_fraction
        battery_budget_ma = capacity * usable_fraction / hours
        regulated_budget_ma = available_wh * efficiency / hours / 3.3 * 1000
        assert abs(battery_budget_ma * nominal_voltage / 1000 - available_wh/hours) < 1e-12
        capacities.append(dict(capacity_mah=capacity, usable_energy_wh_assumed=available_wh,
                               max_average_battery_current_ma_assumed=battery_budget_ma,
                               max_equivalent_total_3v3_load_ma_assumed=regulated_budget_ma))
    inputs = [config, config_h, generic, tls, BUILD/'firmware.elf', BUILD/'firmware.bin', BUILD/'pager.bin',
              ROOT/'.tools/pio-core/platforms/espressif32/boards/esp32-s3-devkitc-1.json',
              HERE/'sources/ESP32-S3-WROOM-1-v1.8.pdf']
    report = {
        'status': 'CURRENT_BUILD_AUDITED_RUNTIME_NOT_PROVEN',
        'production_changed': False, 'application_matches_merged_flash': True,
        'facts': {'compiled_startup_cpu_mhz': 240, 'automatic_power_management_compiled': False,
                  'automatic_tickless_light_sleep_compiled': False, 'requested_wifi_sleep': 'WIFI_PS_MIN_MODEM',
                  'idle_display_timeout_ms': 30000, 'network_job_interval_after_completion_ms': 2500,
                  'transport_objects': 'New TLS and HTTP client per job; TLS destructor calls stop()',
                  'note': 'Modem sleep is not automatic CPU light sleep. HTTP timeouts can exceed the 5 s delivery target.'},
        'datasheet_reference': {'url': 'https://documentation.espressif.com/esp32-s3-wroom-1_wroom-1u_datasheet_en.pdf',
                               'version': '1.8', 'table': '6-6, page 29',
                               '240mhz_waiti_typ_ma_peripheral_clocks_disabled_enabled': [32.9,47.6],
                               'scope': 'Typ values for stated chip conditions, not board current, guaranteed range or actual duty cycle.'},
        'power_management_reference': 'https://docs.espressif.com/projects/esp-idf/en/v4.4.7/esp32s3/api-reference/system/power_management.html',
        'sizing_assumptions': {'runtime_hours':16, 'nominal_battery_v':3.7, 'usable_capacity_fraction':.8,
                               'equivalent_3v3_conversion_efficiency':.9,
                               'limits':'All fractions/efficiency are planning assumptions. Real usable energy, losses, temperature, ageing and current must be measured. Equivalent load budget must include every load/loss; direct battery loads reduce it.'},
        'capacity_constraints': capacities,
        'production_source_sha256': sources,
        'input_sha256': {str(p.relative_to(ROOT)): sha(p) for p in inputs},
    }
    (HERE/'audit.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:report[k] for k in ['status','application_matches_merged_flash','facts','capacity_constraints']},indent=2))


if __name__ == '__main__':
    main()
