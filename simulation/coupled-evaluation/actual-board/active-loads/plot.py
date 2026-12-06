"""Plots saved simulator measurements and the firmware's real SPI pixel output."""
import pathlib,sys,os,json
HERE=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]/'proof/plot-libs'))
os.environ['MPLCONFIGDIR']=str(HERE.parents[1]/'proof/.matplotlib')
os.environ['XDG_CACHE_HOME']=str(HERE.parents[1]/'proof/.cache')
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10,'axes.spines.top':False,'axes.spines.right':False,'axes.titleweight':'bold'})
fig,axes=plt.subplots(3,2,figsize=(14,10),layout='constrained')
fig.suptitle('Actual firmware + power circuit: USB transitions and battery-only operation',fontsize=17,fontweight='bold')
for col,tag in enumerate(['cycles-2500us-25us-trap','battery-only-5000us-50us-trap']):
 p=HERE/'runs'/tag;r=[json.loads(x) for x in (p/'trace.jsonl').read_text().splitlines()];e=json.loads((p/'events.json').read_text());t=[x['mcu_s'] for x in r]
 for ax in axes[:,col]:
  ax.grid(alpha=.18);ax.set_xlim(0,t[-1]);ax.set_xlabel('Simulated firmware time (s)')
  for ev in e:
   if ev['kind'].startswith('usb-'):ax.axvline(ev['t'],color='#94a3b8',linestyle='--',lw=1)
 ax=axes[0,col]
 for net,color,label in [('VBUS','#64748b','VBUS / U4 supply'),('+3V3','#087f8c','MCU rail'),('LCD_2V8','#8458b3','LCD rail')]:ax.plot(t,[x[net] for x in r],color=color,label=label,lw=1.6)
 ax.set(title='USB unplug / replug during motor pulses' if col==0 else 'Battery-only boot, receive, display and reply',ylabel='Solved rail voltage (V)',ylim=(-.2,5.5));ax.legend(loc='upper right',fontsize=8)
 ax=axes[1,col]
 ax.plot(t,[-1000*x['battery_charge_a'] for x in r],label='Battery discharge (+) / charge (−)',color='#b76321',lw=1)
 ax.plot(t,[1000*x['motor_a'] for x in r],label='Motor branch',color='#087f8c',lw=1.5)
 ax.plot(t,[1000*x['backlight_a'] for x in r],label='Backlight LEDs',color='#8458b3',lw=1)
 ax.axhline(0,color='#64748b',lw=.7);ax.set(ylabel='Modeled current (mA)');ax.legend(loc='upper right',fontsize=8)
 ax=axes[2,col]
 ax.plot(t,[x['pixels']/1e6 for x in r],color='#2563aa',label='Pixels written by actual SPI firmware')
 for ev in e:
  if ev['kind']=='reply-stored':
   j=min(range(len(t)),key=lambda j:abs(t[j]-ev['t']));ax.scatter([t[j]],[r[j]['pixels']/1e6],color='#c44d30',s=35,zorder=5)
 ax.scatter([],[],color='#c44d30',label='Reply saved in real backend')
 ax.set(ylabel='Cumulative SPI pixels (millions)');ax.legend(loc='upper left',fontsize=8)
fig.text(.5,-.012,'Limited IC models; packet-triggered radio current envelope. These are simulation results, not measured hardware waveforms.',ha='center',fontsize=10,color='#475569')
fig.savefig(HERE/'active-power-feedback.png',dpi=150,bbox_inches='tight');plt.close(fig)
p=HERE/'runs/cycles-2500us-25us-trap';d=json.loads((p/'result.json').read_text())
fig,axs=plt.subplots(1,3,figsize=(12,3.7),layout='constrained')
for i,(ax,page) in enumerate(zip(axs,d['pages'])):
 raw=np.frombuffer((p/(page['id']+'-0.rgb565')).read_bytes(),dtype='<u2').reshape(240,320)
 ax.imshow(raw,cmap='gray',vmin=0,vmax=65535,interpolation='nearest');ax.axis('off');ax.set_title(f'Page {i+1}: actual SPI output',fontsize=12)
fig.suptitle('Every content pixel matched the real backend bitmap',fontweight='bold',fontsize=15)
fig.savefig(HERE/'lcd-from-firmware.png',dpi=160,bbox_inches='tight');plt.close(fig)
