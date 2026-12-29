"""Refresh a staged copy and publish only after a complete successful query."""
import argparse, json, shutil, sys, tempfile
from pathlib import Path
from datetime import datetime, timezone, timedelta
import inventory as inv
from contextlib import closing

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

from filedates import update

def publish(stage,out,existing=None):
    import csv, os, subprocess, sqlite3
    from pointings import build,export,fields
    start,end,updated=json.loads((stage/'query.json').read_text())
    rows=json.loads((stage/'exposures.json').read_text())
    old=json.loads((out/'exposures.json').read_text()) if (out/'exposures.json').exists() else []
    before={x['key']:x for x in old}
    after={x['key']:x for x in rows}
    with closing(sqlite3.connect(stage/'inventory.sqlite3')) as db:
        cover=inv.union(db.execute('SELECT a,b FROM file_windows'))
    if inv.gaps(start,end,cover) or not rows or rows[-1]['time']>=end:
        raise ValueError('Incomplete coverage or inconsistent end date')
    status=dict(updated=updated,cutoff=inv.stamp(inv.utc(end)-timedelta(days=7)),
                new=len(after.keys()-before.keys()),absent=len(before.keys()-after.keys()),
                changed=sum(r.get("detected")==updated and r.get("event") not in ("Baseline","New observation") for r in rows),file_start=start,file_end=end)
    if existing is not None:
        if (existing['updated'],existing['file_start'],existing['file_end'])!=(updated,start,end):
            raise ValueError('Published status and inventory-state disagree')
        status=existing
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
    p.add_argument('--mode',choices=['auto','daily','weekly','monthly','full','render'],default='auto')
    p.add_argument('--end',type=inv.utc,default=datetime.now(timezone.utc).replace(hour=0,minute=0,second=0,microsecond=0))
    p.add_argument('--stage-only',type=Path)
    args=p.parse_args()
    out=ROOT/'postfocus'
    start=START if args.mode=="render" else interval(args.end,args.mode)
    if not (out/'inventory.sqlite3').exists():p.error('Restore the inventory-state snapshot first')
    if args.end!=args.end.replace(hour=0,minute=0,second=0,microsecond=0) or args.end<=START:
        p.error('Use a UTC midnight after 2026-10-13')
    if args.stage_only:
        shutil.copytree(out,args.stage_only)
        update(args.stage_only,start,args.end)
    else:
        if (out/'query.json').exists():
            start=min(start,inv.utc(json.loads((out/'query.json').read_text())[1]))
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            stage=Path(tmp)/'snapshot'
            if out.exists():shutil.copytree(out,stage)
            else:stage.mkdir()
            if args.mode=='render':
                publish(stage,out,json.loads((out/'status.json').read_text()))
            else:
                update(stage,start,args.end)
                publish(stage,out)
