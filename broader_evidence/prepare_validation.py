"""Prepare distinct pinned benchmark streams without touching prior experiments."""
from pathlib import Path
from collections import Counter
import csv
import hashlib
import json
import random
import shutil

HERE=Path(__file__).resolve().parent
OLD=HERE.parent/'Logistics Planner'
RAW=HERE.parent/'original/benchmark'
TRAIN=[1,9,17]
# First 3/3/2 streams in the 50/100/300 groups with no identical full request
# record in the calibration or already selected streams. Metadata-only rule.
TEST=[2,3,4,11,12,13,18,21]

def read(path):
    with path.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def write(path,rows):
    with path.open('w',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def minute(value):
    h,m,s=map(int,value.split(':'));return (3600*h+60*m+s)/60

def prepare(i):
    folder=RAW/f'instance_{i}'
    source=next(p for p in folder.glob('*.csv') if not p.name.startswith('vehicle'))
    vf=next(folder.glob('vehicle*.csv'))
    label=source.stem
    out=HERE/'inputs'/label
    if out.exists():return label
    out.mkdir(parents=True)
    for a,b in [(RAW/'factory_info.csv','factories.csv'),(RAW/'route_info.csv','travel.csv'),(vf,'vehicles.csv')]:
        shutil.copyfile(a,out/b)
    orders=[];items=[]
    for row in read(source):
        o=dict(row)
        o['Release_minutes']=minute(o['creation_time'])
        o['Deadline_minutes']=minute(o['committed_completion_time'])
        if o['Deadline_minutes']<o['Release_minutes']:o['Deadline_minutes']+=1440
        o['Loading_minutes']=float(o['load_time'])/60
        o['Unloading_minutes']=float(o['unload_time'])/60
        orders.append(o)
        n=0
        for col,kind,q in [('q_standard','Standard_pallet',1.),('q_small','Small_pallet',.5),('q_box','Box',.25)]:
            for _ in range(int(o[col])):
                n+=1
                items.append({'Item_ID':f"{o['order_id']}_{n:03d}",'Order_ID':o['order_id'],'Item_type':kind,
                    'Demand':q,'Pickup_ID':o['pickup_id'],'Delivery_ID':o['delivery_id'],
                    'Release_minutes':o['Release_minutes'],'Deadline_minutes':o['Deadline_minutes'],
                    'Loading_minutes':4*q,'Unloading_minutes':4*q})
    write(out/'orders.csv',orders);write(out/'items.csv',items)
    rng=random.Random(0);factories=read(out/'factories.csv')
    states=[{'Vehicle_ID':v['car_num'],'Initial_factory_ID':factories[rng.randrange(len(factories))]['factory_id'],
             'Available_minutes':0.} for v in read(out/'vehicles.csv')]
    write(out/'initial_vehicle_states.csv',states)
    manifest={'instance':i,'case':label,'role':'calibration' if i in TRAIN else 'evaluation',
        'upstream_commit':'e4ef3a1c92d19d1d08c3ef0e2156b6fecefdbe04',
        'raw_order_sha256':digest(source),'raw_vehicle_sha256':digest(vf),
        'transformation':'Same item units, 4 min/unit handling, day rollover and Random(0) initial-site convention as the original paper; no request inflation or resampling.',
        'files':{p.name:digest(p) for p in out.glob('*.csv')},'orders':len(orders),'items':len(items),
        'vehicles':len(states),'initial_sites_seed':0}
    (out/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    return label

if __name__=='__main__':
    source=HERE/'source/Logistics Planner'
    if not source.exists():
        source.mkdir(parents=True)
        for p in OLD.rglob('*'):
            rel=p.relative_to(OLD)
            if p.is_file() and (p.suffix=='.py' or len(rel.parts)==1 and p.name in {'model_settings.json','requirements.txt'}):
                if any(x in {'runs','validation','__pycache__'} for x in rel.parts):continue
                target=source/rel;target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,target)
        (HERE/'source_manifest.json').write_text(json.dumps({
            'base':'Corrected validated production source; separate experimental planner adapter.',
            'files':{p.relative_to(source).as_posix():digest(p) for p in sorted(source.rglob('*')) if p.is_file()}
        },indent=2),encoding='utf-8')
    labels=[prepare(i) for i in TRAIN+TEST]
    catalog={}
    for i in TRAIN:
        label=next(p for p in (RAW/f'instance_{i}').glob('*.csv') if not p.name.startswith('vehicle')).stem
        orders=read(HERE/'inputs'/label/'orders.csv')
        counts=Counter(r[k] for r in orders for k in ['pickup_id','delivery_id'])
        chosen=sorted(counts,key=lambda x:(-counts[x],x))[:2]
        catalog[label.split('_')[0]]={'training_case':label,'site_A':chosen[0],'site_B':chosen[1],
            'rule':'Two highest endpoint-frequency sites in the separate first-replicate calibration stream; exact factory-ID tie break.',
            'counts':{x:counts[x] for x in chosen}}
    (HERE/'candidate_sites.json').write_text(json.dumps(catalog,indent=2),encoding='utf-8')
    print(json.dumps({'prepared_cases':labels,'calibration':TRAIN,'evaluation':TEST,
                     'source_files':len(json.loads((HERE/'source_manifest.json').read_text())['files']),
                     'candidate_sites':catalog},indent=2))
