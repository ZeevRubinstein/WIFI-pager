#!/usr/bin/env python3
"""Run the production off/wake controller with recorded target power primitives."""
import argparse,hashlib,json,subprocess,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
ARDUINO=r'''#pragma once
#include <cstdint>
#include <cassert>
#define RTC_DATA_ATTR
#define LOW 0
#define HIGH 1
extern int back,restarts,delays;
inline int digitalRead(int pin){assert(pin==15);return back;}
inline void delay(unsigned ms){assert(ms==5);++delays;}
struct FakeESP {void restart(){++restarts;}};
extern FakeESP ESP;
'''
SLEEP=r'''#pragma once
#include "Arduino.h"
#define ESP_OK 0
#define ESP_SLEEP_WAKEUP_EXT1 3
#define ESP_EXT1_WAKEUP_ANY_LOW 0
extern int cause,wakeError,sleeps;
extern uint64_t wakeStatus,wakePins;
inline int esp_sleep_get_wakeup_cause(){return cause;}
inline uint64_t esp_sleep_get_ext1_wakeup_status(){return wakeStatus;}
inline int esp_sleep_enable_ext1_wakeup(uint64_t pins,int mode){assert(mode==ESP_EXT1_WAKEUP_ANY_LOW);wakePins=pins;return wakeError;}
inline void esp_deep_sleep_start(){++sleeps;}
'''
HARNESS=r'''#include "off_control.cpp"
#include <iostream>
int back=HIGH,restarts=0,delays=0,cause=0,wakeError=0,sleeps=0;
uint64_t wakeStatus=0,wakePins=0;
bool vbus=false;
FakeESP ESP;
bool usbPowerPresent(){return vbus;}
int main(){
 assert(!resumeOffMode());assert(!handleOffMode()); // Cold boot starts paging.
 startOffMode();vbus=true;
 for(int i=0;i<5;++i)assert(handleOffMode());
 assert(sleeps==0 && restarts==0 && retainedOff); // USB stack/power task stays alive.
 vbus=false;assert(handleOffMode());assert(sleeps==1);
 assert(wakePins==((1ULL<<15)|(1ULL<<8)));
 // A USB insertion wakes a sleeping pager but must not start Wi-Fi/display.
 offMode=false;cause=ESP_SLEEP_WAKEUP_EXT1;wakeStatus=1ULL<<8;vbus=true;
 assert(resumeOffMode());assert(handleOffMode());assert(sleeps==1 && restarts==0);
 back=LOW;assert(handleOffMode());assert(restarts==1 && !retainedOff);
 // A reset requested by Back returns to normal startup.
 back=HIGH;offMode=false;cause=0;assert(!resumeOffMode());assert(!handleOffMode());
 // Battery-only Back wake and simultaneous Back/USB wake both start paging.
 for(uint64_t mask:{1ULL<<15,(1ULL<<15)|(1ULL<<8)}) {
  startOffMode();cause=ESP_SLEEP_WAKEUP_EXT1;wakeStatus=mask;
  assert(!resumeOffMode());assert(!handleOffMode());
 }
 // Removal before the wake handler runs returns to deep sleep.
 startOffMode();wakeStatus=1ULL<<8;vbus=false;assert(resumeOffMode());
 assert(handleOffMode());assert(sleeps==2);
 // Failed wake configuration cannot strand the device in unwakeable sleep.
 wakeError=-1;assert(handleOffMode());assert(restarts==2 && sleeps==2 && !retainedOff);
 // A cold reset discards an old retained off flag.
 startOffMode();cause=0;assert(!resumeOffMode());assert(!handleOffMode());
 std::cout<<"PASS off while plugged in, USB removal, USB wake, Back wake, simultaneous wake, detach race, wake configuration failure and cold reset\n";
}
'''

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',required=True,type=Path);a=p.parse_args()
 with tempfile.TemporaryDirectory(prefix='pager-off-power-') as tmp:
  d=Path(tmp)
  for name,value in {'Arduino.h':ARDUINO,'esp_sleep.h':SLEEP,'USBCDC.h':'#pragma once\nstruct USBCDC {};\n','harness.cpp':HARNESS}.items():(d/name).write_text(value)
  cmd=['c++','-std=c++11','-I',str(d),'-I',str(ROOT/'firmware/src'),str(d/'harness.cpp'),'-o',str(d/'test')]
  r=subprocess.run(cmd,capture_output=True,text=True,timeout=30);assert r.returncode==0,r.stderr
  run=subprocess.run([str(d/'test')],capture_output=True,text=True,timeout=10);assert run.returncode==0,run.stderr
  # Regression: remove USB from wake sources; the wake-mask assertion must fail.
  source=(ROOT/'firmware/src/off_control.cpp').read_text();old='(1ULL<<Board::Back)|(1ULL<<Board::PowerGood)'
  assert old in source;(d/'off_control.cpp').write_text(source.replace(old,'(1ULL<<Board::Back)'))
  r=subprocess.run(cmd,capture_output=True,text=True,timeout=30);assert r.returncode==0,r.stderr
  mutant=subprocess.run([str(d/'test')],capture_output=True,text=True,timeout=10);assert mutant.returncode!=0
 # Verify that actual application startup and loop reach these tested hooks.
 main_source=(ROOT/'firmware/src/main.cpp').read_text()
 setup=main_source.split('void setup() {',1)[1].split('void loop() {',1)[0]
 assert setup.index('startPowerControl();')<setup.index('if (resumeOffMode()) return;')<setup.index('lcd.init(')<setup.index('startNetwork(')
 assert 'if (handleOffMode()) return;' in main_source.split('void loop() {',1)[1].split('if (restarting)',1)[0]
 assert 'if(readKeys()==-1 && networkStopped())sleepNow();' in main_source
 assert 'rtc_gpio_deinit((gpio_num_t)Board::PowerGood);' in setup
 files=[Path(__file__),*[(ROOT/'firmware/src'/name) for name in ['main.cpp','board.h','off_control.cpp','off_control.h']]]
 report={'status':'pass','scope':'Actual off controller with simulated ESP/RTC primitives and application hook checks; target execution remains required',
  'positive_run':run.stdout.strip(),'missing_USB_wake_mutation_detected':True,'release_ready':False,
  'source_hashes':{str(f.relative_to(ROOT)):hashlib.sha256(f.read_bytes()).hexdigest() for f in files}}
 a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
if __name__=='__main__':main()
