"""Render verified CSV results only; never import or execute the planner."""
from pathlib import Path
import csv
import json
import platform
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

REV=Path(__file__).resolve().parents[1]
DATA=REV/'data/budget_experiment'
BUDGETS=[10,30,60,120]
PREFS=['equal','distance','fulfilment','lateness']
SEEDS=[11,29,47]

def rows(path):
    with path.open(encoding='utf-8-sig',newline='') as f:
        result=list(csv.DictReader(f))
    for r in result:
        for k in list(r):
            if k not in {'run_id','preference','method','Feasible'} and r[k]!='':
                r[k]=float(r[k])
    return result

if __name__=='__main__':
    evidence=json.loads((REV/'audit/phase4/evidence.json').read_text())
    assert evidence['all_60_saved_plans_revalidated_with_frozen_source']
    records=rows(DATA/'all_fresh_runs.csv');summaries=rows(DATA/'budget_summary.csv')
    assert len(records)==60 and len(summaries)==16
    plt.rcParams.update({'font.size':9,'axes.titlesize':11,'axes.labelsize':9,
                         'pdf.fonttype':42,'ps.fonttype':42})
    FIG=REV/'figures';FIG.mkdir(exist_ok=True)
    fig,axes=plt.subplots(2,2,figsize=(8,5.8),layout='constrained')
    for ax,pref in zip(axes.flat,PREFS):
        group=[r for r in records if r['preference']==pref and r['method']=='adaptive']
        for seed,color in zip(SEEDS,['#007f82','#d17b22','#6d61a2']):
            vals=[next(r for r in group if r['seed']==seed and r['adaptive_iterations']==b)['Objective_score'] for b in BUDGETS]
            ax.plot(BUDGETS,vals,'o-',color=color,lw=1,alpha=.7,markersize=3,label=f'Seed {seed}')
        means=[next(r for r in summaries if r['preference']==pref and r['adaptive_iterations']==b)['mean_J'] for b in BUDGETS]
        ax.plot(BUDGETS,means,'s-',color='#132e42',lw=2,markersize=4,label='Seed mean')
        std=next(r for r in records if r['preference']==pref and r['method']=='standard')['Objective_score']
        ax.axhline(std,color='#9b2424',ls='--',lw=1,label='Fresh reversal')
        ax.set(title=pref.capitalize(),xlabel='Iterations per multi-job decision',ylabel='Completed-operation J')
        ax.set_xticks(BUDGETS);ax.grid(alpha=.2)
    handles,labels=axes.flat[0].get_legend_handles_labels()
    fig.legend(handles,labels,loc='outside lower center',ncol=5,fontsize=8)
    fig.savefig(FIG/'budget_sensitivity.pdf');fig.savefig(FIG/'budget_sensitivity.png',dpi=180)
    plt.close(fig)
    lines=[r'\begin{table}[H]',r'\centering\small',
           r'\caption{Fresh adaptive budget comparison: three seeds per setting. Runtime includes forecast counting and validation in the new environment.}\label{tab:budget-experiment}',
           r'\begin{tabular}{@{}lrrrrr@{}}\toprule',
           r'Preference & Iterations & Mean $J$ & Min--max $J$ & Mean seconds & Mean rollouts \\',r'\midrule']
    for r in summaries:
        lines.append(f"{r['preference'].capitalize()} & {int(r['adaptive_iterations'])} & {r['mean_J']:.6f} & {r['min_J']:.6f}--{r['max_J']:.6f} & {r['mean_runtime_seconds']:.1f} & {r['mean_rollout_calls']:.0f}"+r' \\')
    lines += [r'\bottomrule\end{tabular}',r'\end{table}']
    (REV/'tables/budget_experiment_summary.tex').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    compact=[r'\begin{table}[H]',r'\centering\fontsize{8.5}{10}\selectfont',
             r'\setlength{\tabcolsep}{3pt}',
             r'\caption{Mean adaptive score over three seeds at each iteration limit. Bold marks the lowest mean within a row; lower is better.}\label{tab:budget-main}',
             r'\begin{tabular}{@{}lrrrr@{}}\toprule',r'Preference & 10 & 30 & 60 & 120 \\',r'\midrule']
    for pref in PREFS:
        values=[next(r for r in summaries if r['preference']==pref and r['adaptive_iterations']==b)['mean_J'] for b in BUDGETS]
        cells=[r'\textbf{'+f'{v:.6f}'+'}' if abs(v-min(values))<1e-12 else f'{v:.6f}' for v in values]
        compact.append(pref.capitalize()+' & '+' & '.join(cells)+r' \\')
    compact += [r'\bottomrule\end{tabular}',r'\end{table}']
    (REV/'tables/budget_main_summary.tex').write_text('\n'.join(compact)+'\n',encoding='utf-8')
    (REV/'audit/phase4/plot_environment.json').write_text(json.dumps({'python':platform.python_version(),
        'matplotlib':matplotlib.__version__,'role':'Post-processing verified CSVs only; solver environment unchanged'},indent=2),encoding='utf-8')
    print('Rendered budget_sensitivity.pdf/png and supplementary table from verified CSVs.')
