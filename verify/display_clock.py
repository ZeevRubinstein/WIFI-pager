#!/usr/bin/env python3
"""Run the actual pinned Adafruit init/rotation/address code with recorded IO.

Only Arduino/SPITFT hardware primitives are replaced. The real ST77xx and
ST7789 source files come from the locally cached PlatformIO library archive.
The inherited driver is also run to prove this harness catches its 32MHz init.
"""
import argparse,hashlib,json,subprocess,tarfile,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
FILES={'Adafruit_ST7789.cpp','Adafruit_ST7789.h','Adafruit_ST77xx.cpp','Adafruit_ST77xx.h','library.properties'}
ARDUINO=r'''#pragma once
#include <cstdint>
#include <cstddef>
using boolean=bool;
#define PROGMEM
#define SPI_MODE0 0
#define LOW 0
#define HIGH 1
inline uint8_t pgm_read_byte(const uint8_t* p){return *p;}
inline void delay(unsigned long){}
inline void digitalWrite(int,int){}
class SPIClass {};
'''
TRANSPORT=r'''#pragma once
#include "Arduino.h"
#include <vector>
struct Transfer {uint8_t command; uint32_t frequency;};
class Adafruit_SPITFT {
public:
 template<class... Args> Adafruit_SPITFT(uint16_t w,uint16_t h,Args...):_width(w),_height(h){}
 virtual void begin(uint32_t)=0;
 void initSPI(uint32_t hz,uint8_t mode){_freq=hz;spiModeObserved=mode;}
 void sendCommand(uint8_t command,const uint8_t* =nullptr,uint8_t =0){transfers.push_back({command,_freq});}
 void writeCommand(uint8_t command){sendCommand(command);}
 void SPI_WRITE32(uint32_t){}
 void setSPISpeed(uint32_t hz){_freq=hz;}
 int width()const{return _width;}
 int height()const{return _height;}
 std::vector<Transfer> transfers;
 uint8_t spiModeObserved=255;
protected:
 uint32_t _freq=0;
 uint8_t invertOnCommand=0,invertOffCommand=0,rotation=0;
 uint16_t _xstart=0,_ystart=0,_width=0,_height=0;
};
'''
HARNESS=r'''#include "display.h"
#include <cassert>
#include <iostream>
#ifdef MUTATE_INHERITED
using UnderTest=Adafruit_ST7789;
#else
using UnderTest=PagerDisplay;
#endif
int main(){
 SPIClass spi;UnderTest lcd(&spi,9,10,11);
 lcd.init(240,320,SPI_MODE0);
 assert(lcd.transfers.size()>=9);
 assert(lcd.transfers.front().command==ST77XX_SWRESET);
 assert(lcd.spiModeObserved==SPI_MODE0);
 // Simulate the old post-init speed adjustment as well: it cannot undo
 // overclocked commands already sent during the real initialization.
 lcd.setSPISpeed(Board::DisplaySpiHz);
 lcd.setRotation(1);lcd.setAddrWindow(0,0,320,240);
 assert(lcd.width()==320 && lcd.height()==240);
 bool sleptOut=false,displayOn=false;
 for(const auto& x:lcd.transfers){
   if(!x.frequency || 1e9/x.frequency<66.0){
     std::cerr<<"ST7789 write period violated: "<<x.frequency<<" Hz\n";return 3;
   }
   sleptOut|=x.command==ST77XX_SLPOUT;displayOn|=x.command==ST77XX_DISPON;
 }
 assert(sleptOut && displayOn);
 std::cout<<"Checked "<<lcd.transfers.size()<<" real-driver command transfers, landscape geometry and SPI mode\n";
}
'''
def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--core-directory',required=True,type=Path);p.add_argument('--output',required=True,type=Path);a=p.parse_args()
 source={};archive=None
 for candidate in (a.core_directory/'.cache/downloads').iterdir():
  if not candidate.is_file() or candidate.stat().st_size>2000000:continue
  try:t=tarfile.open(candidate)
  except tarfile.TarError:continue
  with t:
   members={m.name:m for m in t if m.name in FILES}
   if FILES<=members.keys():
    source={n:t.extractfile(members[n]).read() for n in FILES};archive=candidate;break
 assert source,'Pinned Adafruit library archive missing; run the target dependency installation first'
 assert b'version=1.10.4' in source['library.properties'],'Unexpected display library version'
 with tempfile.TemporaryDirectory(prefix='pager-display-clock-') as tmp:
  d=Path(tmp)
  for name,data in source.items():(d/name).write_bytes(data)
  for name in ['Print.h','Adafruit_GFX.h','Adafruit_SPITFT_Macros.h','pins_arduino.h','wiring_private.h','SPI.h']:(d/name).write_text('#pragma once\n#include "Arduino.h"\n')
  (d/'Arduino.h').write_text(ARDUINO);(d/'Adafruit_SPITFT.h').write_text(TRANSPORT);(d/'harness.cpp').write_text(HARNESS)
  command=['c++','-std=c++11','-I',str(d),'-I',str(ROOT/'firmware/src'),str(d/'harness.cpp'),str(d/'Adafruit_ST77xx.cpp'),str(d/'Adafruit_ST7789.cpp'),'-o',str(d/'clock-test')]
  subprocess.run(command,check=True,capture_output=True,text=True,timeout=45)
  run=subprocess.run([str(d/'clock-test')],capture_output=True,text=True,timeout=10)
  assert run.returncode==0,run.stdout+run.stderr
  subprocess.run(command+['-DMUTATE_INHERITED'],check=True,capture_output=True,text=True,timeout=45)
  mutant=subprocess.run([str(d/'clock-test')],capture_output=True,text=True,timeout=10)
  assert mutant.returncode==3 and '32000000' in mutant.stderr,'Inherited overclock regression was not detected'
 report={'status':'pass','scope':'actual pinned display driver with host-recorded SPI primitives; no ESP32 signal waveform or physical LCD test',
  'positive_run':run.stdout.strip(),'inherited_regression_detected':mutant.stderr.strip(),
  'library_version':'1.10.4','library_archive_sha256':hashlib.sha256(archive.read_bytes()).hexdigest(),
  'library_source_sha256':{n:hashlib.sha256(v).hexdigest() for n,v in source.items()},
  'source_hashes':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in [Path(__file__),ROOT/'firmware/src/display.h',ROOT/'firmware/src/board.h',ROOT/'firmware/src/main.cpp']}}
 a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
if __name__=='__main__':main()
