#!/usr/bin/env python3
"""Prepare/build a separate USB-powered N8R8 bench copy of the pager firmware."""
import argparse,hashlib,json,os,shutil,subprocess,time
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[1];PROJECT=HERE/'firmware';RUN=ROOT/'verify/runs/2026-12-04-bench-n8r8'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def sources(base):
    return {str(p.relative_to(base)):sha(p) for p in sorted((base/'src').glob('*')) if p.is_file()} | {p:sha(base/p) for p in ['platformio.ini','partitions.csv']}
def write(p,d):p.write_text(json.dumps(d,indent=2)+'\n')
def prepare():
    production=ROOT/'firmware';before=sources(production)
    assert not PROJECT.exists(),'Bench project exists; inspect before replacing it'
    PROJECT.mkdir(parents=True);shutil.copytree(production/'src',PROJECT/'src')
    for name in ['platformio.ini','partitions.csv']:shutil.copyfile(production/name,PROJECT/name)
    edits={'src/board.h':[('Clock=36, Mosi=35','Clock=39, Mosi=40'),('CcOut1=37, CcOut2=38','CcOut1=14, CcOut2=21'),
             ('// Rev F physical pin assignments; validated against the exported KiCad netlist.','// BENCH ONLY: Waveshare N8R8-M. Requires GPIO8-to-GND strap; no pager power hardware.')],
           'src/power_control.cpp':[('USB.productName("Wi-Fi Pager Rev F")','USB.productName("Wi-Fi Pager BENCH N8R8")')]}
    for name,changes in edits.items():
        p=PROJECT/name;s=p.read_text()
        for old,new in changes:assert s.count(old)==1,(name,old);s=s.replace(old,new)
        p.write_text(s)
    after=sources(PROJECT);assert [p for p,h in before.items() if after[p]!=h]==sorted(edits)
    # Compile the actual generated header and test pin uniqueness/reservations.
    probe=HERE/'pin_check.cpp'
    probe.write_text('''#include "firmware/src/board.h"
#include <cassert>
#include <set>
int main() {
  using namespace Board;
  assert(Clock==39 && Mosi==40 && CcOut1==14 && CcOut2==21);
  assert(ChipSelect==9 && DataCommand==10 && Reset==11 && Backlight==5);
  assert(Keys[0]==18 && Keys[1]==17 && Keys[2]==16 && Keys[3]==15 && Back==15);
  assert(PowerGood==8 && Charging==7 && ChargeEn1==12 && ChargeEn2==13);
  assert(DisplaySpiHz==10000000UL && FrameBytes==9600);
  int pins[]={Clock,Mosi,ChipSelect,DataCommand,Reset,Backlight,Motor,ChargeEn1,ChargeEn2,
              Charging,PowerGood,CcOut1,CcOut2,BatteryAdc,VbusAdc,Keys[0],Keys[1],Keys[2],Keys[3]};
  std::set<int> unique,forbidden={0,3,19,20,26,27,28,29,30,31,32,33,34,35,36,37,38,43,44,45,46,48};
  for(int pin:pins) { assert(!forbidden.count(pin)); assert(unique.insert(pin).second); }
}
''')
    subprocess.run(['c++','-std=c++17',str(probe),'-o',str(HERE/'pin_check')],check=True)
    subprocess.run([str(HERE/'pin_check')],check=True)
    assert before==sources(production),'Production firmware changed'
    write(HERE/'prepared.json',{'status':'isolated_bench_copy_and_compiled_pin_checks_pass','release_ready':False,
        'production_hashes':before,'bench_hashes':after,'modified_files':sorted(edits),'pin_checks':'Actual generated C++ header: expected pins, no duplicates, no USB/PSRAM/strap/RGB/UART conflicts',
        'required_hardware':'Waveshare ESP32-S3-DEV-KIT-N8R8-M; GPIO8 strapped to GND while USB powered; four grounded keys; configured ST7789 carrier',
        'limits':'No charger, CC detector, battery or motor driver on bench. Does not qualify production power, RF antenna, mechanical fit or runtime.',
        'input_hashes':{str(p.relative_to(ROOT)):sha(p) for p in [Path(__file__),probe,ROOT/'references/validation-kit/ESP32-S3-DEV-KIT-N8R8-schematic.pdf']}})
    print('Prepared separate bench firmware; production source unchanged; compiled pin checks pass.')
def build():
    p=HERE/'prepared.json';d=json.loads(p.read_text())
    assert d['production_hashes']==sources(ROOT/'firmware') and d['bench_hashes']==sources(PROJECT)
    for rel,h in d['input_hashes'].items():assert sha(ROOT/rel)==h
    RUN.mkdir(parents=True,exist_ok=False);env=os.environ.copy();env['PLATFORMIO_CORE_DIR']=str(ROOT/'.tools/pio-core');env['PLATFORMIO_SETTING_ENABLE_TELEMETRY']='No'
    command=[str(ROOT/'.tools/pio/bin/pio'),'run','--project-dir',str(PROJECT),'--environment','pager'];begin=time.monotonic()
    with (RUN/'build.log').open('w') as log:
        try:result=subprocess.run(command,env=env,stdout=log,stderr=subprocess.STDOUT,timeout=300);code=result.returncode
        except subprocess.TimeoutExpired:code=-1
    report={'status':'pass' if code==0 else 'fail','exit_code':code,'release_ready':False,'command':command,'elapsed_seconds':time.monotonic()-begin,
        'scope':'Compile/link USB-powered bench variant, not hardware execution or production acceptance','artifacts':{},
        'source_unchanged':d['bench_hashes']==sources(PROJECT),'production_source_unchanged':d['production_hashes']==sources(ROOT/'firmware'),
        'input_hashes':{str(p.relative_to(ROOT)):sha(p),str(Path(__file__).relative_to(ROOT)):sha(Path(__file__))},
        'bench_source_hashes':sources(PROJECT),'production_source_hashes':sources(ROOT/'firmware')}
    if code==0:
        for name in ['firmware.bin','firmware.elf','bootloader.bin','partitions.bin']:
            artifact=PROJECT/'.pio/build/pager'/name;shutil.copyfile(artifact,RUN/name)
            report['artifacts'][name]={'sha256':sha(artifact),'bytes':artifact.stat().st_size}
    if not report['source_unchanged'] or not report['production_source_unchanged']:report['status']='fail'
    write(RUN/'report.json',report);print(json.dumps({k:v for k,v in report.items() if k not in ['bench_source_hashes','production_source_hashes','input_hashes']},indent=2))
    assert report['status']=='pass','Bench build failed; inspect terminal log, do not start a second live build'
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('action',choices=['prepare','build']);a=p.parse_args()
    prepare() if a.action=='prepare' else build()
