"""Refresh a staged copy and publish only after a complete successful query."""
import argparse, json, shutil, sys, tempfile
from pathlib import Path
from datetime import datetime, timezone, timedelta
import inventory as inv
from pointings import vector,center
from collections import defaultdict

ROOT=Path(__file__).resolve().parent
START=inv.utc('2026-10-13')
def interval(end,mode):
    if mode=='auto':
        mode='monthly' if end.day==1 else 'weekly' if end.weekday()==0 else 'daily'
    if mode=='monthly':
        start=end.replace(day=1)
        for _ in range(2):
            start=(start-timedelta(days=1)).replace(day=1)
        return max(START,start)
    return max(START,{'daily':end-timedelta(days=3),'weekly':end-timedelta(days=15),'full':START}[mode])

def update(stage,start,end):
    inv.COLS.extend(['program_title','ra','dec'])
    original=inv.collapse
    positions={}
    def enriched(raw):
        rows=original(raw)
        det=defaultdict(dict)
        for x in raw:
            m=inv.KEY.search(x['fileSetName'])
            det[m['visit']+'_'+m['seq']][m['sca']]=x
        for r in rows:
            group=det[r['key']]
            vs=[vector(x['ra'],x['dec']) for x in group.values() if x.get('ra')!=None and x.get('dec')!=None]
            title=next(iter(group.values()))['program_title']
            positions[r['key']]=[title,*(center(vs) if len(vs)==18 else (None,None))]
        return rows
    inv.collapse=enriched
    sys.argv=['inventory','--out',str(stage),'--start',start.isoformat(),'--end',end.isoformat(),'--workers','4']
    if inv.main():raise RuntimeError('Query failed. Snapshot unchanged.')
    rows=json.loads((stage/'exposures.json').read_text())
    days=defaultdict(dict)
    for r in rows:
        if r['key'] in positions:days[r['time'][:10]][r['key']]=positions[r['key']]
    (stage/'centers').mkdir(exist_ok=True)
    for day,data in days.items():inv.atomic(stage/'centers'/(day+'.json'),json.dumps(data))
    inv.atomic(stage/'query.json',json.dumps([inv.stamp(start),inv.stamp(end),inv.stamp(datetime.now(timezone.utc))]))

def publish(stage,out):
    import csv, os, subprocess, sqlite3
    from pointings import build,export,fields
    start,end,updated=json.loads((stage/'query.json').read_text())
    rows=json.loads((stage/'exposures.json').read_text())
    old=json.loads((out/'exposures.json').read_text()) if (out/'exposures.json').exists() else []
    before={x['key']:x for x in old}
    after={x['key']:x for x in rows}
    with sqlite3.connect(stage/'inventory.sqlite3') as db:
        cover=inv.union(db.execute('SELECT a,b FROM covered'))
    if inv.gaps(inv.stamp(START),end,cover) or not rows or rows[-1]['time']>=end:
        raise ValueError('Incomplete coverage or inconsistent end date')
    status=dict(updated=updated,cutoff=inv.stamp(inv.utc(end)-timedelta(days=7)),
                new=len(after.keys()-before.keys()),absent=len(before.keys()-after.keys()),
                changed=sum(after[k]!=before[k] for k in after.keys() & before.keys()))
    bundle=build(rows,stage)
    export(bundle,stage)
    catalog,mapping=fields(bundle,rows)
    with (stage/'fields.csv').open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.writer(f)
        w.writerow(['PID','Name','Field','Center RA Dec','Visits','Exposures','UTC days','8-filter days across field','Elements','First','Last','Dates','Groups'])
        for p in catalog:
            for field in p[-1]:w.writerow([*p[:2],*field[:-1],' '.join(g[0] for g in field[-1])])
    subprocess.run([sys.executable,'-B',str(ROOT/'psf_list.py')],env=dict(os.environ,ROMAN_OUT=str(stage.resolve())),check=True)
    inv.atomic(stage/'status.json',json.dumps(status))
    inv.atomic(stage/'index.html',inv.render(rows,cover,(start,end),bundle,status))
    print(status,len(catalog),len(set(mapping.values())),len(rows))
    if out.exists():
        backup=out.parent/('.previous-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%f'))
        out.rename(backup)
        try:stage.rename(out)
        except Exception:
            backup.rename(out)
            raise
    else:stage.rename(out)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--mode',choices=['auto','daily','weekly','monthly','full'],default='auto')
    p.add_argument('--end',type=inv.utc,default=datetime.now(timezone.utc).replace(hour=0,minute=0,second=0,microsecond=0))
    p.add_argument('--stage-only',type=Path)
    args=p.parse_args()
    out=ROOT/'postfocus'
    start=interval(args.end,args.mode)
    if not (out/'inventory.sqlite3').exists():start=START
    if args.end!=args.end.replace(hour=0,minute=0,second=0,microsecond=0) or args.end<=START:
        p.error('Use a UTC midnight after 2026-10-13')
    if args.stage_only:
        shutil.copytree(out,args.stage_only)
        update(args.stage_only,start,args.end)
    else:
        import sqlite3
        if out.exists() and (out/'inventory.sqlite3').exists():
            with sqlite3.connect(out/'inventory.sqlite3') as db:
                latest=db.execute('SELECT MAX(b) FROM covered').fetchone()[0]
            if latest:start=min(start,inv.utc(latest))
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            stage=Path(tmp)/'snapshot'
            if out.exists():shutil.copytree(out,stage)
            else:stage.mkdir()
            update(stage,start,args.end)
            publish(stage,out)
