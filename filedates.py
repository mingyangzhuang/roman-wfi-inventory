"""Incremental MAST File Date search. A file set is one detector, not an exposure."""
from collections import defaultdict, Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from contextlib import closing
import csv, json, sqlite3, subprocess
import inventory as inv
from pointings import vector,center

def post(payload,endpoint='search'):
    raw=subprocess.check_output(['/usr/bin/curl','-fsS','--connect-timeout','15','--max-time','120',
        inv.URL.rsplit('/',1)[0]+'/'+endpoint,'-H','Content-Type: application/json','--data-binary','@-'],
        input=json.dumps(payload).encode())
    obj=json.loads(raw)
    if obj.get('messages'):raise ValueError(str(obj['messages'])[:250])
    return obj

def scan(bounds):
    a,b=bounds
    window=f'{a:%Y-%m-%d %H:%M:%S}..{b:%Y-%m-%d %H:%M:%S}'
    payload=dict(conditions=[{'dataset_category':'detector'},{'access':'PUBLIC'},{'filedate':window}],
        select_cols=['fileSetName','filedate','exposure_start_time','productLevel'],sort_by=['fileSetName'],
        limit=10000,offset=0,skip_count=True)
    seen=set()
    rows=[]
    while True:
        try:
            result=post(payload)
        except subprocess.SubprocessError:
            if b-a<=timedelta(hours=3):result=post(payload)
            else:
                mid=a+(b-a)/2
                return scan((a,mid))+scan((mid,b))
        page=result['results']
        if 'filedate' not in result['search_params']['select_cols']:raise ValueError('Missing filedate')
        for r in page:
            name=r['fileSetName']
            if name in seen:raise ValueError('Repeated page '+name)
            seen.add(name)
            if not r.get('filedate') or a<=inv.utc(r['filedate'])<b:rows.append(r)
        if len(page)<payload['limit']:break
        payload['offset']+=len(page)
    print(window,len(rows),flush=True)
    return rows

def collect(start,end):
    with ThreadPoolExecutor(3) as pool:
        return [r for page in pool.map(scan,inv.windows(start,end,72)) for r in page]

def products(names,attempt=0):
    result=defaultdict(dict)
    try:
        entries=post(dict(dataset_ids=names),'post_list_products')['products']
    except subprocess.SubprocessError:
        if len(names)<=10:raise
        half=len(names)//2
        return {**products(names[:half]),**products(names[half:])}
    for x in entries:
        name=x['dataset']
        if name in names and x['access']=='PUBLIC' and x['filename'].startswith(name+'_'):
            result[name][x['filename'][len(name):]]=x.get('size')
    missing=[n for n in names if n not in result]
    if missing:
        print(f'Manifest attempt {attempt+1}: {len(missing)}/{len(names)} missing: {missing[:5]}',flush=True)
        if attempt==2:
            sample=[(x.get('filename'),x.get('access')) for x in entries if x.get('dataset') in missing][:4]
            raise ValueError(f'Incomplete product manifest: {missing[:5]}, returned {len(entries)} rows, sample {sample}')
        width=10 if attempt==0 else 1
        for i in range(0,len(missing),width):
            result.update(products(missing[i:i+width],attempt+1))
    return dict(result)

def manifests(names,cache=None):
    def load(batch):
        if cache:
            import hashlib
            path=cache/hashlib.sha256(json.dumps(batch).encode()).hexdigest()
            if path.exists():return json.loads(path.read_text())
        data=products(batch)
        if cache:inv.atomic(path,json.dumps(data))
        return data
    with ThreadPoolExecutor(4) as pool:
        return {k:v for part in pool.map(load,[names[i:i+100] for i in range(0,len(names),100)]) for k,v in part.items()}

def key(name):
    m=inv.KEY.search(name)
    if not m:raise ValueError(name)
    return m['visit']+'_'+m['seq']

def resolve(name):
    result=post(dict(conditions=[{'dataset_category':'detector'},{'access':'PUBLIC'},{'fileSetName':name}],
        select_cols=['fileSetName','filedate','exposure_start_time','productLevel'],limit=2,skip_count=True))
    r,=result['results']
    if r['fileSetName']!=name or not r['exposure_start_time']:raise ValueError(name)
    return r

def hydrate(rows,needed):
    # File Date drives discovery. Rejoin all SCAs for new or incomplete exposures only.
    inv.COLS[:]=list(dict.fromkeys(inv.COLS+['program_title','ra','dec']))
    hours={inv.utc(r['exposure_start_time']).replace(minute=0,second=0,microsecond=0)
           for name,r in rows.items() if key(name) in needed}
    groups=defaultdict(dict)
    def query(a):return inv.search(a,a+timedelta(hours=1))
    with ThreadPoolExecutor(3) as pool:
        for batch in pool.map(query,sorted(hours)):
            for r in batch:
                k=key(r['fileSetName'])
                if k in needed:groups[k][r['fileSetName']]=r
    if set(groups)!=needed:raise ValueError('Could not match all new exposures')
    return groups

def classify(old,date,files):
    if not old:return 'Baseline'
    previous,known=old[:2]
    if date<previous:return 'Older'
    added=set(files)-set(known)
    changed=any(files[n]!=known[n] for n in files.keys() & known.keys())
    if changed:return 'Reprocess + products' if added else 'Reprocess'
    if added:return 'Added products'
    return 'Reprocess' if date>previous else 'Unchanged'

def update(stage,start,end,raw=None,cache=None):
    import gzip
    from datetime import datetime,timezone
    data=stage/'files.json.gz'
    state=json.loads(gzip.decompress(data.read_bytes())) if data.exists() else {}
    rows={r['key']:r for r in json.loads((stage/'exposures.json').read_text())}
    legacy=set(rows)
    previous_scas={k:r['scas'] for k,r in rows.items()}
    found={}
    for r in collect(start,end) if raw is None else raw:
        name=r['fileSetName']
        if not r.get('exposure_start_time') or not r.get('filedate'):r=resolve(name)
        if inv.utc(r['exposure_start_time'])<inv.utc('2026-10-13'):continue
        if not r.get('filedate'):raise ValueError('No file date for '+name)
        date=inv.stamp(inv.utc(r['filedate']))
        if not inv.stamp(start)<=date<inv.stamp(end):continue
        if name not in found or date>found[name]['filedate']:
            found[name]=dict(r,filedate=date)
    needed={key(n) for n in found if key(n) not in rows or len(rows[key(n)]['scas'])<18}
    centers=stage/'centers'
    centers.mkdir(exist_ok=True)
    byday=defaultdict(dict)
    for k,group in hydrate(found,needed).items():
        r,=inv.collapse(group.values())
        if k in rows:
            prior=rows[k]
            for item in ('scas','levels','pa','guide'):r[item]=sorted(set(r[item])|set(prior[item]))
            for item in ('filedate','detected','affected','event'):
                if item in prior:r[item]=prior[item]
        rows[k]=r
        vs=[vector(x['ra'],x['dec']) for x in group.values() if x.get('ra') is not None and x.get('dec') is not None]
        byday[r['time'][:10]][k]=[next(iter(group.values()))['program_title'],*(center(vs) if len(vs)==18 else (None,None))]
    for day,updates in byday.items():
        p=centers/(day+'.json')
        old=json.loads(p.read_text()) if p.exists() else {}
        inv.atomic(p,json.dumps({**old,**updates}))
    pending=sorted(n for n,r in found.items() if n not in state or r['filedate']>state[n][0]
                   or r.get('productLevel')!=state[n][2])
    print('File sets',len(found),'manifest lookups',len(pending),flush=True)
    # A pre-fetched manifest can seed filenames without claiming a previous File Date.
    seed=stage/'seed.json.gz'
    initial=json.loads(gzip.decompress(seed.read_bytes())) if seed.exists() and not data.exists() else {}
    products_by_name={n:initial[n][1] for n in pending if n in initial
                      and initial[n][0]==found[n]['filedate'] and initial[n][2]==found[n].get('productLevel')}
    products_by_name.update(manifests([n for n in pending if n not in products_by_name],cache))
    events=defaultdict(list)
    for name in pending:
        x=found[name]
        k=key(name)
        r=rows[k]
        old=state.get(name)
        files=products_by_name[name]
        date=x['filedate']
        event=classify(old,date,files)
        if event=='Older':continue
        previous=old[1] if old else {}
        if k not in legacy:event='New observation'
        elif not old and inv.KEY.search(name)['sca'] not in previous_scas[k]:event='Added products'
        elif not old and set(inv.re.findall(r'\d+',x.get('productLevel') or ''))-set(r['levels']):
            event='Added products'
        if event!='Unchanged':
            events[k].append([name,old[0] if old else '',date,event,
                 ' '.join(sorted(files.keys()-previous.keys())) if old or k not in legacy else '',
                 ' '.join(sorted(n for n in files.keys() & previous.keys() if files[n]!=previous[n])),','.join(r['levels']),x.get('productLevel')])
        state[name]=[date,{**previous,**files},x.get('productLevel')]
    for name,x in found.items():
        r=rows[key(name)]
        r['levels']=sorted(set(r['levels'])|set(inv.re.findall(r'\d+',x.get('productLevel') or '')))
    now=inv.stamp(datetime.now(timezone.utc))
    for k,changes in events.items():
        r=rows[k]
        kinds={e[3] for e in changes}
        if any('Reprocess' in t for t in kinds):
            kind='Reprocess + products' if any('products' in t for t in kinds) else 'Reprocess'
        else:kind=next(t for t in ['New observation','Added products','Baseline'] if t in kinds)
        if kind=='Baseline' and r.get('event'):continue
        r.update(event=kind,detected=now,affected=sum(e[3]!='Baseline' for e in changes) or len(changes))
    for name,(date,_,_) in state.items():
        r=rows[key(name)]
        r['filedate']=max(r.get('filedate',''),date)
    data.write_bytes(gzip.compress(json.dumps(state,separators=(',',':')).encode(),mtime=0))
    history=stage/'file_changes.csv'
    fresh=not history.exists()
    with history.open('a',newline='') as f:
        w=csv.writer(f)
        if fresh:w.writerow(['Detected UTC','Exposure','File set','Previous file date','File date','Status','New suffixes','Size changed suffixes','Exposure levels after hydration','Current set levels'])
        for k in sorted(events):
            for event in events[k]:w.writerow([now,k,*event])
    with closing(sqlite3.connect(stage/'inventory.sqlite3')) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS file_windows(a TEXT,b TEXT,PRIMARY KEY(a,b))')
        db.execute('INSERT OR IGNORE INTO file_windows VALUES (?,?)',(inv.stamp(start),inv.stamp(end)))
        db.executemany('INSERT OR REPLACE INTO exposures VALUES (?,?,?)',
            ((k,r['time'],json.dumps(r,sort_keys=True)) for k,r in rows.items()))
    inv.atomic(stage/'exposures.json',json.dumps(sorted(rows.values(),key=lambda r:(r['time'],r['key'])),separators=(',',':'))+'\n')
    inv.atomic(stage/'query.json',json.dumps([inv.stamp(start),inv.stamp(end),now]))
