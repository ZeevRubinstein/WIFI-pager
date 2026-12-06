#!/usr/bin/env python3
"""Exercise the real LCD driver and application sleep/wake hooks with timed IO.

The actual ST77xx/ST7789 implementation is linked. Arduino IO and frame drawing
are recorded host primitives; this is not hardware, radio or rendering testing.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tarfile
import tempfile

from display_clock import FILES, ARDUINO, TRANSPORT

ROOT = Path(__file__).resolve().parents[1]
IO = r'''
#include <vector>
#include <cassert>
struct IoEvent {char kind; uint32_t at; int value;};
extern uint32_t now;
extern int backlight,motor;
extern std::vector<IoEvent> events;
inline uint32_t millis(){return now;}
inline void delay(unsigned long ms){events.push_back({'D',now,int(ms)});now+=ms;}
inline void digitalWrite(int pin,int value){
 if(pin==5)backlight=value;
 else {assert(pin==6);motor=value;}
 events.push_back({pin==5?'L':'M',now,value});
}
'''
HARNESS = r'''
#include "display.h"
#include <iostream>
#include <limits>
uint32_t now=0,lastTouch=0;
int backlight=LOW,motor=LOW,framesDrawn=0;
bool dark=false,dirty=true,suppressGesture=false,off=false;
std::vector<IoEvent> events;
SPIClass spi;
PagerDisplay lcd(&spi,Board::ChipSelect,Board::DataCommand,Board::Reset);
void drawContent(){
 assert(!dark);
 lcd.setAddrWindow(0,0,320,240);
 lcd.writeCommand(ST77XX_RAMWR);
 ++framesDrawn;events.push_back({'F',now,framesDrawn});
}
void startOffMode(){off=true;events.push_back({'O',now,0});}
// PRODUCTION_HOOKS
std::vector<IoEvent> commands(){
 std::vector<IoEvent> out;for(auto e:events)if(e.kind=='C')out.push_back(e);return out;
}
void checkBusTiming(){
 bool haveSleepCommand=false,haveWake=false;
 uint32_t lastSleepCommand=0,lastWake=0;
 for(auto e:events){
  if(e.kind!='C')continue;
  if(haveSleepCommand)assert(uint32_t(e.at-lastSleepCommand)>=5);
  if(e.value==ST77XX_SLPIN && haveWake)assert(uint32_t(e.at-lastWake)>=120);
  haveSleepCommand=e.value==ST77XX_SLPIN || e.value==ST77XX_SLPOUT;
  if(haveSleepCommand)lastSleepCommand=e.at;
  if(e.value==ST77XX_SLPOUT){lastWake=e.at;haveWake=true;}
 }
 for(auto x:lcd.transfers)assert(x.frequency && 1e9/x.frequency>=66.0);
}
void expectSleep(){
 auto cmd=commands();assert(cmd.size()==2);
 assert(cmd[0].value==ST77XX_DISPOFF && cmd[1].value==ST77XX_SLPIN);
 assert(events.front().kind=='L' && events.front().value==LOW);
 assert(backlight==LOW && dark);
}
void expectWake(){
 auto cmd=commands();assert(cmd.size()==2);
 assert(cmd[0].value==ST77XX_SLPOUT && cmd[1].value==ST77XX_DISPON);
 assert(uint32_t(cmd[1].at-cmd[0].at)>=120);
 assert(backlight==LOW && !dark && dirty && lastTouch==now);
}
int main(){
 lcd.init(240,320,SPI_MODE0);lcd.setRotation(1);
 assert(lcd.width()==320 && lcd.height()==240);
 checkBusTiming();events.clear();
 wakeScreen();assert(backlight==LOW && dirty && !dark);
 draw();assert(backlight==HIGH && !dirty && framesDrawn==1);
 assert(events[events.size()-2].kind=='F' && events.back().kind=='L');

 // Timeout boundary and a held key: sleep only after release.
 events.clear();now=lastTouch+30000;idleScreen(now,true);assert(!dark && events.empty());
 ++now;idleScreen(now,false);assert(!dark && events.empty());
 idleScreen(now,true);expectSleep();
 size_t slept=events.size();idleScreen(now+30001,true);assert(events.size()==slept);
 dirty=true;draw();assert(framesDrawn==1 && backlight==LOW && dirty);
 lcd.finishFrame();assert(backlight==LOW && events.size()==slept);

 // A tap/hold wakes only; repeated gestures from that press are consumed.
 events.clear();assert(consumeWakeGesture());expectWake();assert(suppressGesture);
 size_t woke=events.size();assert(consumeWakeGesture());assert(events.size()==woke);
 draw();assert(backlight==HIGH && framesDrawn==2 && !dirty);
 assert(events[events.size()-2].kind=='F' && events.back().kind=='L');
 checkBusTiming();
 suppressGesture=false;assert(!consumeWakeGesture());

 // The incoming-message hook wakes without a key and does not light stale RAM.
 now=lastTouch+30001;idleScreen(now,true);events.clear();wakeScreen();expectWake();
 draw();assert(backlight==HIGH && framesDrawn==3);checkBusTiming();
 events.clear();wakeScreen();assert(commands().empty() && dirty && backlight==HIGH);

 // Immediate wake then off must still satisfy SLPOUT -> SLPIN >=120 ms.
 now=lastTouch+30001;idleScreen(now,true);events.clear();wakeScreen();
 motor=HIGH;sleepNow();assert(off && motor==LOW && backlight==LOW);checkBusTiming();
 auto cmd=commands();assert(cmd.size()==4 && cmd.back().value==ST77XX_SLPIN);
 assert(events.back().kind=='O');
 events.clear();sleepNow();assert(commands().empty());

 // millis rollover cannot prevent the 30-second timeout.
 wakeScreen();draw();lastTouch=std::numeric_limits<uint32_t>::max()-10000;
 now=lastTouch+30000;events.clear();idleScreen(now,true);assert(!dark);
 ++now;idleScreen(now,true);expectSleep();
 events.clear();wakeScreen();expectWake();draw();checkBusTiming();
 std::cout<<"PASS idle timeout/release, repeated sleep/wake, dark redraw suppression, wake gesture consumption, message wake, frame-before-backlight, immediate off, millis rollover and real-driver timing\n";
}
'''


def function(source, signature):
    """Compile the exact small production hook; do not reimplement its policy."""
    start = source.index(signature)
    pos = source.index('{', start)
    depth = 1
    while depth:
        pos += 1
        depth += (source[pos] == '{') - (source[pos] == '}')
    return source[start:pos+1]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--core-directory', required=True, type=Path)
    p.add_argument('--output', required=True, type=Path)
    args = p.parse_args()
    source, archive = {}, None
    for candidate in (args.core_directory/'.cache/downloads').iterdir():
        if not candidate.is_file() or candidate.stat().st_size > 2000000:
            continue
        try:
            t = tarfile.open(candidate)
        except tarfile.TarError:
            continue
        with t:
            members = {m.name: m for m in t if m.name in FILES}
            if FILES <= members.keys():
                source = {n: t.extractfile(members[n]).read() for n in FILES}
                archive = candidate
                break
    assert source and b'version=1.10.4' in source['library.properties']
    app = (ROOT/'firmware/src/main.cpp').read_text()
    signatures = ['void wakeScreen()', 'bool consumeWakeGesture()',
                  'void idleScreen(', 'void draw()', 'void sleepNow()']
    hooks = '\n'.join(function(app, s) for s in signatures)
    # Check reachability separately; the tests below execute these exact hooks.
    assert 'if (consumeWakeGesture()) return;' in function(app, 'void onKey(')
    assert 'idleScreen(millis(),raw==-1);' in function(app, 'void loop()')
    assert 'wakeScreen();digitalWrite(Board::Motor,HIGH)' in function(app, 'void serviceResult(')
    arduino = ARDUINO.replace('inline void delay(unsigned long){}', '').replace('inline void digitalWrite(int,int){}', '') + IO
    transport = TRANSPORT.replace('transfers.push_back({command,_freq});',
                                  'transfers.push_back({command,_freq});events.push_back({\'C\',now,command});')
    harness = HARNESS.replace('// PRODUCTION_HOOKS', hooks)
    display = (ROOT/'firmware/src/display.h').read_text()
    mutations = {
        'sleep commands missing': display.replace('sendCommand(ST77XX_SLPIN);', ''),
        'sleep out missing': display.replace('sendCommand(ST77XX_SLPOUT);', ''),
        'wake settling delay missing': display.replace('sendCommand(ST77XX_SLPOUT);\n    delay(150);', 'sendCommand(ST77XX_SLPOUT);'),
        'backlight on before redraw': display.replace('sendCommand(ST77XX_DISPON);', 'sendCommand(ST77XX_DISPON);digitalWrite(Board::Backlight,HIGH);'),
    }
    detected = []
    with tempfile.TemporaryDirectory(prefix='pager-lcd-sleep-') as tmp:
        d = Path(tmp)
        for n, data in source.items():
            (d/n).write_bytes(data)
        for n in ['Print.h', 'Adafruit_GFX.h', 'Adafruit_SPITFT_Macros.h', 'pins_arduino.h', 'wiring_private.h', 'SPI.h']:
            (d/n).write_text('#pragma once\n#include "Arduino.h"\n')
        (d/'Arduino.h').write_text(arduino)
        (d/'Adafruit_SPITFT.h').write_text(transport)
        (d/'harness.cpp').write_text(harness)
        command = ['c++', '-std=c++11', '-I', str(d), '-I', str(ROOT/'firmware/src'),
                   str(d/'harness.cpp'), str(d/'Adafruit_ST77xx.cpp'), str(d/'Adafruit_ST7789.cpp'), '-o', str(d/'test')]
        def run():
            built = subprocess.run(command, capture_output=True, text=True, timeout=45)
            assert built.returncode == 0, built.stderr
            return subprocess.run([str(d/'test')], capture_output=True, text=True, timeout=10)
        positive = run()
        assert positive.returncode == 0, positive.stdout+positive.stderr
        for label, modified in mutations.items():
            assert modified != display, label
            (d/'display.h').write_text(modified)
            broken = run()
            assert broken.returncode != 0, 'Undetected regression: '+label
            detected.append(label)
    paths = [Path(__file__), ROOT/'verify/display_clock.py',
             ROOT/'firmware/src/display.h', ROOT/'firmware/src/main.cpp',
             ROOT/'firmware/src/board.h', ROOT/'references/shortlist/ST7789V.pdf']
    report = {'status': 'pass', 'release_ready': False,
              'scope': 'Real display driver and application sleep/wake hooks with recorded Arduino IO and a stub frame renderer; no physical LCD/ESP32 execution or measured battery life/latency.',
              'positive_run': positive.stdout.strip(), 'fault_injections_detected': detected,
              'datasheet': {'url': 'https://newhavendisplay.com/content/datasheets/ST7789V.pdf',
                            'revision': 'Sitronix ST7789V v1.3, March 2014', 'pages': [182, 184]},
              'library_archive_sha256': hashlib.sha256(archive.read_bytes()).hexdigest(),
              'library_source_sha256': {n: hashlib.sha256(v).hexdigest() for n, v in source.items()},
              'source_hashes': {str(f.relative_to(ROOT)): hashlib.sha256(f.read_bytes()).hexdigest() for f in paths}}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps({k: report[k] for k in ['status', 'positive_run', 'fault_injections_detected']}, indent=2))


if __name__ == '__main__':
    main()
