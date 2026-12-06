#!/usr/bin/env python3
"""Dimensioned evidence views, generated from audited datums, not a mockup."""
import json
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle, Polygon

HERE = Path(__file__).resolve().parent
report = json.loads((HERE/'interface-audit.json').read_text())
assert report['status'] == 'INCOMPLETE_NOT_RELEASED'
native = json.loads((HERE/'native-connectors.json').read_text())['boards']['jlc']['connectors']
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10,'axes.titlesize':13})
fig = plt.figure(figsize=(15,10),facecolor='#f6f8fa')
grid=fig.add_gridspec(2,2,height_ratios=[1,1.05],hspace=.4,wspace=.2,
                     left=.06,right=.97,bottom=.08,top=.87)


def body(ax, ref, color='#626e7a'):
    g=[x for x in native[ref]['graphics'] if x['layer']=='F.Fab']
    for line in g:
        if line['polygons']:
            for polygon in line['polygons']:
                ax.add_patch(Polygon(polygon,closed=True,fill=False,edgecolor=color,lw=1.4,zorder=3))
        elif line['is_rectangle']:
            x,y=line['start'];xx,yy=line['end']
            ax.add_patch(Rectangle((min(x,xx),min(y,yy)),abs(xx-x),abs(yy-y),
                                  fill=False,edgecolor=color,lw=1.4,zorder=3))
        else:
            ax.plot([line['start'][0],line['end'][0]], [line['start'][1],line['end'][1]],
                    color=color,lw=1.4,zorder=3)
    xy=native[ref]['position']
    if ref=='M1':xy=(59.35,43.7)
    if ref=='J4':xy=(56.5,37)
    if ref=='U4':xy=(34.3,12)
    ax.text(*xy,ref,ha='center',va='center',fontsize=9,color=color,
            bbox={'facecolor':'white','alpha':.85,'edgecolor':'none','pad':1},zorder=5)


def connector_view(ax, name, refs, limits):
    case=report['connector_screen']['cases'][name]
    x,y,_,xx,yy,_=case['bounds'];dx,dy,_=case['axis'];travel=case['screen_travel_mm']
    ax.add_patch(Rectangle((x,y),xx-x+dx*travel,yy-y+dy*travel,
                          edgecolor='#b45e21',facecolor='#e6a867',alpha=.18,hatch='///',lw=1.4))
    ax.add_patch(Rectangle((x,y),xx-x,yy-y,edgecolor='#087f8c',facecolor='#44b0bb',alpha=.35,lw=1.8))
    for ref in refs: body(ax,ref)
    ax.set_xlim(*limits[0]);ax.set_ylim(*limits[1]);ax.invert_yaxis();ax.set_aspect('equal')
    ax.set_xlabel('PCB X (mm)');ax.set_ylabel('PCB Y (mm)')
    ax.grid(alpha=.18);ax.set_facecolor('white')
    ax.annotate('',xy=(xx+dx*travel,yy+dy*travel),xytext=(xx,yy),
                arrowprops={'arrowstyle':'->','color':'#b45e21','lw':2})
    ax.text(.01,-.25,'Teal: mated plug envelope\nHatch: straight withdrawal space',
            transform=ax.transAxes,fontsize=9,color='#35485a')


ax1=fig.add_subplot(grid[0,0]);connector_view(ax1,'PHR-2',['J1','R70','R71','J4','M1'],((38,65),(35.5,49)))
ax1.set_title('J1 battery plug: exact clearance still unresolved',loc='left',pad=12)
ax1.text(38.5,48.0,'Pin 1 = VBAT (+)    Pin 2 = GND',fontsize=9)
ax2=fig.add_subplot(grid[0,1]);connector_view(ax2,'SHR-02V-S',['J2','C4','U4'],((26.5,37),(2.5,16)))
ax2.set_title('J2 sensor plug: check withdrawal past U4',loc='left',pad=12)
ax2.text(27,15.2,'Pin 1 = BAT_TS    Pin 2 = GND',fontsize=9)

ax3=fig.add_subplot(grid[1,:]);ax3.set_facecolor('white')
def rect(x,y,w,h,fc,ec=None,**kw):
    ax3.add_patch(Rectangle((x,y),w,h,facecolor=fc,edgecolor=ec or fc,**kw))
rect(2,11.45,66.5,1.2,'#427c61')
rect(4.5,13.4,28,2.4,'#828b94');rect(39,13.4,28,2.4,'#828b94')
case=report['ntc_front_mount_candidate']['cases'][-1]
x,y,z,xx,yy,zz=case['body_bounds_mm']
rect(3.8,16.14,62.7,6.36,'#c8d0d5')
rect(x-.2,z-.2,xx-x+.4,zz-z+.4,'none','#e38b31',lw=1.5,linestyle='--')
rect(x,z,xx-x,zz-z,'#b84e4e')
rect(x,zz,xx-x,.132,'#e6bb51')
rect(-.6,23.5,71.7,2.4,'#555f68')
ax3.text(8,12.05,'PCB',color='white',va='center')
ax3.text(7,14.6,'Internal retainer',color='white',va='center')
ax3.text(43,14.6,'Internal retainer',color='white',va='center')
ax3.text(7,19.3,'Battery + existing 20% thickness reservation',color='#2e3e4a',va='center')
ax3.text(7,24.7,'Continuous rear floor - 2.4 mm',color='white',va='center')
ax3.annotate('103AT-2 candidate\nfull part and lead envelope',xy=(35.25,14.9),xytext=(42,8.7),
             arrowprops={'arrowstyle':'->','color':'#8c3e3e'},color='#8c3e3e',fontsize=10)
ax3.annotate('0.758 mm minimum to PCB\nwith 0.2 mm added allowance',xy=(35.25,13),xytext=(6,8.7),
             arrowprops={'arrowstyle':'->','color':'#b45e21'},color='#8b4b1c',fontsize=10)
ax3.set_xlim(-1,72);ax3.set_ylim(6.5,27);ax3.invert_yaxis();ax3.set_aspect('equal')
ax3.set_xlabel('Case X (mm)');ax3.set_ylabel('Case Z (mm; rearward)');ax3.grid(alpha=.15)
ax3.set_title('Candidate sensor location between retainers - section at Y = 30 mm',loc='left',pad=12)
fig.suptitle('Harness fit review | BOTH PCBs unchanged | NOT PRINT-READY',x=.06,y=.97,ha='left',fontsize=20,color='#203442')
fig.text(.06,.918,'Native PCB positions + manufacturer catalog dimensions. Rectangles are conservative envelopes; overlaps are review flags.',fontsize=11,color='#445664')
fig.text(.06,.025,'Sensor mount is a space study only. Thermal attachment, insulation, wire routing and strain relief are not yet qualified.',fontsize=11,color='#6d3f28')
fig.savefig(HERE/'interfaces.png',dpi=160,facecolor=fig.get_facecolor())
fig.savefig(HERE/'interfaces.svg',facecolor=fig.get_facecolor())
print(HERE/'interfaces.png')
