"""Independent raw-download and six-table preparation checks (no optimization)."""
from pathlib import Path
from collections import Counter
from datetime import datetime,timezone
import csv,hashlib,json,random
H=Path(__file__).resolve().parent;RAW=H.parent/'original/benchmark'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):
    with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def minute(t):
    a,b,c=map(float,t.split(':'));return 60*a+b+c/60
def main():
    download_path=H.parent/'download_manifest.json'
    if not download_path.exists():download_path=H/'download_manifest.json'
    upstream=json.loads(download_path.read_text());pinned={r['file']:r['sha256'] for r in upstream['files']}
    checked=[]
    for p in RAW.rglob('*.csv'):
        key='benchmark/'+p.relative_to(RAW).as_posix()
        assert sha(p)==pinned[key],key;checked.append(key)
    protocol=json.loads((H/'protocol.json').read_text());cases=protocol['calibration_cases']+protocol['evaluation_cases']
    records=[];all_keys={};duplicates=[];physical_duplicates=[];physical={};physical_sets={}
    for case in cases:
        folder=H/'inputs'/case;manifest=json.loads((folder/'manifest.json').read_text());raw=RAW/f"instance_{manifest['instance']}"/(case+'.csv')
        assert sha(raw)==manifest['raw_order_sha256']
        source=read(raw);orders=read(folder/'orders.csv');items=read(folder/'items.csv')
        by_order={o['order_id']:o for o in orders};counts=Counter()
        for item in items:counts[(item['Order_ID'],item['Item_type'])]+=1
        physical_sets[case]=set()
        for row in source:
            oid=row['order_id'];p=by_order[oid];release=minute(row['creation_time']);deadline=minute(row['committed_completion_time'])
            if deadline<release:deadline+=1440
            assert abs(float(p['Release_minutes'])-release)<1e-8
            assert abs(float(p['Deadline_minutes'])-deadline)<1e-8
            for key,kind in [('q_standard','Standard_pallet'),('q_small','Small_pallet'),('q_box','Box')]:
                assert counts[(oid,kind)]==int(row[key])
            key=tuple(sorted(row.items()))
            if key in all_keys:duplicates.append([all_keys[key],case,oid])
            all_keys[key]=case
            physical_key=tuple(sorted((k,v) for k,v in row.items() if k!='order_id'))
            physical_sets[case].add(physical_key)
            if physical_key in physical:physical_duplicates.append([physical[physical_key],case,oid])
            physical[physical_key]=case
        for item in items:
            q={'Standard_pallet':1.,'Small_pallet':.5,'Box':.25}[item['Item_type']]
            assert float(item['Demand'])==q
            assert float(item['Loading_minutes'])==4*q and float(item['Unloading_minutes'])==4*q
        rng=random.Random(0);facilities=read(folder/'factories.csv');vehicles=read(folder/'vehicles.csv');states=read(folder/'initial_vehicle_states.csv')
        for v,state in zip(vehicles,states):
            assert v['car_num']==state['Vehicle_ID']
            assert state['Initial_factory_ID']==facilities[rng.randrange(len(facilities))]['factory_id']
            assert float(state['Available_minutes'])==0.
        for name,expected in manifest['files'].items():assert sha(folder/name)==expected,(case,name)
        records.append({'case':case,'role':'calibration' if case in protocol['calibration_cases'] else 'evaluation',
                        'orders':len(orders),'items':len(items),'checks_passed':True})
    assert not duplicates,duplicates
    overlaps=[]
    for c in protocol['evaluation_cases']:
        training=c.split('_')[0]+'_1'
        overlaps.append({'case':c,'size_matched_training_case':training,
            'unique_physical_shipments':len(physical_sets[c]),
            'matching_size_matched_training_shipments':len(physical_sets[c]&physical_sets[training])})
    pairs=[{'case_A':a,'case_B':b,'shared_physical_shipments':len(physical_sets[a]&physical_sets[b])}
           for i,a in enumerate(cases) for b in cases[i+1:] if physical_sets[a]&physical_sets[b]]
    result={'upstream_commit':upstream['commit'],'raw_csv_files_match_pinned_download_manifest':len(checked),
            'selected_streams':records,'identical_full_request_records':duplicates,
            'identical_physical_records_ignoring_order_ID':physical_duplicates,
            'size_matched_calibration_overlap':overlaps,'pairwise_physical_overlap':pairs,
            'interpretation':'Selection used full raw records including order_ID. Physical shipment details can recur under different IDs. These are distinct benchmark files, not fully independent shipment-disjoint samples. No cases were replaced after evaluation began.',
            'all_prepared_files_and_transformations_passed':True,'utc':datetime.now(timezone.utc).isoformat()}
    out=H/'analysis';out.mkdir(exist_ok=True)
    (out/'input_audit.json').write_text(json.dumps(result,indent=2))
    print(json.dumps({k:result[k] for k in ['raw_csv_files_match_pinned_download_manifest','size_matched_calibration_overlap','interpretation']}))
if __name__=='__main__':main()
