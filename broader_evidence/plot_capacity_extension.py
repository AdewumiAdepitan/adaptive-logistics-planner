from pathlib import Path
import csv
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
H=Path(__file__).resolve().parent;A=H/'capacity_extension/analysis'
def main():
    with (A/'capacity_effects.csv').open(newline='') as f:rows=list(csv.DictReader(f))
    plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10,'axes.spines.top':False,'axes.spines.right':False,
                         'pdf.fonttype':42,'figure.dpi':140,'savefig.dpi':220})
    fig,axes=plt.subplots(1,2,figsize=(11.4,4.4),sharey=True,layout='constrained')
    for ax,pref in zip(axes,['equal','lateness']):
        data=[r for r in rows if r['preference']==pref];x=np.arange(len(data));assert len(data)==4
        for off,key,color,label in [(-.19,'vehicle_A_gain_pct','#00888c','Vehicle at training rank 1'),(.19,'vehicle_B_gain_pct','#dd9650','Vehicle at training rank 2')]:
            ax.bar(x+off,[float(r[key]) for r in data],width=.35,color=color,label=label)
        ax.set_xticks(x,[r['case'] for r in data]);ax.axhline(0,color='#17344b',lw=.8);ax.set_title('Equal priority' if pref=='equal' else 'Lateness priority')
        ax.grid(axis='y',alpha=.15);ax.set_axisbelow(True)
    axes[0].set_ylabel('Objective reduction versus current resources (%)');axes[1].legend(frameon=False,fontsize=8)
    fig.supxlabel('Each arm: reversal + relocation/swap + three uniform-LNS seeds + three adaptive-LNS seeds.',fontsize=9)
    for ext in ['pdf','png']:fig.savefig(A/('full_portfolio_capacity.'+ext),bbox_inches='tight')
    plt.close(fig);print('Full-portfolio capacity figure written')
if __name__=='__main__':main()
