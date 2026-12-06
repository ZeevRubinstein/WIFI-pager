"""Measured co-simulation traces, without rendered or invented device states."""
import pathlib,sys,os,json
HERE=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]/'proof/plot-libs'))
os.environ['MPLCONFIGDIR']=str(HERE.parents[1]/'proof/.matplotlib')
os.environ['XDG_CACHE_HOME']=str(HERE.parents[1]/'proof/.cache')
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.ticker import MultipleLocator
def read(tag):return [json.loads(x) for x in (HERE/'runs'/tag/'trace.jsonl').read_text().splitlines()]
a=read('cycles-5000us-50us');b=read('battery-only-5000us-50us')
t=[r['mcu_s'] for r in a];tb=[r['mcu_s'] for r in b]
samples=[r for i,r in enumerate(a) if r['valid'] and i and r['sequence']>a[i-1]['sequence']]
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':11,'axes.spines.top':False,'axes.spines.right':False,'axes.titleweight':'bold'})
fig,axes=plt.subplots(2,2,figsize=(14,8.8),layout='constrained')
fig.suptitle('USB unplug / replug and battery operation — executed production firmware',fontsize=18,fontweight='bold')
for ax in [axes[0,0],axes[1,0],axes[0,1]]:
 for x,y in [(1.8,4.8),(8,11)]:ax.axvspan(x,y,color='#e7edf4',zorder=0)
 ax.set_xlim(.65,13.3);ax.set_xlabel('Simulated firmware time (s)');ax.grid(alpha=.18)
ax=axes[0,0]
ax.plot(t,[r['VBUS_RAW'] for r in a],color='#226da8',label='USB connector rail')
ax.plot(t,[r['u4a_supply_v'] for r in a],color='#78913e',linestyle='--',label='Actual U4 supply')
ax.scatter([r['mcu_s'] for r in samples],[r['vbus_mv']/1000 for r in samples],s=16,color='#a44ca0',label='Firmware VBUS reading',zorder=3)
ax.set(title='Open cable: capacitors discharge; U4 loses power',ylabel='Voltage (V)',ylim=(-.25,5.6))
ax.text(3.3,2.8,'Unplugged',ha='center',color='#52677b');ax.text(9.5,2.8,'Unplugged',ha='center',color='#52677b')
ax.legend(loc='upper center',fontsize=9,ncols=2)
ax=axes[1,0]
ax.plot(t,[r['battery_charge_a']*1000 for r in a],color='#c66a1f',linewidth=1.8)
ax.axhline(0,color='#697687',linewidth=.8)
for x,y,name in [(6.6,7.3,'Hot'),(11.8,12.5,'Cold')]:
 ax.axvspan(x,y,color='#f6dcc1',zorder=0);ax.text((x+y)/2,140,name,ha='center',fontsize=10)
ax.set(title='Charging recovers; both U4 fault channels still stop it',ylabel='Battery current (mA)',ylim=(-45,285))
ax.text(3.3,80,'Battery powers load',ha='center',color='#52677b',fontsize=10)
ax=axes[0,1]
ax.plot(t,[r['CHG_EN2'] for r in a],label='GPIO13 → U2 + Q3/R81',color='#127f78')
ax.plot(t,[r['CHG_CE_N'] for r in a],label='U4 → Q1 → charger CE',color='#a44ca0')
ax.set(title='Physical control signals remain in the feedback loop',ylabel='Pin voltage (V)',ylim=(-.25,5.6));ax.legend(loc='upper left',fontsize=9)
ax=axes[1,1]
ax.plot(tb,[r['VBAT'] for r in b],color='#52677b',label='Solved battery terminal')
good=[r for i,r in enumerate(b) if r['valid'] and i and r['sequence']>b[i-1]['sequence']]
ax.scatter([r['mcu_s'] for r in good],[r['battery_mv']/1000 for r in good],s=8,color='#127f78',label='Production battery ADC')
ax.plot(tb,[r['+3V3'] for r in b],color='#226da8',label='Modeled MCU rail')
ax.axvspan(30.643271,31.850221,color='#e7edf4')
ax.annotate('Idle off → key wake',xy=(31.25,3.30),xytext=(19,3.345),fontsize=10,arrowprops={'arrowstyle':'->','color':'#52677b'})
ax.set(title='Battery only: 3.4V cell, fixed 80mA rail load',xlabel='Simulated firmware time (s)',ylabel='Voltage (V)',xlim=(.65,32.5),ylim=(3.27,3.43));ax.grid(alpha=.18);ax.legend(loc='upper left',fontsize=9)
fig.supxlabel('107 checks passed • U4 numerical port retained in circuit • Other power ICs use bounded functional models\nNo PCB or firmware changes. This is power/ADC integration evidence, not complete electrical or battery-life validation.',fontsize=10,color='#485365')
fig.savefig(HERE/'usb-battery-feedback.png',dpi=160)

