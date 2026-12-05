"""Experimental v4: optional waiting with matched forecast/execution semantics.

Derived from v3 without changing v3 files. Fixed queues may wait for busy
vehicles while other vehicles are idle. This expands the dispatch policy;
it does not certify global optimality or require new resources to be used.
"""
from copy import deepcopy
import json
import math
import pandas as pd

MODEL_VERSION = "optional_waiting_dispatch_v4"


class NonExecutableQueuePlan(Exception):
    """A forecast waits for a chosen vehicle despite other idle capacity."""


class InfeasibleForecast:
    def measures(self):
        return {"Objective_score":float("inf")}


def build_engine(legacy_factory, data, weights, scales, search=None):
    ns, e = legacy_factory(data, weights, scales, search)
    old_choose = e["v2_choose"]
    old_run = e["v2_run"]
    old_planner = e["AdaptivePlanner"]
    fleet_type = e["V2Fleet"]
    tol = float(e["V2_TOL"])

    def advance(sim):
        future = [event[0] for event in sim.events]
        future += [j["Eligible_minutes"] for j in sim.jobs.values()
                   if j["Status"] == "Pending" and j["Eligible_minutes"] > sim.now+1e-8]
        # Essential when a plan deliberately waits for a new vehicle whose
        # declared availability is later than the current decision time.
        future += [s["Available_minutes"] for s in sim.states.values()
                   if s["Status"] == "Idle" and s["Available_minutes"] > sim.now+1e-8]
        if not future:
            raise RuntimeError("Unfinished work has no future state change; invalid waiting plan")
        dt = float(e["V2_INTERVAL"])
        sim.now = max(sim.now+dt, math.ceil((min(future)-1e-8)/dt)*dt)

    fleet_type.advance = advance

    def rollout(snapshot, seed=None, queues=None, first=None, complete_missing=False):
        sim = deepcopy(snapshot)
        planned = {v: [] for v in sim.states}
        queues = deepcopy(queues) if queues is not None else None
        pending = {j["Job_ID"] for j in sim.jobs.values() if j["Status"] == "Pending"}
        missing = set()
        if queues is not None:
            ids = e["adaptive_flat"](queues)
            assert len(ids) == len(set(ids)) and set(ids).issubset(pending)
            missing = pending-set(ids)
            if not complete_missing:
                assert not missing, "A forecast must include all known pending jobs"
        if first is not None:
            vid, ids = first
            sim.dispatch(vid, ids)
            planned[vid].append(tuple(ids))
        while True:
            sim.process()
            if sim.done():
                return sim, planned
            while sim.eligible() and sim.idle():
                if queues is None:
                    rule = e["conventional_policy"] if seed == "conventional" else e["same_pickup_pair_policy"]
                    choice = rule(sim.eligible(), sim.idle())
                    assert choice is not None
                    vid = choice["Vehicle_ID"]
                    ids = choice.get("Job_IDs", [choice.get("Job_ID")])
                else:
                    ready = sorted(v for v in sim.idle() if queues[v])
                    if ready:
                        vid = ready[0]
                        ids = queues[vid].pop(0)
                    elif complete_missing and missing:
                        # Complete a previous plan with newly released work.
                        # Existing queued groups are preserved in this seed.
                        jobs = [j for j in sim.eligible() if j["Job_ID"] in missing]
                        idle = {v:s for v,s in sim.idle().items() if not queues[v]}
                        if not jobs or not idle:
                            break
                        choice = e["conventional_policy"](jobs, idle)
                        assert choice is not None
                        vid, ids = choice["Vehicle_ID"], [choice["Job_ID"]]
                    else:
                        # Optional-use policy: a queued job may wait for its
                        # assigned busy vehicle even when another is idle.
                        # Execution commits this same queue and advances to
                        # the next event, without forcing reassignment.
                        break
                planned[vid].append(tuple(ids))
                sim.dispatch(vid, ids)
                missing.difference_update(ids)
            sim.advance()

    def guarded_rollout(*args,**kwargs):
        try:
            return rollout(*args,**kwargs)
        except NonExecutableQueuePlan:
            # The legacy constructor compares .measures() scores. Reject
            # an unexecutable candidate without hiding other model errors.
            return InfeasibleForecast(),{}

    e["v2_rollout"] = guarded_rollout

    def score_plan(snapshot, plan):
        try:
            outcome, _ = rollout(snapshot, queues=plan)
            return float(outcome.measures()["Objective_score"])
        except NonExecutableQueuePlan:
            return float("inf")

    def improve_reversals(snapshot, plan, score):
        accepted = evaluated = 0
        for passes in range(1, int(e["V2_MAX_PASSES"])+1):
            best, value = None, score
            for vid in sorted(plan):
                route = plan[vid]
                for left in range(len(route)-1):
                    for right in range(left+2, len(route)+1):
                        candidate = {v:list(q) for v,q in plan.items()}
                        candidate[vid] = route[:left]+route[left:right][::-1]+route[right:]
                        cost = score_plan(snapshot, candidate); evaluated += 1
                        if cost < value-tol:
                            best, value = candidate, cost
                for position, ids in enumerate(route):
                    for left in range(len(ids)-1):
                        for right in range(left+2,len(ids)+1):
                            candidate = {v:list(q) for v,q in plan.items()}
                            candidate[vid][position] = ids[:left]+ids[left:right][::-1]+ids[right:]
                            cost = score_plan(snapshot, candidate); evaluated += 1
                            if cost < value-tol:
                                best, value = candidate, cost
            if best is None:
                return plan, score, evaluated, accepted, passes, "local_optimum"
            plan, score = best, value
            accepted += 1
        return plan, score, evaluated, accepted, passes, "pass_limit"

    def choose(snapshot, search=True, seeds=None, return_plan=False):
        args = {} if seeds is None else {"seeds":seeds}
        plan, record = old_choose(snapshot, search=search, return_plan=True, **args)
        record = deepcopy(record)
        if "Seed_scores" in record:
            recorded_scores=json.loads(record["Seed_scores"])
            record["Seed_scores"]=json.dumps({k:v if math.isfinite(v) else None for k,v in recorded_scores.items()})
        fresh_score = score_plan(snapshot, plan)
        assert math.isfinite(fresh_score),"No executable fresh construction was found"
        record["Fresh_seed_forecast"] = fresh_score
        record["Pending_incumbent_used"] = False
        record["Incumbent_forecast"] = None
        record["Incumbent_reversal_candidates"] = 0
        expected = {j["Job_ID"] for j in snapshot.eligible()}
        previous = getattr(snapshot, "pending_plan", None)
        if previous and any(previous.values()):
            kept = {v:[tuple(j for j in group if j in expected)
                       for group in previous.get(v,[]) if any(j in expected for j in group)]
                    for v in snapshot.states}
            if any(kept.values()):
                try:
                    _, completed = rollout(snapshot, queues=kept, complete_missing=True)
                    incumbent_score = score_plan(snapshot, completed)
                except NonExecutableQueuePlan:
                    completed,incumbent_score = None,float("inf")
                record["Incumbent_forecast"] = incumbent_score if math.isfinite(incumbent_score) else None
                # Keep an equally good incumbent instead of needless churn.
                if incumbent_score <= fresh_score+tol:
                    plan, cost = completed, incumbent_score
                    record["Pending_incumbent_used"] = True
                    record["Initial_forecast_score"] = incumbent_score
                    if search:
                        plan,cost,count,accepted,passes,stop = improve_reversals(snapshot,plan,cost)
                        record["Incumbent_reversal_candidates"] = count
                        record["Candidate_evaluations"] += count
                        record["Accepted_reversals"] = accepted
                        record["Search_passes"] = passes
                        record["Stop_reason"] = stop
                    record["Seed"] = "pending_plan_incumbent"
                    record["Final_forecast_score"] = cost
        final = score_plan(snapshot, plan)
        assert final <= fresh_score+1e-7
        record["Final_forecast_score"] = final
        if return_plan:
            return deepcopy(plan), record
        available = sorted(v for v in snapshot.idle() if plan[v])
        return (available[0], plan[available[0]][0], record) if available else (None,None,record)

    e["v2_choose"] = choose

    class JointPlanner(old_planner):
        def plan(self, snapshot):
            plan, initialization = choose(snapshot, return_plan=True)
            expected = {j["Job_ID"] for j in snapshot.eligible()}
            cache = {}

            def score(candidate):
                key = tuple((v,tuple(candidate[v])) for v in sorted(candidate))
                if key not in cache:
                    ids = e["adaptive_flat"](candidate)
                    assert len(ids)==len(set(ids)) and set(ids)==expected
                    cache[key] = score_plan(snapshot,candidate)
                    self.evaluations += 1
                return cache[key]

            current = deepcopy(plan); current_score = score(current)
            best,best_score = deepcopy(current),current_score
            initial_score = best_score
            improvements = 0
            # Explicitly scan the single-job assignments as a small exact
            # neighborhood; assignments requiring forbidden idling reject.
            if len(expected)==1:
                jid = next(iter(expected))
                partial = e["adaptive_remove"](current,{jid})
                for candidate in e["adaptive_insertions"](partial,jid):
                    value = score(candidate)
                    if value < best_score-tol:
                        best,best_score = deepcopy(candidate),value
                        improvements += 1
            iterations = int(e["ADAPTIVE_ITERATIONS"]) if len(expected)>1 else 0
            for iteration in range(iterations):
                destroy,repair = self.select(self.destroy_weights),self.select(self.repair_weights)
                ids = sorted(expected)
                owners = {j:v for v,route in current.items() for group in route for j in group}
                number = self.rng.randint(1,min(2,len(ids)))
                if destroy=="random":
                    removed = self.rng.sample(ids,number)
                elif destroy=="related":
                    anchor = self.rng.choice(ids); a = e["V2_JOBS"][anchor]
                    removed = sorted(ids,key=lambda j:(j!=anchor,
                        e["V2_JOBS"][j]["Pickup_ID"]!=a["Pickup_ID"],
                        e["V2_JOBS"][j]["Delivery_ID"]!=a["Delivery_ID"],
                        abs(e["V2_JOBS"][j]["Deadline_minutes"]-a["Deadline_minutes"]),j))[:number]
                else:
                    gains=[]
                    for jid in ids:
                        partial=e["adaptive_remove"](current,{jid})
                        value=min(score(p) for p in e["adaptive_insertions"](partial,jid))
                        gains.append((value,jid))
                    removed=[jid for value,jid in sorted(gains)[:number]]
                partial=e["adaptive_remove"](current,set(removed));remaining=sorted(removed)
                while remaining:
                    choices=[]
                    for jid in remaining:
                        alternatives=[]
                        for insertion in e["adaptive_insertions"](partial,jid):
                            provisional=deepcopy(insertion)
                            for other in remaining:
                                if other!=jid:provisional[owners[other]].append((other,))
                            alternatives.append((score(provisional),insertion))
                        alternatives.sort(key=lambda r:r[0])
                        first=alternatives[0]
                        regret=alternatives[1][0]-first[0] if len(alternatives)>1 else float("inf")
                        choices.append((jid,first[0],regret,first[1]))
                    chosen=min(choices,key=(lambda r:(r[1],r[0])) if repair=="greedy" else (lambda r:(-r[2],r[1],r[0])))
                    partial=chosen[3];remaining.remove(chosen[0])
                candidate_score=score(partial);delta=candidate_score-current_score
                temperature=float(e["ADAPTIVE_TEMPERATURE"])*float(e["ADAPTIVE_COOLING"])**iteration
                accepted=delta<=tol or self.rng.random()<math.exp(-delta/max(temperature,1e-12))
                new_best=candidate_score<best_score-tol
                reward=5.0 if new_best else (2.0 if delta < -tol else (.5 if accepted else 0.0))
                if accepted:current,current_score=deepcopy(partial),candidate_score
                if new_best:
                    best,best_score=deepcopy(partial),candidate_score;improvements+=1
                self.update(destroy,repair,reward)
                self.log.append({"Run_seed":self.seed,"Decision_minutes":snapshot.now,
                    "Iteration":iteration+1,"Destroy":destroy,"Repair":repair,
                    "Removed_jobs":json.dumps(removed),"Candidate_score":candidate_score,
                    "Accepted":accepted,"New_best":new_best,"Best_forecast_score":best_score,
                    "Temperature":temperature,"Destroy_weights":json.dumps(self.destroy_weights),
                    "Repair_weights":json.dumps(self.repair_weights)})
            assert best_score<=initial_score+tol
            record={"Run_seed":self.seed,"Decision_minutes":snapshot.now,"Eligible_jobs":len(expected),
                "Standard_forecast_score":initial_score,"Adaptive_forecast_score":best_score,
                "Improving_moves":improvements,"Unique_forecasts":len(cache),
                "Planned_queues":json.dumps(best),"Standard_initialization":json.dumps(initialization),
                "Single_job_assignments_tested":len(cache) if len(expected)==1 else 0}
            self.decisions.append(record)
            return deepcopy(best),record

    def run_joint(method,seed=None,search=True):
        sim=fleet_type()
        sim.pending_plan={v:[] for v in sim.states}
        planner=JointPlanner(seed) if method=="adaptive" else None
        records,consistency=[],[]
        while True:
            sim.process()
            if sim.done():
                result=sim.result()
                result["Dispatch_consistency"]=pd.DataFrame(consistency)
                assert not result["Dispatch_consistency"].Decision_minutes.duplicated().any()
                ns["validate_staff_result"](result)
                return result,planner if planner is not None else records
            if sim.eligible() and sim.idle():
                snapshot=sim.known_copy()
                plan,record=planner.plan(snapshot) if planner is not None else choose(snapshot,search=search,return_plan=True)
                before=score_plan(snapshot,plan)
                assert math.isfinite(before),"Selected a forecast with an execution-policy violation"
                chosen_score=record.get("Adaptive_forecast_score",record.get("Final_forecast_score"))
                assert abs(before-chosen_score)<=1e-7,"Selected plan does not match its logged forecast"
                remaining=deepcopy(plan);dispatched=[]
                # EXACTLY the same canonical joint dispatch as fixed-queue
                # forecasts: no fresh optimization between these assignments.
                for vid in sorted(snapshot.idle()):
                    if remaining[vid]:
                        ids=remaining[vid].pop(0)
                        sim.dispatch(vid,ids)
                        dispatched.append({"Vehicle_ID":vid,"Job_IDs":list(ids)})
                sim.pending_plan=deepcopy(remaining)
                # Waiting is permitted; no forced dispatch to every idle vehicle.
                after=score_plan(sim.known_copy(),remaining)
                error=abs(after-before)
                if error>1e-7:
                    raise AssertionError(f"Joint dispatch changed its known-work forecast at {sim.now}: {before} vs {after}")
                consistency.append({"Decision_minutes":sim.now,"Selected_plan_forecast":before,
                    "Continuation_forecast_after_joint_dispatch":after,"Absolute_error":error,
                    "Journeys_dispatched":len(dispatched),"Intentional_wait":not bool(dispatched),
                    "Remaining_known_jobs":len(e["adaptive_flat"](remaining)),
                    "Dispatched_assignments":json.dumps(dispatched),"Passed":True})
                record.update({"Model_version":MODEL_VERSION,"Joint_dispatched_assignments":json.dumps(dispatched),
                               "Forecast_execution_error":error})
                if planner is None:records.append(record)
            sim.advance()

    def run_adaptive(seed):
        return run_joint("adaptive",int(seed))

    def run_policy(search=True,direct_seed=None):
        if direct_seed is not None:
            return old_run(search=search,direct_seed=direct_seed)
        return run_joint("standard",search=search)

    e["run_adaptive"]=run_adaptive
    e["v2_run"]=run_policy
    e["JointPlanner"]=JointPlanner
    e["run_joint"]=run_joint
    e["MODEL_VERSION"]=MODEL_VERSION
    return ns,e
