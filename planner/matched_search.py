"""Experimental bounded planners on the unchanged validated delivery simulator.

The six-method workflow uses these matched-budget variants. Historical
executions remain archived separately; changing settings changes results.
The common allowance counts every simulator rollout used for construction and
search. Execution-consistency rollouts are logged separately and cannot affect
selection. An interrupted search retains the best complete feasible plan scored.
"""
from pathlib import Path
from copy import deepcopy
import importlib.util
import itertools
import json
import math
import random
import time
import pandas as pd

HERE=Path(__file__).resolve().parent
SOURCE=HERE
VERSION='publication-bounded-search-0.2'
CLONE_MODE='structured'
METHODS=('reversal','relocate_swap','lns_uniform','lns_adaptive')

def structured_clone(self,memo):
    """Copy live state; share only append-only historic records.

    The frozen simulator never edits existing journey/visit, schedule,
    completion or activity records. Its one movement annotation edits the
    newly appended movement, never an earlier row. Lists/dictionaries holding
    those records are copied. All remaining state is deep-copied together,
    preserving the live driver/crew aliases. No scheduling rule is changed.
    Unknown future attributes default to deepcopy rather than shared state.
    """
    clone=type(self).__new__(type(self));memo[id(self)]=clone
    histories={'movements','schedule','completions','driver_activity','events'}
    for name in histories:
        if hasattr(self,name):setattr(clone,name,list(getattr(self,name)))
    clone.journeys=dict(self.journeys)
    # These schemas contain scalar values except the immutable item-ID list.
    # Copy that list too. Mutable job status and vehicle states stay private.
    clone.jobs={j:{**row,'Items':list(row['Items'])} for j,row in self.jobs.items()}
    clone.states={v:dict(row) for v,row in self.states.items()}
    clone.docks={f:list(free) for f,free in self.docks.items()}
    copied=histories|{'journeys','jobs','states','docks'}
    live={k:v for k,v in vars(self).items() if k not in copied}
    vars(clone).update(deepcopy(live,memo))
    return clone

def api():
    spec=importlib.util.spec_from_file_location('_publication_frozen_planner',SOURCE/'planner.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    routing=module._api('optional_waiting')[0]
    original=routing.make_engine
    def make_engine(*args,**kwargs):
        ns,e=original(*args,**kwargs)
        if CLONE_MODE=='structured':e['V2Fleet'].__deepcopy__=structured_clone
        return ns,e
    routing.make_engine=make_engine
    return routing

class AllowanceExhausted(Exception):pass

def plan_key(plan):
    return tuple((v,tuple(tuple(g) for g in plan[v])) for v in sorted(plan))

class Evaluator:
    def __init__(self,engine,snapshot,allowance):
        if allowance<8:raise ValueError('Allowance must cover common initial constructions')
        self.e=engine;self.snapshot=snapshot;self.limit=allowance;self.calls=0
        self.cache={};self.best=None;self.best_score=float('inf');self.best_origin=None
        self.expected={j['Job_ID'] for j in snapshot.eligible()}
        self.stages={'construction':0,'search':0};self.stage='construction'

    def rollout(self,**kwargs):
        if self.calls>=self.limit:raise AllowanceExhausted
        self.calls+=1;self.stages[self.stage]+=1
        return self.e['v2_rollout'](self.snapshot,**kwargs)

    def score(self,plan,origin='search'):
        key=plan_key(plan)
        if key not in self.cache:
            flat=self.e['adaptive_flat'](plan)
            assert len(flat)==len(set(flat)) and set(flat)==self.expected
            outcome,_=self.rollout(queues=plan)
            value=float(outcome.measures()['Objective_score'])
            if not math.isfinite(value):raise ValueError('Invalid complete candidate')
            self.cache[key]=value
            if value<self.best_score-1e-9:
                self.best=deepcopy(plan);self.best_score=value;self.best_origin=origin
        return self.cache[key]

    def initialize(self):
        # Identical starting candidates for all four search methods.
        for seed in ['conventional','same_pickup']:
            _,plan=self.rollout(seed=seed)
            self.score(plan,'initial_'+seed)
        previous=getattr(self.snapshot,'pending_plan',None)
        if previous and any(previous.values()):
            kept={v:[tuple(j for j in group if j in self.expected)
                    for group in previous.get(v,[]) if any(j in self.expected for j in group)]
                  for v in self.snapshot.states}
            if any(kept.values()):
                _,completed=self.rollout(queues=kept,complete_missing=True)
                self.score(completed,'pending_incumbent')
        # A common exact one-job assignment neighborhood avoids an arbitrary
        # difference between methods when no multi-job search is possible.
        if len(self.expected)==1:
            jid=next(iter(self.expected))
            empty={v:[] for v in self.snapshot.states}
            for plan in self.e['adaptive_insertions'](empty,jid):self.score(plan,'single_job_assignment')
        self.stage='search'
        return deepcopy(self.best),self.best_score

def reversals(plan):
    for v in sorted(plan):
        route=plan[v]
        for left in range(len(route)-1):
            for right in range(left+2,len(route)+1):
                q={k:list(r) for k,r in plan.items()}
                q[v]=route[:left]+route[left:right][::-1]+route[right:]
                yield q
        for pos,group in enumerate(route):
            for left in range(len(group)-1):
                for right in range(left+2,len(group)+1):
                    q={k:list(r) for k,r in plan.items()}
                    q[v][pos]=group[:left]+group[left:right][::-1]+group[right:]
                    yield q

def relocation_swaps(e,plan):
    ids=sorted(e['adaptive_flat'](plan))
    for jid in ids:
        partial=e['adaptive_remove'](plan,{jid})
        yield from e['adaptive_insertions'](partial,jid)
    for a,b in itertools.combinations(ids,2):
        q={v:[tuple(b if j==a else a if j==b else j for j in group) for group in route]
           for v,route in plan.items()}
        if all(sum(e['V2_JOBS'][j]['Demand'] for j in group)<=e['V2_CAPACITY'][v]+1e-8
               for v,route in q.items() for group in route):yield q

class Planner:
    def __init__(self,e,method,seed,allowance,max_iterations=30):
        if method not in METHODS:raise ValueError(method)
        self.e=e;self.method=method;self.seed=seed;self.allowance=int(allowance)
        self.max_iterations=int(max_iterations)
        self.controller=e['JointPlanner'](int(seed))
        self.decisions=[];self.operators=[]

    def choose(self,snapshot):
        ev=Evaluator(self.e,snapshot,self.allowance)
        completed=0;stop='local_optimum';initial=None
        try:
            current,value=ev.initialize();initial=value
            if len(ev.expected)>1:
                if self.method in {'reversal','relocate_swap'}:
                    for _ in range(50):
                        start=value;chosen=None
                        neighbors=reversals(current) if self.method=='reversal' else relocation_swaps(self.e,current)
                        for candidate in neighbors:
                            score=ev.score(candidate,self.method)
                            if score<value-1e-9:chosen=deepcopy(candidate);value=score
                        if chosen is None:break
                        current=chosen;completed+=1
                else:
                    current,value=deepcopy(ev.best),ev.best_score
                    for iteration in range(self.max_iterations):
                        self.lns_iteration(ev,current,value,iteration)
                        current,value=self._current,self._value
                        completed+=1
                    stop='iteration_limit'
        except AllowanceExhausted:
            stop='evaluation_allowance'
        if ev.best is None:raise RuntimeError('Allowance exhausted without a complete initial plan')
        assert ev.calls<=self.allowance
        self.decisions.append({'Decision_minutes':snapshot.now,'Eligible_jobs':len(ev.expected),
            'Method':self.method,'Seed':self.seed,'Allowance':self.allowance,
            'Forecast_calls':ev.calls,'Construction_calls':ev.stages['construction'],
            'Search_calls':ev.stages['search'],'Unique_fixed_queue_plans':len(ev.cache),
            'Initial_forecast':initial,'Best_forecast':ev.best_score,'Best_origin':ev.best_origin,
            'Completed_search_steps':completed,'Stop_reason':stop,
            'Cumulative_completed_operator_trials':self.controller.trials,
            'Adaptive_weight_updates':self.controller.trials//int(self.e['ADAPTIVE_SEGMENT']) if self.method=='lns_adaptive' else 0,
            'Selected_queues':json.dumps(ev.best)})
        return deepcopy(ev.best),ev.best_score

    def lns_iteration(self,ev,current,current_score,iteration):
        c=self.controller;e=self.e
        best_before=ev.best_score
        def select(weights):
            # Same RNG API/draw count; the selection probabilities are the
            # sole adaptivity intervention. Rewards are logged in both arms.
            return c.rng.choices(list(weights),weights=[1.]*len(weights) if self.method=='lns_uniform' else list(weights.values()),k=1)[0]
        destroy,repair=select(c.destroy_weights),select(c.repair_weights)
        ids=sorted(ev.expected)
        owners={j:v for v,route in current.items() for group in route for j in group}
        number=c.rng.randint(1,min(2,len(ids)))
        if destroy=='random':removed=c.rng.sample(ids,number)
        elif destroy=='related':
            anchor=c.rng.choice(ids);a=e['V2_JOBS'][anchor]
            removed=sorted(ids,key=lambda j:(j!=anchor,e['V2_JOBS'][j]['Pickup_ID']!=a['Pickup_ID'],
                e['V2_JOBS'][j]['Delivery_ID']!=a['Delivery_ID'],
                abs(e['V2_JOBS'][j]['Deadline_minutes']-a['Deadline_minutes']),j))[:number]
        else:
            gains=[]
            for jid in ids:
                partial=e['adaptive_remove'](current,{jid})
                gains.append((min(ev.score(p,'lns_'+destroy) for p in e['adaptive_insertions'](partial,jid)),jid))
            removed=[j for _,j in sorted(gains)[:number]]
        partial=e['adaptive_remove'](current,set(removed));remaining=sorted(removed)
        while remaining:
            choices=[]
            for jid in remaining:
                alternatives=[]
                for insertion in e['adaptive_insertions'](partial,jid):
                    provisional=deepcopy(insertion)
                    for other in remaining:
                        if other!=jid:provisional[owners[other]].append((other,))
                    alternatives.append((ev.score(provisional,'lns_'+destroy+'_'+repair),insertion))
                alternatives.sort(key=lambda r:r[0])
                first=alternatives[0]
                regret=alternatives[1][0]-first[0] if len(alternatives)>1 else float('inf')
                choices.append((jid,first[0],regret,first[1]))
            chosen=min(choices,key=(lambda r:(r[1],r[0])) if repair=='greedy' else (lambda r:(-r[2],r[1],r[0])))
            partial=chosen[3];remaining.remove(chosen[0])
        score=ev.score(partial,'lns_complete');delta=score-current_score
        temperature=float(e['ADAPTIVE_TEMPERATURE'])*float(e['ADAPTIVE_COOLING'])**iteration
        accepted=delta<=1e-9 or c.rng.random()<math.exp(-delta/max(temperature,1e-12))
        # Credit the same complete-iteration criterion in both intervention arms.
        # The shared anytime evaluator can retain an improving complete
        # provisional plan even if a later repair step is interrupted.
        new_best=score<best_before-1e-9
        reward=5. if new_best else 2. if delta < -1e-9 else .5 if accepted else 0.
        if self.method=='lns_adaptive':c.update(destroy,repair,reward)
        else:c.trials+=1
        self.operators.append({'Decision_minutes':ev.snapshot.now,'Iteration':iteration+1,
            'Destroy':destroy,'Repair':repair,'Candidate_score':score,'Accepted':accepted,
            'Reward':reward,'Evaluations_so_far':ev.calls,'Destroy_weights':json.dumps(c.destroy_weights),
            'Repair_weights':json.dumps(c.repair_weights),'Selection':self.method})
        self._current,self._value=(deepcopy(partial),score) if accepted else (current,current_score)

def run_search(data,weights,scales,method='lns_adaptive',seed=11,allowance=128,max_iterations=30,progress=None):
    started=time.perf_counter()
    routing=api();ns,e=routing.make_engine(data,weights,scales,{'standard_passes':50,'adaptive_iterations':max_iterations})
    sim=e['V2Fleet']();sim.pending_plan={v:[] for v in sim.states}
    planner=Planner(e,method,seed,allowance,max_iterations)
    checks=[]
    while True:
        sim.process()
        if sim.done():break
        if sim.eligible() and sim.idle():
            snapshot=sim.known_copy()
            plan,chosen_score=planner.choose(snapshot)
            before=float(e['v2_rollout'](snapshot,queues=plan)[0].measures()['Objective_score'])
            assert abs(before-chosen_score)<=1e-7
            remaining=deepcopy(plan);dispatched=[]
            for v in sorted(snapshot.idle()):
                if remaining[v]:
                    ids=remaining[v].pop(0);sim.dispatch(v,ids)
                    dispatched.append({'Vehicle_ID':v,'Job_IDs':list(ids)})
            sim.pending_plan=deepcopy(remaining)
            after=float(e['v2_rollout'](sim.known_copy(),queues=remaining)[0].measures()['Objective_score'])
            assert abs(after-before)<=1e-7
            checks.append({'Decision_minutes':sim.now,'Selected_plan_forecast':before,
                'Continuation_forecast_after_joint_dispatch':after,'Absolute_error':abs(after-before),
                'Journeys_dispatched':len(dispatched),'Intentional_wait':not bool(dispatched),
                'Dispatched_assignments':json.dumps(dispatched),'Passed':True})
            if progress is not None:
                progress({'decisions':len(checks),'simulation_minutes':sim.now,
                          'forecast_calls':sum(r['Forecast_calls'] for r in planner.decisions)})
        sim.advance()
    result=sim.result();result['Dispatch_consistency']=pd.DataFrame(checks)
    ns['validate_staff_result'](result)
    return {'seed':seed,'result':result,'decision_log':pd.DataFrame(planner.decisions),
        'operator_log':pd.DataFrame(planner.operators),'runtime_seconds':time.perf_counter()-started,
        'validation_forecasts':2*len(checks),'adapter_version':VERSION}

def run_reference(data,weights,scales,method):
    started=time.perf_counter();routing=api()
    run=routing.optimize(data,weights,scales,method=method)[0]
    run.update(runtime_seconds=time.perf_counter()-started,adapter_version='unchanged_reference',validation_forecasts=0)
    return run
