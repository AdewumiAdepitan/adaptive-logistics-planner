"""Portable notebook API for quantity-based resource comparisons."""
from pathlib import Path
from copy import deepcopy
from datetime import datetime
import argparse
import hashlib
import importlib.util
import json
import math
import platform
import shutil
import time
import pandas as pd

ROOT=Path(__file__).resolve().parent
VERSION='2.0.0-six-method-matched'
PRIORITIES={'equal':[1/3,1/3,1/3],'distance':[.6,.2,.2],
            'fulfilment':[.2,.6,.2],'lateness':[.2,.2,.6]}


def _module(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


def _api(policy):
    api=_module('_portable_routing',ROOT/'routing_engine.py')
    legacy=api.make_engine
    dispatch=_module('_portable_dispatch',ROOT/('dispatch_v4.py' if policy=='optional_waiting' else 'dispatch_v3.py'))
    api.make_engine=lambda *a,**k:dispatch.build_engine(legacy,*a,**k)
    return api,dispatch.MODEL_VERSION


def _integer(value,name,minimum=0):
    if isinstance(value,bool) or not isinstance(value,int) or value<minimum:
        raise ValueError(f'{name} must be a whole number >= {minimum}')
    return value


def site_catalog(data_directory=None):
    api,_=_api('non_idling')
    data=api.load_dataset(Path(data_directory) if data_directory else ROOT/'data')
    return _sites(api,data)


def _sites(api,data):
    rows=api.site_catalog(data)
    present={r['factory_id'] for r in rows}
    lookup=data['factories.csv'].set_index('factory_id')
    for site in data['initial_vehicle_states.csv'].Initial_factory_ID:
        if site not in present:
            rows.append({'label':f'Site {len(rows)+1:02d}','factory_id':site,
                         'order_endpoints':0,'docks':int(lookup.loc[site,'port_num'])})
            present.add(site)
    for site in data['factories.csv'].factory_id:
        if site not in present:
            rows.append({'label':f'Site {len(rows)+1:02d}','factory_id':site,
                         'order_endpoints':0,'docks':int(lookup.loc[site,'port_num'])})
            present.add(site)
    result=pd.DataFrame(rows)
    result.insert(0,'Site_number',range(1,len(result)+1))
    return result.rename(columns={'label':'Site_label','factory_id':'Factory_ID',
                                  'order_endpoints':'Order_endpoints','docks':'Current_docks'})


def prepare(config=None):
    """Validate all user inputs without starting optimization or writing files."""
    config=dict(config or {})
    defaults={'scenario_name':'My resource proposal','data_directory':str(ROOT/'data'),
              'method':'both','dispatch_policy':'optional_waiting','objective_preference':'equal',
              'extra_docks':{},'extra_vehicles':{},'new_vehicle_available_minutes':0,
              'adaptive_seeds':[11,29,47],'normalization_scales':None,
              'search':{'standard_passes':50,'adaptive_iterations':30},
              'search_variant':'historical','forecast_allowance':64}
    unknown=set(config)-set(defaults)
    if unknown:raise ValueError(f'Unknown input fields: {sorted(unknown)}')
    cfg={**defaults,**deepcopy(config)}
    if cfg['method'] not in {'conventional','same_pickup','standard','adaptive','both','all','relocate_swap','uniform'}:
        raise ValueError('Unknown method')
    if cfg['search_variant'] not in {'historical','matched_v2'}:raise ValueError('Unknown search variant')
    _integer(cfg['forecast_allowance'],'Forecast allowance',8)
    if cfg['search_variant']=='matched_v2' and cfg['dispatch_policy']!='optional_waiting':
        raise ValueError('Matched search requires optional_waiting')
    if cfg['method'] in {'relocate_swap','uniform'} and cfg['search_variant']!='matched_v2':
        raise ValueError('Relocation/swap and uniform LNS require matched_v2')
    if cfg['dispatch_policy'] not in {'non_idling','optional_waiting'}:raise ValueError('Policy: non_idling or optional_waiting')
    if cfg['objective_preference'] not in PRIORITIES:raise ValueError('Preference: equal, distance, fulfilment or lateness')
    cfg['scenario_name']=str(cfg['scenario_name']).strip()
    if not cfg['scenario_name']:raise ValueError('Give the scenario a name')
    seeds=cfg['adaptive_seeds']
    if not isinstance(seeds,(list,tuple)) or not seeds:raise ValueError('Provide at least one adaptive seed')
    for s in seeds:_integer(s,'Adaptive seed')
    if len(seeds)!=len(set(seeds)):raise ValueError('Adaptive seeds must be distinct')
    cfg['adaptive_seeds']=list(seeds)
    search=cfg['search']
    if not isinstance(search,dict) or set(search)!={'standard_passes','adaptive_iterations'}:
        raise ValueError('Search requires standard_passes and adaptive_iterations')
    _integer(search['standard_passes'],'Standard passes',1)
    _integer(search['adaptive_iterations'],'Adaptive iterations')
    if cfg['search_variant']=='matched_v2' and search['standard_passes']!=50:
        raise ValueError('Matched deterministic search uses a maximum of 50 passes')
    available=cfg['new_vehicle_available_minutes']
    if isinstance(available,bool) or not isinstance(available,(int,float)) or not math.isfinite(available) or available<0:
        raise ValueError('New-vehicle availability must be finite nonnegative minutes')
    settings=json.loads((ROOT/'model_settings.json').read_text(encoding='utf-8'))
    # These are implemented policy constants, not editable scheduling inputs.
    for key,value in {'shift_elapsed_limit_minutes':480,'maximum_duty_block_minutes':240,
                      'minimum_break_minutes':30,'takeover_pretrip_minutes':10,
                      'minimum_rest_between_reused_shifts_minutes':600}.items():
        if settings['driver_policy'][key]!=value:raise ValueError('Model settings disagree with the fixed driver-policy engine')
    scales=cfg['normalization_scales']
    if scales is not None and (not isinstance(scales,(list,tuple)) or len(scales)!=3 or any(
        isinstance(s,bool) or not isinstance(s,(int,float)) or not math.isfinite(s) or s<=0 for s in scales)):
        raise ValueError('Provide three finite positive normalization scales')
    cfg['normalization_scales']=list(scales) if scales is not None else None
    directory=Path(cfg['data_directory']).expanduser()
    if not directory.is_absolute():directory=ROOT/directory
    cfg['data_directory']=str(directory.resolve())
    api,model_version=_api(cfg['dispatch_policy'])
    data=api.load_dataset(directory)
    catalog=_sites(api,data)
    numbered=dict(zip(catalog.Site_number,catalog.Factory_ID))
    known=set(data['factories.csv'].factory_id)
    def resolve(site):
        if isinstance(site,bool):raise ValueError('Use a site number or exact factory ID')
        if isinstance(site,int):
            if site not in numbered:raise ValueError(f'Unknown site number: {site}')
            return numbered[site]
        if isinstance(site,str):
            if site in known:return site
            if site.isdigit() and int(site) in numbered:return numbered[int(site)]
        raise ValueError(f'Unknown site: {site!r}')
    additions={}
    for field in ['extra_docks','extra_vehicles']:
        if not isinstance(cfg[field],dict):raise ValueError(f'{field}: use a dictionary such as {{1: 2}}')
        parsed={}
        for site,quantity in cfg[field].items():
            _integer(quantity,field+' quantity',1)
            fid=resolve(site)
            if fid in parsed:raise ValueError(f'{field}: site entered twice using different labels')
            parsed[fid]=quantity
        additions[field]=parsed
    changed={name:frame.copy(deep=True) for name,frame in data.items()}
    changes=[]
    for fid,quantity in additions['extra_docks'].items():
        mask=changed['factories.csv'].factory_id.eq(fid)
        before=int(changed['factories.csv'].loc[mask,'port_num'].iloc[0])
        changed['factories.csv'].loc[mask,'port_num']=before+quantity
        changes.append({'Resource':'Docks','Factory_ID':fid,'Before':before,'Added':quantity,'After':before+quantity})
    existing=set(changed['vehicles.csv'].car_num);counter=1
    for fid,quantity in additions['extra_vehicles'].items():
        for _ in range(quantity):
            while f'RESOURCE_V_{counter:03d}' in existing:counter+=1
            vid=f'RESOURCE_V_{counter:03d}';existing.add(vid);counter+=1
            row={column:None for column in changed['vehicles.csv'].columns}
            row.update({'car_num':vid,'capacity':float(data['vehicles.csv'].capacity.iloc[0]),
                        'operation_time':24,'gps_id':vid})
            changed['vehicles.csv']=pd.concat([changed['vehicles.csv'],pd.DataFrame([row])],ignore_index=True)
            changed['initial_vehicle_states.csv']=pd.concat([changed['initial_vehicle_states.csv'],pd.DataFrame([{
                'Vehicle_ID':vid,'Initial_factory_ID':fid,'Available_minutes':available}])],ignore_index=True)
            changes.append({'Resource':'Vehicle','Factory_ID':fid,'Added':1,'Vehicle_ID':vid,
                            'Available_minutes':available})
    # Save stable factory IDs; display numbers remain a convenience for entry.
    cfg.update(additions)
    return {'config':cfg,'settings':settings,'api':api,'model_version':model_version,
            'data':data,'changed':changed,'sites':catalog,
            'changes':pd.DataFrame(changes,columns=['Resource','Factory_ID','Before','Added','After','Vehicle_ID','Available_minutes'])}


def _jobs(cfg):
    jobs=[]
    if cfg['method'] in {'conventional','all'}:jobs.append(('conventional',None,'c','Conventional'))
    if cfg['method'] in {'same_pickup','all'}:jobs.append(('same_pickup',None,'p','Same-pickup consolidation'))
    if cfg['method'] in {'both','standard','all'}:jobs.append(('standard',None,'s','Standard reversal'))
    if cfg['method'] in {'both','adaptive','all'}:
        jobs += [('adaptive',seed,f'a{seed}',f'Adaptive seed {seed}') for seed in cfg['adaptive_seeds']]
    if cfg['search_variant']=='matched_v2':
        jobs=[(m,seed,tag,('Matched reversal' if m=='standard' else 'Adaptive LNS seed '+str(seed) if m=='adaptive' else label))
              for m,seed,tag,label in jobs]
        if cfg['method'] in {'relocate_swap','all'}:jobs.append(('relocate_swap',None,'rs','Relocation/swap'))
        if cfg['method'] in {'uniform','all'}:
            jobs += [('uniform',seed,f'u{seed}',f'Uniform LNS seed {seed}') for seed in cfg['adaptive_seeds']]
    return jobs


def execute_method(api,tables,weights,cfg,method,seed):
    if cfg['search_variant']=='matched_v2' and method not in {'conventional','same_pickup'}:
        matched=_module('_matched_search',ROOT/'matched_search.py')
        mapped={'standard':'reversal','relocate_swap':'relocate_swap','uniform':'lns_uniform','adaptive':'lns_adaptive'}[method]
        return matched.run_search(tables,weights,cfg['normalization_scales'],mapped,
                                  seed or 0,cfg['forecast_allowance'],cfg['search']['adaptive_iterations'])
    return api.optimize(tables,weights,cfg['normalization_scales'],method=method,
                        seeds=[11] if seed is None else [seed],search=cfg['search'])[0]


def preview(config):
    p=prepare(config)
    cfg=p['config'];methods=len(_jobs(cfg))
    return {'scenario':cfg['scenario_name'],'policy':cfg['dispatch_policy'],'method':cfg['method'],
            'weights':PRIORITIES[cfg['objective_preference']],'scales':cfg['normalization_scales'],
            'executions':methods*(2 if not p['changes'].empty else 1),
            'calibration_executions':int(cfg['normalization_scales'] is None),
            'changes':p['changes'],'sites':p['sites']}


def run_plan(config=None,output=None,progress=print,reuse_baseline=None):
    p=prepare(config);cfg=p['config'];api=p['api'];weights=PRIORITIES[cfg['objective_preference']]
    folder=Path(output).resolve() if output else ROOT/'runs'/datetime.now().strftime('r_%H%M%S_%f')
    folder.mkdir(parents=True,exist_ok=False)
    started=time.perf_counter()
    sources=[ROOT/'planner.py',ROOT/'routing_engine.py',ROOT/'model_settings.json',
             ROOT/'dispatch_v3.py',ROOT/'dispatch_v4.py',ROOT/'matched_search.py']+list((ROOT/'engine').glob('*.py'))
    if (ROOT/'company_workflow.py').exists():sources.append(ROOT/'company_workflow.py')
    hashes={str(path.relative_to(ROOT)):hashlib.sha256(path.read_bytes()).hexdigest() for path in sources}
    input_hashes={name:hashlib.sha256((Path(cfg['data_directory'])/name).read_bytes()).hexdigest() for name in api.FILES}
    if reuse_baseline is not None:
        if not reuse_baseline['manifest']['completed']:raise ValueError('Complete the baseline first')
        if reuse_baseline['manifest']['source_hashes']!=hashes:raise ValueError('Code changed; rerun the baseline first')
        for key in ['method','dispatch_policy','objective_preference','normalization_scales','adaptive_seeds','search','search_variant','forecast_allowance']:
            if cfg[key]!=reuse_baseline['config'][key]:raise ValueError('Comparison settings changed; rerun the baseline first')
        if input_hashes!=reuse_baseline['manifest']['input_snapshot_hashes']:
            raise ValueError('Upgrade must use the saved baseline input snapshot')
    for label,tables in [('inputs',p['data']),('upgraded_inputs',p['changed'])]:
        (folder/label).mkdir()
        for name,frame in tables.items():frame.to_csv(folder/label/name,index=False)
    calibration=None
    if cfg['normalization_scales'] is None:
        progress('Calibrating company-specific scales from conventional dispatch (driver rules apply).')
        reference=api.optimize(p['data'],weights,[1.,1.,240.],method='conventional')[0]
        raw=reference['result']['Metrics']
        cfg['normalization_scales']=[max(float(raw['Total_distance_km']),1.),
                                     max(float(raw['Mean_fulfilment_minutes']),1.),240.]
        calibration={'rule':'Conventional distance and mean fulfilment; floors of 1; lateness reference 240 minutes',
                     'normalization_scales':cfg['normalization_scales'],
                     'runtime_seconds':reference['runtime_seconds'],'routing_executions':1}
        (folder/'normalization_reference.json').write_text(json.dumps(calibration,indent=2),encoding='utf-8')
    request={**cfg,'data_directory':'inputs'}
    (folder/'request.json').write_text(json.dumps(request,indent=2),encoding='utf-8')
    p['sites'].to_csv(folder/'site_catalog.csv',index=False)
    p['changes'].to_csv(folder/'resource_changes.csv',index=False)
    (folder/'effective_settings.json').write_text(json.dumps({
        'weights':weights,'normalization_scales':cfg['normalization_scales'],
        'driver_policy':p['settings']['driver_policy'],'model_version':p['model_version'],
        'decision_interval_minutes':10,'dock_approach_minutes':30},indent=2),encoding='utf-8')
    manifest={'completed':False,'package_version':VERSION,'model_version':p['model_version'],
              'source_hashes':hashes,'original_input_hashes':input_hashes,'python':platform.python_version(),
              'pandas':pd.__version__,'equal_search_budgets':False,'budget_or_prices':False,
              'search_variant':cfg['search_variant'],'forecast_allowance_per_decision':cfg['forecast_allowance'],
              'calibration':calibration,
              'input_snapshot_hashes':{name:hashlib.sha256((folder/'inputs'/name).read_bytes()).hexdigest() for name in api.FILES},
              'baseline_source':str(reuse_baseline['folder']) if reuse_baseline is not None else None}
    def save_manifest():
        (folder/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    save_manifest()
    progress(f"{cfg['scenario_name']} | {cfg['dispatch_policy']} | {cfg['method']}")
    progress(f'Weights: {weights}. Baseline and additions use identical settings.')
    jobs=_jobs(cfg)
    stages=[('Before',p['data'],'b')]
    if not p['changes'].empty:stages.append(('After',p['changed'],'u'))
    outcomes={};rows=[];epoch_checks=0
    try:
        for stage,tables,short in stages:
            for method,seed,tag,label in jobs:
                progress(f'{stage}: {label}...')
                reused=reuse_baseline is not None and stage=='Before'
                run=reuse_baseline['executions'][('Before',tag)] if reused else execute_method(api,tables,weights,cfg,method,seed)
                result=run['result'];dc=result.get('Dispatch_consistency')
                if dc is not None and (not dc.Passed.all() or dc.Absolute_error.max()>1e-7 or dc.Decision_minutes.duplicated().any()):
                    raise AssertionError('Forecast/execution consistency check failed')
                api.save_execution(run,folder/tag/short)
                outcomes[(stage,tag)]=run
                rows.append({'Scenario':stage,'Method':label,'Seed':seed,**result['Metrics'],
                    'Late_orders':int(result['Order_results'].Lateness_minutes.gt(1e-8).sum()),
                    'Distinct_drivers':result['Driver_roster'].Driver_ID.nunique(),
                    'Driver_shifts':len(result['Driver_roster']),'Runtime_seconds':run['runtime_seconds'],
                    'Intentional_wait_epochs':int(dc.Intentional_wait.sum()) if dc is not None else 0,
                    'Dispatch_checks':len(dc) if dc is not None else 0,
                    'Forecast_check':'Checked' if dc is not None else 'Not applicable: direct dispatch rule',
                    'Reused_baseline_execution':reused,
                    'Execution_folder':f'{tag}/{short}'})
                epoch_checks+=len(dc) if dc is not None else 0
                pd.DataFrame(rows).to_csv(folder/'fresh_results.csv',index=False)
                progress(f"  J={result['Metrics']['Objective_score']:.6f}; late orders={rows[-1]['Late_orders']}")
        selected=[]
        validator,_=api.make_engine(p['changed'],weights,cfg['normalization_scales'],cfg['search'])
        for method,seed,tag,label in jobs:
            before=outcomes[('Before',tag)];after=outcomes.get(('After',tag),before)
            old=before['result']['Metrics']['Objective_score'];new=after['result']['Metrics']['Objective_score']
            use_new=new<old-1e-9
            run=after if use_new else before;result=run['result']
            # With optional additions left unused, original physical schedules
            # remain feasible. A non-idling fresh search is a narrower policy;
            # retaining the original must be labelled as an unused-resource option.
            validator['validate_staff_result'](result)
            api.save_execution(run,folder/tag/'k')
            selected.append({'Method':label,'Baseline_objective':old,'Fresh_after_objective':new,
                'Fresh_improvement_percent':100*(old-new)/old if old else 0.,
                'Selected_plan':('Baseline only' if p['changes'].empty else
                                 'Fresh added-resource plan' if use_new else 'Original plan; additions unused'),
                **result['Metrics'],'Late_orders':int(result['Order_results'].Lateness_minutes.gt(1e-8).sum()),
                'Distinct_drivers':result['Driver_roster'].Driver_ID.nunique(),'Driver_shifts':len(result['Driver_roster']),
                'Retained_improvement_percent':100*(old-min(old,new))/old if old else 0.,
                'Selected_execution_folder':f'{tag}/k'})
        retained=pd.DataFrame(selected)
        retained.to_csv(folder/'retained_results.csv',index=False)
        fresh=pd.DataFrame(rows)
        adaptive=fresh.loc[fresh.Method.str.startswith('Adaptive')]
        if not adaptive.empty:
            adaptive.groupby('Scenario',sort=False).agg(Runs=('Method','size'),Mean_objective=('Objective_score','mean'),
                Std_objective=('Objective_score','std'),Min_objective=('Objective_score','min'),
                Max_objective=('Objective_score','max')).to_csv(folder/'adaptive_seed_summary.csv')
        for relative,digest in hashes.items():
            if hashlib.sha256((ROOT/relative).read_bytes()).hexdigest()!=digest:raise RuntimeError('Source changed during the run')
        for name,digest in input_hashes.items():
            if hashlib.sha256((Path(cfg['data_directory'])/name).read_bytes()).hexdigest()!=digest:raise RuntimeError('Input data changed during the run')
        manifest.update({'completed':True,'routing_executions':len(rows),'dispatch_checks':epoch_checks,
                         'new_routing_executions':sum(not r['Reused_baseline_execution'] for r in rows),
                         'reused_baseline_executions':sum(r['Reused_baseline_execution'] for r in rows),
                         'elapsed_seconds':time.perf_counter()-started})
        save_manifest()
        (folder/'interpretation.txt').write_text(
            'fresh_results.csv contains actual runs; retained_results.csv contains complete measures '
            'for each selected feasible plan. Each selected plan is saved in its k folder. '
            'Retaining the original is an explicit option to leave additions unused. Under the non_idling '
            'policy this fallback is separate from the fresh dispatch search restriction.\n\n'
            'Compare scores only under identical weights, scales, data and dispatch policy. '
            'Policy non_idling corresponds to v3; optional_waiting corresponds to v4. '
            'Seeds measure search variability on this demand stream, not demand uncertainty. '
            'The algorithm gives best-found feasible schedules, not proven global optima. '
            'Runtime and search allowances differ between methods. No investment prices, '
            'wages, financial return, or globally optimal staffing are modeled. '
            'The fixed company driver policy and reserve-driver assumptions apply.\n',encoding='utf-8')
        progress(f'Completed {len(rows)} executions; {epoch_checks} dispatch checks passed.')
        progress(f'Saved in: {folder}')
        best=retained.loc[retained.Objective_score.idxmin()].to_dict()
        (folder/'best_found_plan.json').write_text(json.dumps(best,indent=2),encoding='utf-8')
        return {'folder':folder,'fresh':fresh,'retained':retained,'manifest':manifest,
                'config':cfg,'executions':outcomes,'best_found':best}
    except Exception as error:
        manifest.update({'error':str(error),'completed':False});save_manifest()
        raise


def run_saved_request(path,output=None):
    path=Path(path).resolve()
    config=json.loads(path.read_text(encoding='utf-8'))
    directory=Path(config['data_directory'])
    if not directory.is_absolute():config['data_directory']=str(path.parent/directory)
    return run_plan(config,output=output)


def plot_results(run,show=True):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    import numpy as np
    from IPython.display import display,Image
    fresh=run['fresh'];methods=fresh.Method.drop_duplicates().tolist()
    before=fresh.loc[fresh.Scenario.eq('Before')].set_index('Method').loc[methods]
    after=fresh.loc[fresh.Scenario.eq('After')].set_index('Method')
    fig,axes=plt.subplots(2,2,figsize=(12,8),layout='constrained')
    x=np.arange(len(methods));width=.36
    for ax,metric,title in zip(axes.flat,
        ['Objective_score','Total_distance_km','Mean_fulfilment_minutes','Mean_lateness_minutes'],
        ['Objective J','Distance (km)','Mean fulfilment (minutes)','Mean lateness across all orders (minutes)']):
        ax.bar(x-width/2,before[metric],width,color='#8596a8',label='Before')
        if not after.empty:ax.bar(x+width/2,after.loc[methods,metric],width,color='#299b87',label='After: fresh search')
        ax.set_xticks(x,[m.replace(' reversal','\nreversal').replace(' seed','\nseed')
                        .replace('Same-pickup consolidation','Same-pickup') for m in methods],fontsize=9)
        ax.set_title(title);ax.grid(axis='y',alpha=.15);ax.set_axisbelow(True)
        ax.set_ylim(bottom=0)
        if before[metric].max()==0 and (after.empty or after[metric].max()==0):
            ax.set_ylim(0,1)
            ax.text(.5,.5,'All orders on time' if metric=='Mean_lateness_minutes' else 'All values are zero',
                    transform=ax.transAxes,ha='center',va='center',color='#46625a')
    fig.suptitle('Actual outcomes: baseline and entered resource additions')
    handles,labels=axes.flat[0].get_legend_handles_labels()
    fig.legend(handles,labels,loc='outside lower center',ncol=2,frameon=False)
    for ext in ['png','svg','pdf']:fig.savefig(run['folder']/('performance.'+ext),dpi=180,bbox_inches='tight')
    plt.close(fig)
    if show:display(Image(filename=str(run['folder']/'performance.png')))
    return run['folder']/'performance.png'


if __name__=='__main__':
    parser=argparse.ArgumentParser(description='Run a quantity-based logistics scenario')
    parser.add_argument('--config',required=True,help='A saved request.json')
    parser.add_argument('--validate',action='store_true',help='Check data and inputs without optimizing')
    args=parser.parse_args()
    path=Path(args.config).resolve();config=json.loads(path.read_text(encoding='utf-8'))
    if not Path(config['data_directory']).is_absolute():config['data_directory']=str(path.parent/config['data_directory'])
    if args.validate:print(preview(config))
    else:run_plan(config)
