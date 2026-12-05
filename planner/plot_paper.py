from pathlib import Path
import csv,json
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
S=Path(__file__).resolve().parent/'paper_study';A=S/'analysis'
def read(p):
    with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def save(fig,name):
    for ext in ['pdf','png']:fig.savefig(A/(name+'.'+ext),dpi=180,bbox_inches='tight')
    plt.close(fig)
def main():
    plt.rcParams.update({'font.size':9,'axes.spines.top':False,'axes.spines.right':False,'pdf.fonttype':42})
    rows=read(A/'all_120_runs.csv');picks=read(A/'selected_plans.csv')
    methods=['conventional','same_pickup','standard','relocate_swap','uniform','adaptive']
    names=['Conventional','Same-pickup','Reversal','Relocation/\nswap','Uniform\nLNS','Adaptive\nLNS']
    colors=['#97a6b3','#7c9aab','#42657f','#bc8b3b','#75979a','#00898c']
    current=[r for r in rows if r['resource']=='current' and r['preference']=='equal']
    fig,axes=plt.subplots(1,3,figsize=(9.3,3.1),layout='constrained')
    for ax,key,title in zip(axes,['Total_distance_km','Mean_fulfilment_minutes','Mean_lateness_minutes'],['Distance (km)','Mean fulfilment (min)','Mean lateness (min)']):
        for i,m in enumerate(methods):
            family=[r for r in current if r['method']==m];chosen=min(family,key=lambda r:float(r['Objective_score']))
            ax.bar(i,float(chosen[key]),color=colors[i],alpha=.9)
            if len(family)>1:ax.scatter(np.full(len(family),i),[float(r[key]) for r in family],color='#23384b',s=13,zorder=3)
        ax.set_xticks(range(6),names,rotation=45,ha='right',fontsize=7);ax.set_title(title)
        ax.grid(axis='y',alpha=.2);ax.set_axisbelow(True);ax.set_ylim(bottom=0)
    fig.suptitle('Current operation · equal coefficients\nBars: lowest-score run in each family; dots: all three LNS seeds',fontsize=10)
    save(fig,'unified_current_physical')
    current=[r for r in rows if r['resource']=='current'];prefs=['equal','distance','fulfilment','lateness']
    first=[r for r in current if r['preference']=='equal'];values=[]
    for r in first:
        vals=[]
        for pref in prefs:
            ref=next(float(x['Objective_score']) for x in current if x['method']=='conventional' and x['preference']==pref)
            x=next(x for x in current if x['method']==r['method'] and x['seed']==r['seed'] and x['preference']==pref)
            vals.append(100*(ref-float(x['Objective_score']))/ref)
        values.append(vals)
    fig,ax=plt.subplots(figsize=(7.3,4.3),layout='constrained')
    arr=np.array(values);im=ax.imshow(arr,cmap='Blues',vmin=0,vmax=max(30,arr.max()),aspect='auto')
    ax.set_xticks(range(4),['Equal','Distance','Fulfilment','Lateness'])
    labels=[r['Method'].replace('Matched reversal','Reversal').replace(' LNS seed ',' LNS (')+(')' if r['method'] in ['uniform','adaptive'] else '') for r in first]
    ax.set_yticks(range(len(labels)),labels)
    for i in range(len(first)):
        for j in range(4):ax.text(j,i,f'{arr[i,j]:.2f}',ha='center',va='center',color='white' if arr[i,j]>arr.max()*.6 else '#173448',fontsize=8)
    fig.colorbar(im,ax=ax,label='Score reduction versus conventional (%)',shrink=.85)
    save(fig,'unified_score_heatmap')
    fig,axes=plt.subplots(1,4,figsize=(9.2,3.1),layout='constrained')
    ab={'conventional':'C','same_pickup':'SP','standard':'R','relocate_swap':'RS','uniform':'U','adaptive':'A'}
    for ax,pref in zip(axes,prefs):
        selected=[next(r for r in picks if r['resource']==res and r['preference']==pref) for res in ['current','Site71','Site04']]
        y=[float(r['Objective_score']) for r in selected]
        ax.plot(range(3),y,'o-',color='#00898c')
        for i,r in enumerate(selected):ax.annotate(ab[r['method']]+('('+str(int(float(r['seed'])))+')' if r['method'] in ['uniform','adaptive'] else ''),(i,y[i]),xytext=(0,8),textcoords='offset points',ha='center',fontsize=7)
        ax.set_xticks(range(3),['Current','Site71','Site04'],rotation=30);ax.set_title(pref.capitalize())
        ax.set_ylim(min(y)*.97,max(y)*1.055);ax.grid(axis='y',alpha=.2)
    axes[0].set_ylabel('Selected objective J')
    fig.supxlabel('R: reversal · RS: relocation/swap · U: uniform LNS · A: adaptive LNS (seed)',fontsize=8)
    save(fig,'unified_proposal_comparison')
    pick=next(r for r in picks if r['resource']=='current' and r['preference']=='equal')
    raw=S/Path(pick['raw_directory'].replace('\\','/'));journeys=json.loads((raw/'journeys.json').read_text())
    schedule=read(raw/'schedule.csv');vehicles=sorted({j['Vehicle_ID'] for j in journeys.values()})
    fig,ax=plt.subplots(figsize=(9.2,3.0),layout='constrained')
    for jid,j in journeys.items():
        v=vehicles.index(j['Vehicle_ID']);start=float(j['Dispatch_minutes'])
        end=max(float(r['Dock_free_minutes']) for r in schedule if r['Journey_ID']==jid)
        ax.barh(v,end-start,left=start,height=.63,color=plt.cm.tab10(v),edgecolor='white',linewidth=.4)
        if end-start>28:ax.text((start+end)/2,v,jid.split('_')[-1],va='center',ha='center',fontsize=6,color='white')
    ax.set_yticks(range(len(vehicles)),vehicles);ax.set_xlabel('Minutes from the data time origin');ax.set_ylabel('Vehicle')
    ax.grid(axis='x',alpha=.2);ax.set_axisbelow(True)
    ax.set_title('Selected current-fleet plan · equal coefficients · '+pick['Method'])
    save(fig,'unified_vehicle_schedule')
if __name__=='__main__':main()
