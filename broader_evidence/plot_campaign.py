"""Standalone publication figures from audited CSVs; no optimization here."""
from pathlib import Path
import csv,json
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

H=Path(__file__).resolve().parent;A=H/'analysis';F=A/'figures';F.mkdir(exist_ok=True)
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10,'axes.spines.top':False,
    'axes.spines.right':False,'axes.titleweight':'bold','figure.dpi':140,'savefig.dpi':220,
    'pdf.fonttype':42,'ps.fonttype':42})
TEAL='#00888c';NAVY='#17344b';ORANGE='#dd9650';RED='#b64343'
def read(name):
    with (A/(name+'.csv')).open(newline='',encoding='utf-8') as f:return list(csv.DictReader(f))
def case_key(c):return tuple(map(int,c.split('_')))
def finish(fig,name):
    fig.savefig(F/(name+'.png'),bbox_inches='tight');fig.savefig(F/(name+'.pdf'),bbox_inches='tight');plt.close(fig)

def main():
    data=read('primary_case_summary');methods=['same_pickup','reversal','relocate_swap','lns_uniform','lns_adaptive']
    labels=['Same\npickup','Reversal','Relocate\n+ swap','Uniform\nLNS','Adaptive\nLNS']
    fig,axes=plt.subplots(1,2,figsize=(11.4,4.2),sharey=True,layout='constrained')
    for ax,pref in zip(axes,['equal','lateness']):
        for x,m in enumerate(methods):
            vals=np.array([float(r['gain_vs_conventional_pct']) for r in data if r['preference']==pref and r['method']==m])
            assert len(vals)==8,(pref,m,len(vals))
            ax.bar(x,float(vals.mean()),color=TEAL if m=='lns_adaptive' else NAVY,alpha=.85,width=.68)
            ax.scatter(x+np.linspace(-.2,.2,len(vals)),vals,s=16,facecolor='white',edgecolor='#455666',linewidth=.7,zorder=3)
        ax.set_xticks(range(5),labels);ax.axhline(0,color='black',lw=.8)
        ax.set_title('Equal priority' if pref=='equal' else 'Lateness priority');ax.grid(axis='y',alpha=.15);ax.set_axisbelow(True)
    axes[0].set_ylabel('Objective reduction versus conventional (%)')
    fig.supxlabel('Bars: mean of eight cases. Dots: case means (five seeds for LNS).',fontsize=9)
    finish(fig,'01_algorithm_comparison')
    paired=[r for r in read('paired_algorithm_effects') if r['comparator']=='lns_uniform']
    cases=json.loads((H/'protocol.json').read_text())['evaluation_cases'];y=np.arange(len(cases))
    fig,ax=plt.subplots(figsize=(9.8,5.1),layout='constrained')
    for offset,pref,color,label in [(-.18,'equal',TEAL,'Equal priority'),(.18,'lateness',ORANGE,'Lateness priority')]:
        v=[float(next(r['mean_adaptive_gain_pct'] for r in paired if r['case']==c and r['preference']==pref)) for c in cases]
        ax.barh(y+offset,v,height=.32,color=color,label=label)
    ax.set_yticks(y,cases);ax.invert_yaxis();ax.axvline(0,color=NAVY,lw=1);ax.grid(axis='x',alpha=.15);ax.set_axisbelow(True)
    ax.set_xlabel('Paired adaptive improvement over uniform LNS (%)\nPositive = adaptive better; negative = uniform better. Mean of five paired seeds.')
    ax.set_title('Does learning improve the same search moves?');ax.legend(frameon=False,loc='best')
    finish(fig,'02_learning_ablation')
    cap=read('capacity_effects');fig,axes=plt.subplots(1,2,figsize=(11.4,4.4),sharey=True,layout='constrained')
    for ax,pref in zip(axes,['equal','lateness']):
        records=sorted([r for r in cap if r['preference']==pref],key=lambda r:case_key(r['case']));xx=np.arange(len(records))
        for offset,key,color,label in [(-.19,'vehicle_A_gain_pct',TEAL,'Vehicle at A'),(.19,'vehicle_B_gain_pct',ORANGE,'Vehicle at B')]:
            ax.bar(xx+offset,[float(r[key]) for r in records],width=.35,color=color,label=label)
        ax.set_xticks(xx,[r['case'] for r in records]);ax.axhline(0,color=NAVY,lw=.8);ax.set_title('Equal priority' if pref=='equal' else 'Lateness priority')
        ax.grid(axis='y',alpha=.15);ax.set_axisbelow(True)
    axes[0].set_ylabel('Objective reduction versus current resources (%)');axes[1].legend(frameon=False)
    fig.supxlabel('Same candidate set in each arm: reversal + three adaptive seeds. Entered sites, no cost optimization.',fontsize=9)
    finish(fig,'03_capacity_comparison')
    stress=read('dock_stress_effects');fig,axes=plt.subplots(1,2,figsize=(11.4,4.4),sharey=True,layout='constrained')
    for ax,pref in zip(axes,['equal','lateness']):
        cs=sorted({r['case'] for r in stress},key=case_key);xx=np.arange(len(cs))
        for off,profile,color,label in [(-.19,'one_dock_vehicle_A',TEAL,'Add vehicle at A'),(.19,'one_dock_dock_A',ORANGE,'Add dock at A')]:
            vals=[float(next(r['gain_pct'] for r in stress if r['case']==c and r['preference']==pref and r['profile']==profile)) for c in cs]
            ax.bar(xx+off,vals,width=.35,color=color,label=label)
        ax.set_xticks(xx,cs);ax.axhline(0,color=NAVY,lw=.8);ax.set_title('Equal priority' if pref=='equal' else 'Lateness priority');ax.grid(axis='y',alpha=.15);ax.set_axisbelow(True)
    axes[0].set_ylabel('Objective reduction versus one-dock baseline (%)');axes[1].legend(frameon=False)
    fig.supxlabel('Counterfactual stress profile: one dock at every facility. These are resource treatments, not new demand streams.',fontsize=9)
    finish(fig,'04_dock_stress')
    fig,axes=plt.subplots(1,2,figsize=(10.8,4.2),layout='constrained')
    for ax,name,dimension,title in [(axes[0],'budget_sensitivity_effects','budget','Search allowance'),(axes[1],'scale_sensitivity_effects','lref','Assumed lateness scale')]:
        rows=read(name)
        for c,color in zip(sorted({r['case'] for r in rows},key=case_key),[TEAL,ORANGE]):
            g=sorted([r for r in rows if r['case']==c],key=lambda r:float(r[dimension]))
            ax.plot([float(r[dimension]) for r in g],[float(r['vehicle_A_gain_pct']) for r in g],marker='o',color=color,label=c)
        ax.set_title(title);ax.set_xticks(sorted({float(r[dimension]) for r in rows}));ax.axhline(0,color=NAVY,lw=.8);ax.grid(alpha=.15);ax.legend(frameon=False)
        ax.set_xlabel('Forecasts per decision' if dimension=='budget' else 'Lateness reference (minutes)')
    axes[0].set_ylabel('Vehicle A improvement versus current resources (%)')
    fig.supxlabel('Best of reversal and three adaptive seeds, equal priority. Each comparison uses a common scale and allowance.',fontsize=9)
    finish(fig,'05_sensitivity')
    print(json.dumps({'figures':len(list(F.glob('*.pdf'))),'folder':str(F)}))

if __name__=='__main__':main()
