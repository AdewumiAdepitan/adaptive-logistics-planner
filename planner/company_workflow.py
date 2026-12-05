"""Baseline-first company workflow with native folder and proposal dialogs."""
from pathlib import Path
from copy import deepcopy
import importlib.util
import math
import json
import hashlib
import shutil
from datetime import datetime
import pandas as pd

ROOT=Path(__file__).resolve().parent
_spec=importlib.util.spec_from_file_location('_company_planner',ROOT/'planner.py')
planner=importlib.util.module_from_spec(_spec);_spec.loader.exec_module(planner)
PREFERENCE_LABELS={'equal':'Equal importance','distance':'Distance focused',
                   'fulfilment':'Fulfilment focused','lateness':'Lateness focused'}


def choose_objective_preference():
    import tkinter as tk
    from tkinter import ttk
    labels={**{label:key for key,label in PREFERENCE_LABELS.items()},
            'Compare all four (40 baseline executions)':'all'}
    window=tk.Tk();window.title('Choose your objective preference')
    window.geometry('570x270');window.resizable(False,False);window.attributes('-topmost',True)
    body=ttk.Frame(window,padding=18);body.pack(fill='both',expand=True)
    ttk.Label(body,text='Which priorities would you like to compare?',font=('Segoe UI',11,'bold')).pack(anchor='w')
    selection=tk.StringVar(value='Compare all four (40 baseline executions)')
    ttk.Combobox(body,textvariable=selection,values=list(labels),state='readonly',width=62).pack(fill='x',pady=14)
    ttk.Label(body,text='Equal: 1/3 each. Focused: 0.6 for that measure, 0.2 for the others.\n'
        'Order: distance, fulfilment time, lateness.\n\n'
        'One preference runs ten baseline executions; all four run 40.\n'
        'All methods keep the same eight-hour driver policy.').pack(anchor='w')
    result={'value':None}
    def submit():result['value']=labels[selection.get()];window.destroy()
    ttk.Button(body,text='Continue',command=submit).pack(anchor='e',pady=10)
    window.mainloop()
    if result['value'] is None:raise ValueError('No objective preference selected; rerun the setup cell.')
    return result['value']


def preview_company(config):
    cfg=deepcopy(config)
    cfg.setdefault('search_variant','matched_v2')
    cfg.setdefault('forecast_allowance',64)
    if cfg.get('objective_preference')!='all':return planner.preview(cfg)
    cfg['objective_preference']='equal'
    result=planner.preview(cfg)
    result['executions']*=4
    result['weights']={PREFERENCE_LABELS[key]:weights for key,weights in planner.PRIORITIES.items()}
    result['preference']='Compare all four'
    return result


def _save_group(runs,folder,phase,proposal=None):
    fresh=[];retained=[];winners=[]
    for key,run in runs.items():
        label=PREFERENCE_LABELS[key]
        for target,source in [(fresh,run['fresh']),(retained,run['retained'])]:
            table=source.copy();table.insert(0,'Preference',label);target.append(table)
        table=run['retained'];best=run['best_found'];minimum=table.Objective_score.min()
        tied=table.loc[table.Objective_score.sub(minimum).abs()<1e-9]
        winners.append({'Preference':label,'Best_objective':minimum,'Tied_methods':'; '.join(tied.Method),
            'Representative_method':best['Method'],'Selected_plan':best['Selected_plan'],
            'Total_distance_km':best['Total_distance_km'],'Mean_fulfilment_minutes':best['Mean_fulfilment_minutes'],
            'Mean_lateness_minutes':best['Mean_lateness_minutes'],'Late_orders':best['Late_orders'],
            'Distinct_drivers':best['Distinct_drivers'],
            'Schedule_folder':str((run['folder']/best['Selected_execution_folder']).relative_to(folder))})
    first=next(iter(runs.values()))
    for name in ['site_catalog.csv','resource_changes.csv']:
        shutil.copy2(first['folder']/name,folder/name)
    if not (folder/'inputs').exists():shutil.copytree(first['folder']/'inputs',folder/'inputs')
    cfg=deepcopy(first['config']);cfg['objective_preference']='all'
    request={**cfg,'data_directory':'inputs','comparison_type':'all_preferences','phase':phase}
    if proposal is not None:
        request['proposal']={key:cfg[key] for key in ['extra_docks','extra_vehicles','new_vehicle_available_minutes']}
    (folder/'request.json').write_text(json.dumps(request,indent=2),encoding='utf-8')
    fresh=pd.concat(fresh,ignore_index=True);retained=pd.concat(retained,ignore_index=True)
    winners=pd.DataFrame(winners)
    fresh.to_csv(folder/'fresh_results.csv',index=False)
    retained.to_csv(folder/'retained_results.csv',index=False)
    winners.to_csv(folder/'best_by_preference.csv',index=False)
    manifest={'completed':True,'comparison_type':'all_preferences','phase':phase,
        'preferences':list(runs),'normalization_scales':first['config']['normalization_scales'],
        'child_runs':{key:str(run['folder'].relative_to(folder)) for key,run in runs.items()},
        'new_routing_executions':sum(run['manifest']['new_routing_executions'] for run in runs.values()),
        'reused_baseline_executions':sum(run['manifest']['reused_baseline_executions'] for run in runs.values()),
        'calibration_executions':sum(bool(run['manifest']['calibration']) for run in runs.values())}
    (folder/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    (folder/'interpretation.txt').write_text('Compare objective scores only WITHIN each preference. '
        'There is no overall winner obtained by comparing J across weight settings. '
        'All preferences share one company-data snapshot and fixed scales. '
        'Each upgrade reuses the matching preference baseline. '
        'Fresh and retained plans remain separate. Child folders contain full schedules and logs.\n',encoding='utf-8')
    return {'comparison_type':'all_preferences','folder':folder,'runs':runs,'fresh':fresh,
            'retained':retained,'best_by_preference':winners,'config':cfg,'manifest':manifest}


def _run_all_preferences(data_directory,dispatch_policy,seeds,scales,output,progress):
    folder=Path(output).resolve() if output else ROOT/'runs'/datetime.now().strftime('g_%H%M%S_%f')
    folder.mkdir(parents=True,exist_ok=False)
    # Snapshot input bytes once, so an edited company file cannot give later
    # preferences a different dataset during this comparison.
    api,_=planner._api(dispatch_policy);api.load_dataset(data_directory)
    (folder/'inputs').mkdir()
    for name in api.FILES:shutil.copy2(Path(data_directory)/name,folder/'inputs'/name)
    hashes={name:hashlib.sha256((folder/'inputs'/name).read_bytes()).hexdigest() for name in api.FILES}
    runs={}
    (folder/'manifest.json').write_text(json.dumps({'completed':False,'comparison_type':'all_preferences'}))
    for key,short in [('equal','e'),('distance','d'),('fulfilment','f'),('lateness','l')]:
        progress('\nPreference: '+PREFERENCE_LABELS[key])
        for name,digest in hashes.items():
            if hashlib.sha256((folder/'inputs'/name).read_bytes()).hexdigest()!=digest:raise RuntimeError('Shared data snapshot changed')
        runs[key]=run_company_baseline(folder/'inputs',key,dispatch_policy,seeds,scales,
                                       output=folder/short,progress=progress)
        if scales is None:scales=runs[key]['config']['normalization_scales']
    return _save_group(runs,folder,'baseline')


def choose_company_data(initial_directory=None):
    """Select an existing folder; cancellation never selects example data silently."""
    import tkinter as tk
    from tkinter import filedialog
    root=tk.Tk();root.withdraw();root.attributes('-topmost',True)
    try:
        selected=filedialog.askdirectory(parent=root,title='Select folder containing your six company CSV files',
            initialdir=str(initial_directory or ROOT),mustexist=True)
    finally:root.destroy()
    if not selected:raise ValueError('No data folder selected. Run this cell again to choose one.')
    directory=Path(selected).resolve()
    missing=[name for name in ['factories.csv','orders.csv','items.csv','travel.csv','vehicles.csv','initial_vehicle_states.csv']
             if not (directory/name).is_file()]
    if missing:raise ValueError('Selected folder is missing: '+', '.join(missing)+'. See csv_templates and DATA_FORMAT.md.')
    return directory


def run_company_baseline(data_directory,objective_preference='equal',dispatch_policy='optional_waiting',
                         adaptive_seeds=(11,29,47),normalization_scales=None,output=None,progress=print):
    if objective_preference=='all':
        return _run_all_preferences(data_directory,dispatch_policy,adaptive_seeds,normalization_scales,output,progress)
    return planner.run_plan({'scenario_name':'Company current-operation comparison',
        'data_directory':str(data_directory),'method':'all','dispatch_policy':dispatch_policy,
        'objective_preference':objective_preference,'adaptive_seeds':list(adaptive_seeds),
        'search_variant':'matched_v2','forecast_allowance':64,
        'normalization_scales':normalization_scales,'extra_docks':{},'extra_vehicles':{}},
        output=output,progress=progress)


def _require_baseline(baseline):
    if not baseline or not baseline['manifest']['completed']:
        raise ValueError('Complete the current-operation comparison first.')
    if baseline.get('comparison_type')=='all_preferences':
        if baseline['manifest']['phase']!='baseline':raise ValueError('Use the original baseline comparison.')
        for run in baseline['runs'].values():_require_baseline(run)
        return
    if baseline['config']['extra_docks'] or baseline['config']['extra_vehicles']:
        raise ValueError('Use the original current-operation comparison, not an upgraded run.')
    if set(baseline['fresh'].Scenario)!={'Before'}:raise ValueError('Expected a baseline-only comparison.')


def ask_about_infrastructure(baseline):
    _require_baseline(baseline)
    import tkinter as tk
    from tkinter import messagebox
    root=tk.Tk();root.withdraw();root.attributes('-topmost',True)
    try:
        return bool(messagebox.askyesno('Optional infrastructure evaluation',
            'Your current-operation results are saved.\n\n'
            'Would you like to test extra docks or vehicles at existing sites?\n\n'
            'Yes: enter the additions you are considering.\n'
            'No: keep the best feasible current-operation plan found.\n\n'
            'No prices or budget are needed. Improvement is not guaranteed.',
            parent=root,default='no'))
    finally:root.destroy()


def collect_infrastructure_proposal(baseline):
    """Collect exactly the requested quantities. Return None on cancellation."""
    _require_baseline(baseline)
    import tkinter as tk
    from tkinter import ttk,messagebox
    cfg=baseline['config']
    sites=planner.site_catalog(baseline['folder']/'inputs')
    labels={f'{row.Site_label} | {row.Factory_ID} | {row.Current_docks} existing docks':row.Factory_ID
            for row in sites.itertuples()}
    window=tk.Tk();window.title('Your proposed infrastructure additions')
    window.geometry('950x480');window.minsize(850,430)
    window.attributes('-topmost',True)
    body=ttk.Frame(window,padding=16);body.pack(fill='both',expand=True)
    ttk.Label(body,text='Enter only the resources your organisation wants to consider.',font=('Segoe UI',11,'bold')).pack(anchor='w')
    ttk.Label(body,text='Existing-site additions only. Vehicle capacity and the eight-hour driver policy stay fixed.').pack(anchor='w',pady=(4,12))
    controls=ttk.Frame(body);controls.pack(fill='x')
    ttk.Label(controls,text='Site').grid(row=0,column=0,sticky='w')
    site=tk.StringVar(value=next(iter(labels)))
    ttk.Combobox(controls,textvariable=site,values=list(labels),state='readonly',width=74).grid(row=1,column=0,sticky='ew',padx=(0,12))
    docks=tk.StringVar(value='0');vehicles=tk.StringVar(value='0')
    for column,title,value in [(1,'Extra docks',docks),(2,'Extra vehicles',vehicles)]:
        ttk.Label(controls,text=title).grid(row=0,column=column,sticky='w')
        ttk.Spinbox(controls,from_=0,to=1000,textvariable=value,width=10).grid(row=1,column=column,padx=(0,12))
    controls.columnconfigure(0,weight=1)
    proposals={};result={'value':None}
    table=ttk.Treeview(body,columns=('site','docks','vehicles'),show='headings',height=7)
    for name,label,width in [('site','Factory ID',500),('docks','Extra docks',120),('vehicles','Extra vehicles',120)]:
        table.heading(name,text=label);table.column(name,width=width)
    table.pack(fill='both',expand=True,pady=12)
    def refresh():
        for item in table.get_children():table.delete(item)
        for fid,counts in proposals.items():table.insert('', 'end',iid=fid,values=(fid,counts[0],counts[1]))
    def add():
        try:
            d=int(docks.get());v=int(vehicles.get())
            if d<0 or v<0 or d+v==0:raise ValueError()
            fid=labels[site.get()]
        except (ValueError,KeyError):
            messagebox.showerror('Check quantities','Choose a site and enter nonnegative whole numbers, with at least one addition.',parent=window);return
        previous=proposals.get(fid,[0,0]);proposals[fid]=[previous[0]+d,previous[1]+v]
        refresh();docks.set('0');vehicles.set('0')
    def remove():
        for fid in table.selection():proposals.pop(fid,None)
        refresh()
    actions=ttk.Frame(body);actions.pack(fill='x')
    ttk.Button(actions,text='Add these quantities',command=add).pack(side='left')
    ttk.Button(actions,text='Remove selected site',command=remove).pack(side='left',padx=8)
    availability=tk.StringVar(value='0')
    ttk.Label(actions,text='New vehicles available at minute:').pack(side='left',padx=(20,4))
    ttk.Entry(actions,textvariable=availability,width=10).pack(side='left')
    ttk.Label(body,text='Driver needs are recalculated. Physical site expansion and prepositioned relief drivers are assumed.').pack(anchor='w',pady=12)
    def submit():
        if not proposals:
            messagebox.showerror('No additions entered','Add at least one proposed dock or vehicle, or cancel.',parent=window);return
        try:
            available=float(availability.get())
            if not math.isfinite(available) or available<0:raise ValueError()
        except ValueError:
            messagebox.showerror('Check availability','Use finite nonnegative minutes from the start of your data horizon.',parent=window);return
        result['value']={'extra_docks':{fid:q[0] for fid,q in proposals.items() if q[0]},
                         'extra_vehicles':{fid:q[1] for fid,q in proposals.items() if q[1]},
                         'new_vehicle_available_minutes':available}
        window.destroy()
    footer=ttk.Frame(body);footer.pack(fill='x')
    ttk.Button(footer,text='Keep baseline / cancel',command=window.destroy).pack(side='right')
    ttk.Button(footer,text='Evaluate these additions',command=submit).pack(side='right',padx=10)
    window.protocol('WM_DELETE_WINDOW',window.destroy)
    window.mainloop()
    return result['value']


def evaluate_infrastructure(baseline,proposal,output=None,progress=print):
    _require_baseline(baseline)
    if not isinstance(proposal,dict):raise ValueError('Enter a proposal dictionary.')
    allowed={'extra_docks','extra_vehicles','new_vehicle_available_minutes'}
    if set(proposal)-allowed:raise ValueError('Infrastructure inputs are quantities, sites and availability only.')
    if not proposal.get('extra_docks') and not proposal.get('extra_vehicles'):
        raise ValueError('No additions entered; keep the saved baseline.')
    if baseline.get('comparison_type')=='all_preferences':
        folder=Path(output).resolve() if output else ROOT/'runs'/datetime.now().strftime('g_%H%M%S_%f')
        folder.mkdir(parents=True,exist_ok=False)
        (folder/'manifest.json').write_text(json.dumps({'completed':False,'comparison_type':'all_preferences'}))
        runs={}
        for key,short in [('equal','e'),('distance','d'),('fulfilment','f'),('lateness','l')]:
            progress('\nInfrastructure comparison: '+PREFERENCE_LABELS[key])
            runs[key]=evaluate_infrastructure(baseline['runs'][key],proposal,output=folder/short,progress=progress)
        return _save_group(runs,folder,'infrastructure',proposal)
    config=deepcopy(baseline['config'])
    config.update(proposal)
    config['scenario_name']='Company proposed infrastructure comparison'
    config['data_directory']=str(baseline['folder']/'inputs')
    return planner.run_plan(config,output=output,progress=progress,reuse_baseline=baseline)


def show_results(run):
    from IPython.display import display
    columns=['Scenario','Method','Total_distance_km','Mean_fulfilment_minutes','Mean_lateness_minutes',
             'Late_orders','Objective_score','Distinct_drivers','Driver_shifts']
    if run.get('comparison_type')=='all_preferences':
        print('Actual results by preference; compare J only within one preference:')
        with pd.option_context('display.max_rows',None):display(run['fresh'][['Preference']+columns].round(6))
        print('Best feasible plans found within each preference:')
        display(run['best_by_preference'].round(6))
        print('Saved in:',run['folder'])
        return
    print('Actual execution results:')
    display(run['fresh'][columns].round(6))
    best=run['best_found']
    print(f"Best feasible plan found among these runs: {best['Method']} | J={best['Objective_score']:.6f}")
    print('Selected plan:',best['Selected_plan'])
    print('Complete saved schedule:',run['folder']/best['Selected_execution_folder'])
    print('Saved inputs and all results:',run['folder'])


def plot_results(run,show=True):
    if run.get('comparison_type')=='all_preferences':
        paths={}
        for key,child in run['runs'].items():
            print(PREFERENCE_LABELS[key])
            paths[key]=planner.plot_results(child,show=show)
        return paths
    return planner.plot_results(run,show=show)


def run_saved_request(path,output=None,progress=print):
    path=Path(path).resolve();request=json.loads(path.read_text(encoding='utf-8'))
    if request.get('comparison_type')!='all_preferences':return planner.run_saved_request(path,output)
    directory=Path(request['data_directory'])
    if not directory.is_absolute():directory=path.parent/directory
    if request['phase']=='baseline':
        return run_company_baseline(directory,'all',request['dispatch_policy'],request['adaptive_seeds'],
                                    request['normalization_scales'],output,progress)
    # Rebuilding the original baselines is necessary when replaying without
    # the live baseline objects; original saved comparisons remain untouched.
    baseline=run_company_baseline(directory,'all',request['dispatch_policy'],request['adaptive_seeds'],
                                   request['normalization_scales'],progress=progress)
    return evaluate_infrastructure(baseline,request['proposal'],output,progress)
