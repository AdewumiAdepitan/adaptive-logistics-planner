"""Regenerate the six prepared example tables from the pinned upstream subset.

Uses standard-library CSV, preserves identifiers/row order, refuses overwrite.
CSV formatting can differ; compare the values with planner/data before replacing.
"""
from pathlib import Path
import argparse
import csv
import json
import math
import random
import shutil

ROOT=Path(__file__).resolve().parents[1]
RAW=ROOT/'third_party/huawei/benchmark'

def read(path):
    with path.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def write(path,rows):
    with path.open('w',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def minutes(clock):
    h,m,s=map(int,clock.split(':'));return (3600*h+60*m+s)/60
def compare(path,expected):
    a,b=read(path),read(expected)
    if len(a)!=len(b):raise ValueError('Row count differs: '+path.name)
    for x,y in zip(a,b):
        if x.keys()!=y.keys():raise ValueError('Column set differs')
        for k,v in x.items():
            if v==y[k]:continue
            try: equal=math.isclose(float(v),float(y[k]),rel_tol=0,abs_tol=1e-8)
            except ValueError:equal=False
            if not equal:raise ValueError(f'{path.name}: {k} mismatch')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);args=p.parse_args()
    out=args.output.resolve()
    if out.exists():raise FileExistsError('Choose a NEW output directory')
    out.mkdir(parents=True)
    for a,b in [('factory_info.csv','factories.csv'),('route_info.csv','travel.csv'),
                ('instance_1/vehicle_info_5.csv','vehicles.csv')]:shutil.copyfile(RAW/a,out/b)
    routes={(r['start_factory_id'],r['end_factory_id']):r for r in read(RAW/'route_info.csv')}
    orders=[];items=[]
    for original in read(RAW/'instance_1/50_1.csv'):
        o=dict(original);t=routes[(o['pickup_id'],o['delivery_id'])]
        o.update(start_factory_id=t['start_factory_id'],end_factory_id=t['end_factory_id'],
                 Distance_km=float(t['distance']),Travel_seconds=int(t['time']),
                 Travel_minutes=float(t['time'])/60,Loading_minutes=float(o['load_time'])/60,
                 Unloading_minutes=float(o['unload_time'])/60,Release_minutes=minutes(o['creation_time']),
                 Deadline_minutes=minutes(o['committed_completion_time']))
        if o['Deadline_minutes']<o['Release_minutes']:o['Deadline_minutes']+=1440
        o['Allowed_fulfilment_minutes']=o['Deadline_minutes']-o['Release_minutes'];orders.append(o)
        i=0
        for col,kind,q in [('q_standard','Standard_pallet',1.),('q_small','Small_pallet',.5),('q_box','Box',.25)]:
            for _ in range(int(o[col])):
                i+=1;items.append({'Item_ID':f"{o['order_id']}_{i:03d}",'Order_ID':o['order_id'],
                    'Item_type':kind,'Demand':q,'Pickup_ID':o['pickup_id'],'Delivery_ID':o['delivery_id'],
                    'Release_minutes':o['Release_minutes'],'Deadline_minutes':o['Deadline_minutes'],
                    'Loading_minutes':4*q,'Unloading_minutes':4*q})
    write(out/'orders.csv',orders);write(out/'items.csv',items)
    rng=random.Random(0);factories=read(out/'factories.csv')
    states=[{'Vehicle_ID':v['car_num'],'Initial_factory_ID':factories[rng.randint(0,len(factories)-1)]['factory_id'],
             'Available_minutes':0.} for v in read(out/'vehicles.csv')]
    write(out/'initial_vehicle_states.csv',states)
    for f in out.glob('*.csv'):compare(f,ROOT/'planner/data'/f.name)
    print(json.dumps({'status':'PASS','prepared_tables':6,'orders':len(orders),'items':len(items),
                     'matches_supplied_values_within_1e_minus_8':True},indent=2))
