import pathlib,sys,os,json
HERE=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'proof/plot-libs'))
os.environ['MPLCONFIGDIR']=str(HERE.parent/'proof/.matplotlib')
os.environ['XDG_CACHE_HOME']=str(HERE.parent/'proof/.cache')
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
rows=[json.loads(x) for x in (HERE/'runs/none-5000us/trace.jsonl').read_text().splitlines()]
sweep=[json.loads(x) for x in (HERE/'runs/none-5000us-supply-sweep/trace.jsonl').read_text().splitlines()]
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10,'axes.spines.top':False,'axes.spines.right':False})
fig,ax=plt.subplots(2,2,figsize=(13,8),layout='constrained')
fig.suptitle('Actual pager firmware ↔ netlist-derived power circuit',fontsize=19,fontweight='bold')
t=[r['mcu_s'] for r in rows]
for a in [ax[0,0],ax[0,1],ax[1,0]]:
    a.axvspan(2,3,color='#ffdda6',alpha=.5);a.axvspan(4,5,color='#cce7ff',alpha=.65)
    a.set_xlim(.6,8);a.set_xlabel('Firmware time (s)');a.grid(alpha=.2)
ax[0,0].plot(t,[r['CHG_EN2'] for r in rows],label='GPIO13 → U2 EN2 + Q3',color='#137a76')
ax[0,0].plot(t,[r['CHG_CE_N'] for r in rows],label='U4 → Q1 → charger CE̅',color='#9857a1')
ax[0,0].set(title='Real control connections',ylabel='Pin voltage (V)');ax[0,0].legend(loc='lower right',fontsize=9)
ax[0,1].plot(t,[r['battery_charge_a']*1000 for r in rows],color='#d16b24')
ax[0,1].set(title='Charging stops at both U4 faults',ylabel='Modeled battery charge current (mA)')
ax[0,1].text(2.5,110,'Hot',ha='center');ax[0,1].text(4.5,110,'Cold',ha='center')
ax[1,0].plot(t,[r['VBAT']*1000 for r in rows],label='ngspice VBAT',color='#444',linewidth=2)
sample=[];prev=None
for r in rows:
    if r['sequence']!=prev and r['valid']:sample.append(r);prev=r['sequence']
ax[1,0].scatter([r['mcu_s'] for r in sample],[r['battery_mv'] for r in sample],label='Production ADC result',s=22,color='#137a76',zorder=3)
ax[1,0].set(title='Battery feedback reaches production firmware',ylabel='Battery voltage (mV)');ax[1,0].legend(loc='lower right',fontsize=9)
ts=[r['mcu_s'] for r in sweep]
ax[1,1].plot(ts,[r['VBUS_RAW'] for r in sweep],color='#444',label='ngspice VBUS_RAW')
ax[1,1].plot(ts,[r['VBAT'] for r in sweep],color='#a58a69',label='ngspice VBAT')
sample=[];prev=None
for r in sweep:
    if r['sequence']!=prev and r['valid']:sample.append(r);prev=r['sequence']
ax[1,1].scatter([r['mcu_s'] for r in sample],[r['vbus_mv']/1000 for r in sample],s=15,color='#9857a1',label='Firmware VBUS')
ax[1,1].scatter([r['mcu_s'] for r in sample],[r['battery_mv']/1000 for r in sample],s=15,color='#137a76',label='Firmware battery')
ax[1,1].set(title='Both ADC channels track supply changes',ylabel='Voltage (V)',xlabel='Firmware time (s)',xlim=(.6,3.8),ylim=(3.3,5.4));ax[1,1].grid(alpha=.2);ax[1,1].legend(fontsize=8,loc='center right')
fig.supxlabel('TI U4 family macromodel + bounded functional power-chip models. Not full-board electrical validation.',fontsize=10,color='#555')
fig.savefig(HERE/'actual-board-feedback.png',dpi=170)
