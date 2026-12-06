#!/usr/bin/env python3
"""Run a check using project-local tools; never depend on a /tmp installation.

Usage: python3 verify/with_tools.py python rev-f/tools/check_power.py ...
       python3 verify/with_tools.py kicad version
       python3 verify/with_tools.py pcb-python rev-f/tools/place_pcb.py ...
"""
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / '.tools'
KICAD = LOCAL / 'eda/KiCad/KiCad.app/Contents'


def environment():
    config = LOCAL / 'kicad-config'
    config.mkdir(parents=True, exist_ok=True)
    fonts = LOCAL / 'fontconfig'
    fonts.mkdir(exist_ok=True)
    (fonts / 'fonts.conf').write_text('<?xml version="1.0"?><!DOCTYPE fontconfig SYSTEM "fonts.dtd"><fontconfig>'
        '<dir>/System/Library/Fonts</dir><dir>/Library/Fonts</dir>'
        f'<cachedir>{fonts}/cache</cachedir></fontconfig>\n')
    return dict(os.environ, KICAD_CONFIG_HOME=str(config), FONTCONFIG_FILE=str(fonts/'fonts.conf'),
        KICAD9_FOOTPRINT_DIR=str(KICAD/'SharedSupport/footprints'),
        DYLD_FRAMEWORK_PATH=str(KICAD/'Frameworks'),
        DYLD_LIBRARY_PATH=str(KICAD/'Frameworks')+':'+str(KICAD/'Frameworks/Python.framework/Versions/3.9/lib'),
        PLATFORMIO_CORE_DIR=str(LOCAL/'pio-core'), PLATFORMIO_SETTING_ENABLE_TELEMETRY='No')


def main():
    programs = {'python': Path(sys.executable), 'kicad': KICAD/'MacOS/kicad-cli',
        'pcb-python': KICAD/'Frameworks/Python.framework/Versions/3.9/bin/python3.9',
        'pio': LOCAL/'pio/bin/pio'}
    if len(sys.argv) < 2 or sys.argv[1] not in programs:
        raise SystemExit(__doc__)
    executable = programs[sys.argv[1]]
    if not executable.is_file():
        raise SystemExit(f'Required tool missing: {executable}. Restore it under .tools; retained reports do not install tools.')
    return subprocess.call([str(executable), *sys.argv[2:]], env=environment(), cwd=ROOT)


if __name__ == '__main__':
    raise SystemExit(main())
