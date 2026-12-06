#!/usr/bin/env python3
"""Execute the production USB/power adapter with simulated GPIO, USB and RTOS IO.

This checks state integration, descriptor ordering and register writes, not
physical current, scheduler deadlines, USB certification or target execution.
"""
import argparse, hashlib, json, subprocess, tempfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
ARDUINO=r'''#pragma once
#include <cstdint>
#include <cstdlib>
#include <cassert>
#include <functional>
#include <vector>
#include <stdexcept>
#define HIGH 1
#define LOW 0
#define INPUT_PULLUP 2
#define OUTPUT 3
#define pdPASS 1
#define pdMS_TO_TICKS(ms) (ms)
using TickType_t=uint32_t;
using portMUX_TYPE=int;
#define portMUX_INITIALIZER_UNLOCKED 0
#define portENTER_CRITICAL(p) (++lockDepth)
#define portEXIT_CRITICAL(p) (--lockDepth)
extern int lockDepth,pins[64],modes[64];
extern uint32_t now,pinRegister;
extern std::vector<uint32_t> registerWrites;
extern void (*taskEntry)(void*);
extern std::function<void()> onDelay;
inline uint32_t millis(){return now;}
inline int digitalRead(int p){return pins[p];}
inline void digitalWrite(int p,int v){pins[p]=v;if(v)pinRegister|=1UL<<p;else pinRegister&=~(1UL<<p);}
inline void pinMode(int p,int m){modes[p]=m;}
inline TickType_t xTaskGetTickCount(){return now;}
inline void vTaskDelayUntil(TickType_t*,TickType_t t){assert(t==5);now+=t;onDelay();}
inline int xTaskCreatePinnedToCore(void(*fn)(void*),const char*,unsigned stack,void*,unsigned priority,void*,int core){
 assert(stack>=3072 && priority==4 && core==1);taskEntry=fn;return pdPASS;
}
'''
USB=r'''#pragma once
#include "Arduino.h"
using esp_event_base_t=const char*;
using Callback=void(*)(void*,esp_event_base_t,int32_t,void*);
extern Callback callback;
extern bool usbStarted,mounted,suspended,serialStarted;
extern int begins,connects,disconnects,powerDescriptor,attributes;
struct FakeUSB {
 bool usbPower(uint16_t mA){assert(!usbStarted);powerDescriptor=mA;return true;}
 bool usbAttributes(uint8_t attr){assert(!usbStarted);attributes=attr;return true;}
 bool productName(const char*){assert(!usbStarted);return true;}
 void onEvent(Callback cb){assert(!usbStarted);callback=cb;}
 bool begin(){assert(callback && serialStarted && powerDescriptor==500 && attributes==0);++begins;usbStarted=true;return true;}
};
extern FakeUSB USB;
'''
CDC=r'''#pragma once
#include "USB.h"
struct USBCDC {void begin(unsigned baud){assert(!usbStarted && baud==115200);serialStarted=true;}};
'''
TUSB=r'''#pragma once
#include "USB.h"
inline bool tud_mounted(){return mounted;}
inline bool tud_suspended(){return suspended;}
inline void tud_connect(){++connects;}
// Deliberately retain the configuration: the real disconnect API is not
// evidence that a fresh host has granted the previous configuration's power.
inline void tud_disconnect(){++disconnects;}
'''
REG=r'''#pragma once
#include "Arduino.h"
#define GPIO_OUT_W1TC_REG 1
#define GPIO_OUT_W1TS_REG 2
inline void REG_WRITE(int reg,uint32_t mask){
 assert(lockDepth==1);
 if(reg==GPIO_OUT_W1TC_REG)pinRegister&=~mask;
 else {assert(reg==GPIO_OUT_W1TS_REG);pinRegister|=mask;}
 assert((pinRegister&0x3000)!=0x1000); // Forbidden transient USB500.
 registerWrites.push_back(pinRegister);
}
'''
HARNESS=r'''#include "power_control.cpp"
#include <iostream>
int lockDepth=0,pins[64],modes[64];
uint32_t now=0,pinRegister=0;
std::vector<uint32_t> registerWrites;
void (*taskEntry)(void*)=nullptr;
std::function<void()> onDelay;
Callback callback=nullptr;
bool usbStarted=false,mounted=false,suspended=false,serialStarted=false;
int begins=0,connects=0,disconnects=0,powerDescriptor=0,attributes=-1;
FakeUSB USB;
unsigned checks=0;
void expect(ChargeMode mode){
 assert(lockDepth==0 && currentChargeMode()==mode);
 assert((pinRegister&0x3000)==chargePinMask(mode,12,13));++checks;
}
void event(){callback(nullptr,"usb",0,nullptr);}
struct Done {};
int main(){
 using M=ChargeMode;
 for(auto& p:pins)p=HIGH;
 startPowerControl();
 assert(!usbStarted && taskEntry && powerDescriptor==500 && attributes==0);
 assert(modes[12]==OUTPUT && modes[13]==OUTPUT && modes[8]==INPUT_PULLUP);
 unsigned step=0;
 onDelay=[&](){
  switch(step++) {
   case 0: // Battery-only boot must not drive the USB bus.
    assert(begins==0);expect(M::Usb100);pins[8]=LOW;break;
   case 1: // Attach with a default-current host, before enumeration.
    assert(begins==1);expect(M::Usb100);mounted=true;event();expect(M::ResistorLimit);break;
   case 2:
    suspended=true;event();expect(M::Suspend); // Event path, no task-loop delay.
    pins[37]=LOW;pins[38]=HIGH;event();expect(M::Suspend);break;
   case 3:
    now+=100;event();expect(M::ResistorLimit); // 1.5A advertisement allows suspend charging.
    pins[37]=HIGH;pins[38]=LOW;event();expect(M::Suspend); // Immediate downgrade.
    suspended=false;event();expect(M::ResistorLimit);break;
   case 4:
    pins[8]=HIGH;break;
   case 5:
    assert(disconnects==1 && mounted);expect(M::Usb100);
    pins[8]=LOW;break;
   case 6: // A new host must not inherit the previous host's configuration.
    assert(connects==1 && mounted);expect(M::Usb100);event();expect(M::Usb100);
    mounted=false;event();expect(M::Usb100);mounted=true;event();expect(M::ResistorLimit);break;
   case 7:
    mounted=false;event();expect(M::Usb100); // Deconfiguration/bus reset.
    pins[37]=LOW;pins[38]=LOW;event();expect(M::Usb100);break;
   case 8:
    now+=100;event();expect(M::ResistorLimit); // Dedicated 3A source, no mounted host.
    pins[8]=HIGH;event();expect(M::Usb100);break;
   default: throw Done{};
  }
 };
 try{taskEntry(nullptr);}catch(Done&){}
 assert(begins==1 && disconnects==2 && connects==1);
 std::cout<<"PASS "<<checks<<" adapter observations; descriptor order, attach/reset, suspend/resume, CC downgrade, stale reattach, atomic GPIO writes\n";
}
'''

def run(command, timeout=30):
    result=subprocess.run(command,capture_output=True,text=True,timeout=timeout)
    if result.returncode:
        raise RuntimeError(result.stdout+result.stderr)
    return result.stdout.strip()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',required=True,type=Path);a=p.parse_args()
    with tempfile.TemporaryDirectory(prefix='pager-usb-power-') as tmp:
        d=Path(tmp);(d/'soc').mkdir()
        for name,value in {'Arduino.h':ARDUINO,'USB.h':USB,'USBCDC.h':CDC,'tusb.h':TUSB,'soc/gpio_reg.h':REG,'harness.cpp':HARNESS}.items():
            (d/name).write_text(value)
        command=['c++','-std=c++11','-DARDUINO_USB_MODE=0','-DARDUINO_USB_CDC_ON_BOOT=0','-I',str(d),'-I',str(ROOT/'firmware/src'),str(d/'harness.cpp'),'-o',str(d/'test')]
        run(command);adapter=run([str(d/'test')])
        run(['c++','-std=c++11',str(ROOT/'firmware/tests/power.cpp'),'-o',str(d/'policy')]);policy=run([str(d/'policy')])
        # Execute a real regression mutation through the same adapter harness.
        source=(ROOT/'firmware/src/power_control.cpp').read_text()
        old='session.configured(present,active && tud_mounted())'
        assert old in source
        (d/'power_control.cpp').write_text(source.replace(old,'active && tud_mounted()'))
        run(command)
        mutation=subprocess.run([str(d/'test')],capture_output=True,text=True,timeout=10)
        assert mutation.returncode!=0,'Stale USB configuration regression escaped the adapter test'
    sources=[Path(__file__),*[(ROOT/'firmware/src'/n) for n in ['power_control.cpp','power_control.h','power_policy.h','board.h']],ROOT/'firmware/tests/power.cpp',ROOT/'firmware/platformio.ini']
    report={'status':'pass','scope':__doc__.strip(),'policy':policy,'adapter':adapter,
            'stale_configuration_mutation_detected':True,'release_ready':False,
            'source_hashes':{str(f.relative_to(ROOT)):hashlib.sha256(f.read_bytes()).hexdigest() for f in sources},
            'remaining':['Physical USB/current measurements including depleted battery and suspend timing','Complete raw-VBUS budget including reset','Off-state wake/suspend execution on target']}
    a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))
if __name__=='__main__':main()
