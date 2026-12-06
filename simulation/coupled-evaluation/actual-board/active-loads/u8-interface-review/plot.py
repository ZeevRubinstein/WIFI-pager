"""Plot measured simulator records; never synthesize an analog SPI waveform."""
from pathlib import Path
import json
import os
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[2]/"proof/plot-libs"))
os.environ["MPLCONFIGDIR"]=str(HERE/".matplotlib")
os.environ["XDG_CACHE_HOME"]=str(HERE/".cache")
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

rows=[json.loads(s) for s in (HERE/"startup-observation/trace.jsonl").read_text().splitlines()]
t=[r["mcu_s"] for r in rows]
plt.rcParams.update({"font.family":"DejaVu Sans","font.size":10,"axes.spines.top":False,"axes.spines.right":False})
fig,axs=plt.subplots(2,2,figsize=(12,8),layout="constrained")
fig.suptitle("Actual firmware display interface: configuration confirmed, timing incomplete",fontsize=15,fontweight="bold")
ax=axs[0,0]
freq=[]
for r in rows:
    s=r["spi"];cl=s["clock"]
    freq.append(80/((((cl>>18)&15)+1)*(((cl>>12)&63)+1)) if s["clk_gate"]&7==7 else np.nan)
ax.step(t,freq,where="post",color="#17677e",lw=2)
ax.set(title="Sampled SPI clock configuration",ylabel="Register-derived frequency (MHz)",xlabel="Simulated firmware time (s)",ylim=(0,12))
ax.text(.98,.06,"10 MHz / mode 0 / MSB first\nNo DMA in any of 15,209 logged transfers",transform=ax.transAxes,ha="right",va="bottom",fontsize=10)
ax=axs[0,1]
ax.plot(t,[r["spi_bytes"]/1000 for r in rows],color="#6551a0",lw=2)
ax.set(title="Bytes delivered to the software panel",ylabel="Cumulative bytes (thousands)",xlabel="Simulated firmware time (s)")
ax.text(.98,.08,"FIFO completes without serial wire delay.\nThis is not a physical timing measurement.",transform=ax.transAxes,ha="right",va="bottom",color="#8b3c20",fontsize=10)
ax=axs[1,0]
for net,col,label in [("+3V3","#17677e","MCU rail"),("LCD_2V8","#6551a0","LCD / U8 rail")]:
    ax.plot(t,[r["circuit"][net] for r in rows],color=col,label=label,lw=1.5)
ax.set(title="Existing actual-board power model, 3.4 V cell",ylabel="Modeled voltage (V)",xlabel="Simulated firmware time (s)",ylim=(2.65,3.4))
ax.legend(loc="center right",frameon=False)
for ax in [axs[0,0],axs[0,1],axs[1,0]]:
    ax.grid(alpha=.15)
    ax.set_xlim(0,t[-1])
raw=np.frombuffer((HERE/"startup-observation/startup.rgb565").read_bytes(),dtype="<u2").reshape(240,320)
rgb=np.stack([((raw>>11)&31)*255//31,((raw>>5)&63)*255//63,(raw&31)*255//31],axis=2).astype(np.uint8)
axs[1,1].imshow(rgb,interpolation="nearest")
axs[1,1].set_title("Actual SPI pixel output at the end of this run")
axs[1,1].axis("off")
fig.supxlabel("Unchanged production app and both PCBs. No backend started in this observation. U8 per-bit analog path remains unqualified.",fontsize=10,color="#5b6470")
fig.savefig(HERE/"display-interface-review.png",dpi=160)
plt.close(fig)
