"""Actual recorded rails, control outputs and firmware SPI frames."""
from pathlib import Path
import json
import os
os.environ.setdefault('MPLCONFIGDIR','/tmp/pager-runtime-matplotlib')
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

HERE=Path(__file__).resolve().parent
RUN=HERE.parent/'runs/idle-wake-5000us-50us-trap'
result=json.loads((RUN/'result.json').read_text())
verification=json.loads((HERE/'verification.json').read_text())
rows=[json.loads(x) for x in (RUN/'trace.jsonl').read_text().splitlines()]
events=json.loads((RUN/'events.json').read_text())
t=np.array([r['mcu_s'] for r in rows])
fig=plt.figure(figsize=(12,10),facecolor='#f7f9fa')
grid=fig.add_gridspec(4,3,height_ratios=[1.15,1,1.5,2.5],hspace=.53,wspace=.18)
ax=fig.add_subplot(grid[0,:]);lcd=fig.add_subplot(grid[1,:],sharex=ax);signals=fig.add_subplot(grid[2,:],sharex=ax)
for a in [ax,lcd,signals]:
    a.set_facecolor('white');a.spines[['top','right']].set_visible(False);a.grid(alpha=.16)
    a.set_xlim(0,t[-1])
ax.plot(t,[r['rail_min_v'] for r in rows],color='#006f83',lw=1,label='MCU 3.3 V rail')
ax.plot(t,[r['rail_max_v'] for r in rows],color='#006f83',lw=.6,alpha=.55)
ax.set_ylabel('MCU supply (V)');ax.set_ylim(3.24,3.32)
ax.set_title('Unchanged firmware and PCB nets: idle wake, messages and USB transitions',loc='left',fontsize=15,pad=18)
ax.legend(loc='lower left',frameon=False,fontsize=9)
lcd.plot(t,[r['lcd_min_v'] for r in rows],color='#835eab',lw=1)
lcd.plot(t,[r['lcd_max_v'] for r in rows],color='#835eab',lw=.6,alpha=.55)
lcd.set_ylabel('LCD supply (V)');lcd.set_ylim(2.79,2.83)
for i,(key,label,color) in enumerate([('motor','Motor','#bc4e2d'),('backlight','Backlight','#b18b12'),('panel_sleeping','LCD asleep','#75608e'),('attached','USB attached','#006f83')]):
    values=np.array([int(r[key]) for r in rows])
    signals.step(t,i+values*.6,where='post',color=color,lw=1.2)
    signals.fill_between(t,i,i+values*.6,step='post',color=color,alpha=.13)
signals.set_yticks([i+.3 for i in range(4)],['Motor','Backlight','LCD asleep','USB attached'])
signals.set_ylim(-.2,4);signals.set_xlabel('Firmware simulated time (seconds)')
sleep=verification['sleep_s']
for a in [ax,lcd,signals]:a.axvline(sleep,color='#7e8c8e',ls='--',lw=.8)
signals.annotate('Idle sleep',xy=(sleep,3.8),xytext=(sleep-8,3.8),ha='center',fontsize=9,arrowprops={'arrowstyle':'->','color':'#566'})
for i,page in enumerate(result['pages']):
    p=fig.add_subplot(grid[3,i]);raw=np.frombuffer((RUN/f'{page["id"]}-0.rgb565').read_bytes(),dtype='<u2').reshape(240,320)
    rgb=np.stack([((raw>>11)&31)*255//31,((raw>>5)&63)*255//63,(raw&31)*255//31],axis=-1).astype(np.uint8)
    p.imshow(rgb);p.set_xticks([]);p.set_yticks([])
    for spine in p.spines.values():spine.set_color('#aeb8bc')
    p.set_title(f'Message {i+1} · {verification["message_latency_simulated_s"][i]:.3f}s',fontsize=11,pad=10)
    p.set_xlabel('Saved firmware SPI pixels',fontsize=9,color='#4f6269')
fig.text(.07,.035,'Limited circuit/load models; no measured RF latency or 16-hour battery-life claim. PCB and production firmware unchanged.',fontsize=9,color='#53626a')
fig.subplots_adjust(top=.92,bottom=.085,left=.1,right=.97)
fig.savefig(HERE/'idle-wake-results.png',dpi=170)
print(HERE/'idle-wake-results.png')
