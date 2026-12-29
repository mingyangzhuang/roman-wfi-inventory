#!/usr/bin/env python3
"""Build an offline Roman WFI inventory from public MAST detector metadata."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from html import escape
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import sys

URL = 'https://mast.stsci.edu/search/roman_wfi/api/v0.1/search'
FORM = 'https://mast.stsci.edu/search/ui/#/roman_wfi'
COLS = ('fileSetName program program_category visit_id observation exposure_start_time '
        'exposure_type optical_element pa_v3 guide_mode productLevel access').split()
KEY = re.compile(r'(?P<visit>\d{19})_(?P<seq>\d{4})_wfi(?P<sca>0[1-9]|1[0-8])(?:_|$)', re.I)
PAGE = 2000

def utc(s):
    t = datetime.fromisoformat(s.replace('Z', '+00:00'))
    return (t.replace(tzinfo=timezone.utc) if t.tzinfo is None else t.astimezone(timezone.utc))

def stamp(t):
    return t.strftime('%Y-%m-%dT%H:%M:%S.%fZ')

def fetch(a, b, offset):
    interval = f'{a:%Y-%m-%d %H:%M:%S}..{b:%Y-%m-%d %H:%M:%S}'
    payload = dict(conditions=[{'dataset_category':'detector'}, {'access':'PUBLIC'},
                               {'exposure_start_time':interval}],
                   select_cols=COLS, sort_by=['fileSetName'], limit=PAGE,
                   offset=offset, skip_count=True)
    raw = subprocess.check_output(
        ['/usr/bin/curl','-fsS','--connect-timeout','10','--max-time','35',URL,
         '-H','Content-Type: application/json','-d',json.dumps(payload)])
    answer = json.loads(raw)
    if not isinstance(answer.get('results'),list) or answer.get('messages'):
        raise ValueError(f'Unexpected MAST response: {str(answer)[:350]}')
    return answer['results']

def search(a,b, query=fetch):
    """Use internally inclusive MAST ranges and locally half-open intervals."""
    try:
        page = query(a,b,0)
    except (subprocess.SubprocessError,TimeoutError):
        if b-a <= timedelta(minutes=15):
            page = query(a,b,0)
        else:
            mid = a+timedelta(seconds=int((b-a).total_seconds())//2)
            return search(a,mid,query)+search(mid,b,query)
    if len(page) >= PAGE and b-a > timedelta(minutes=15):
        mid = a+timedelta(seconds=int((b-a).total_seconds())//2)
        return search(a,mid,query)+search(mid,b,query)
    out, seen = [], set()
    offset = 0
    while True:
        for r in page:
            identity = str(r.get('ArchiveFileID') or r['fileSetName'])
            if identity in seen:
                raise ValueError(f'MAST pagination repeated dataset {identity}; window not committed')
            seen.add(identity)
            if a <= utc(r['exposure_start_time']) < b:
                out.append(r)
        if len(page)<PAGE:
            return out
        offset += len(page)
        page = query(a,b,offset)

def collapse(rows):
    work = {}
    for r in rows:
        name = r['fileSetName']
        m = KEY.search(name)
        if not m or m['visit'] != str(r['visit_id']).zfill(19) or int(m['visit'][:5]) != int(r['program']):
            raise ValueError(f'Unrecognized detector identity: {name}')
        k = f"{m['visit']}_{m['seq']}"
        obs = r.get('observation')
        item = dict(key=k, time=stamp(utc(r['exposure_start_time'])), visit=m['visit'],
                    pid=int(r['program']), category=r.get('program_category') or 'Unknown',
                    obs=int(obs) if obs not in ('',None) else int(m['visit'][13:16]),
                    optical=r.get('optical_element') or 'Unknown', mode=r.get('exposure_type') or 'Unknown')
        g = work.setdefault(k, (item, set(), set(), set(), set()))
        if g[0] != item:
            raise ValueError(f'Conflicting exposure metadata for {k}: {g[0]} vs {item}')
        g[1].add(m['sca'])
        g[2].update(re.findall(r'\d+',str(r.get('productLevel') or '')))
        if r.get('guide_mode'):
            g[3].add(str(r['guide_mode']))
        if r.get('pa_v3') not in ('',None):
            g[4].add(round(float(r['pa_v3']),5))
    return [dict(item, scas=sorted(scas), levels=sorted(levels), guide=sorted(guide), pa=sorted(pa))
            for item,scas,levels,guide,pa in sorted(work.values(),key=lambda g:(g[0]['time'],g[0]['key']))]

def atomic(path,s):
    tmp=path.with_suffix(path.suffix+'.tmp')
    tmp.write_text(s,encoding='utf-8')
    tmp.replace(path)

def union(windows):
    out=[]
    for a,b in sorted(windows):
        if out and a <= out[-1][1]:
            out[-1]=(out[-1][0],max(b,out[-1][1]))
        else:
            out.append((a,b))
    return out

def gaps(a,b,covered):
    out=[]
    for x,y in covered:
        if y<=a or x>=b:
            continue
        if x>a:
            out.append((a,x))
        a=max(a,y)
    return out+([(a,b)] if a<b else [])

def windows(a,b,hours):
    while a<b:
        z=min(a+timedelta(hours=hours),b)
        yield a,z
        a=z

def render(rows,cover,requested,bundle=None,status=None):
    counts=Counter(x['category'] for x in rows)
    unique=Counter(dict((x['pid'],x['category']) for x in rows).values())
    visits=len({x['visit'] for x in rows})
    coverage='; '.join(f'{a} → {b}' for a,b in cover) or 'No successful windows'
    missing=gaps(*requested,cover)
    gap_text='; '.join(f'{a} → {b}' for a,b in missing) or 'None in requested window'
    compact=[[x['time'],x['pid'],x['category'],x['obs'],x['visit'],x['key'][-4:],x['optical'],x['mode'],
              ', '.join(x['guide']) or 'Unknown', ', '.join(map(str,x['pa'])) or '—',
              len(x['scas']), ', '.join(x['levels']) or '—'] for x in rows]
    if bundle is None:
        from pointings import build
        bundle=build(rows,Path(__file__).parent/'output')
    from pointings import fields
    programs,mapping=fields(bundle,rows)
    status=status or {}
    cutoff=status.get('cutoff','9999')
    for r,label in zip(compact,bundle[1]):
        r.extend([label,mapping[label],'Provisional' if r[0]>=cutoff else ''])
    for r,x in zip(compact,rows):
        r.extend([x.get('filedate',''),x.get('event',''),x.get('detected',''),x.get('affected','')])
    info=''
    if status:
        current=Counter(x.get('event') for x in rows if x.get('detected')==status['updated'])
        buttons=''.join(f'<button data-kind="{kind}" class="c{i}">{title} <b>{sum(n for k,n in current.items() if k and kind in k):,}</b></button>' for i,(kind,title) in enumerate([('New observation','New observations'),('Reprocess','Likely reprocessed'),('products','Added products'),('Baseline','Baseline')]))
        info=f"""<p>Last updated UTC <time id="run">{escape(status['updated'])}</time> · Latest exposure {escape(rows[-1]['time'])}</p>
        <div class="changes"><strong>File Date · {status['file_start'][:10]} to {status['file_end'][:10]} UTC (end exclusive)</strong>
        <p>{buttons}</p>Choose a count to see this refresh. An exposure can have both reprocessing and new products.
        <details><summary>How changes are classified</summary>New observations are new exposure IDs. New filenames on a known detector are added products. A later file-set date with no new products, or a size change for the same filename, suggests reprocessing. MAST reports a date for the detector set, not every product. Baseline marks first checks of previously known exposures. Blank dates have not yet been checked. No change is counted for a repeat scan. Dates shown are the latest tracked per exposure. <a href="file_changes.csv">Download file history (CSV)</a></details></div>
        <p class="warn">Provisional from {cutoff[:10]} UTC · Recent observations may still be processing.</p>"""
    catalog=json.dumps(programs).replace('<',r'\u003c')
    data=json.dumps(compact,separators=(',',':'),ensure_ascii=True).replace('<',r'\u003c')
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Roman WFI Public MAST Inventory</title>
<style>
body{{font:15px system-ui;background:#edf3f8;color:#14273c;margin:0}}main{{max-width:1450px;margin:auto;padding:22px}}
section,header{{padding:18px;background:white;border:1px solid #cfdae6;border-radius:10px;margin:0 0 12px}}
h1,h2,p{{margin:0 0 9px}}h1{{font-size:clamp(1.5rem,4vw,2.25rem)}} small{{color:#38526d}}label{{display:inline-block;margin:4px 15px 8px 0}}
.scroll{{max-height:62vh;overflow:auto}}table{{border-collapse:collapse;width:100%}}th,td{{padding:7px 9px;border-bottom:1px solid #dae5ed;text-align:left;white-space:nowrap}}
thead th{{background:#e7eff7;position:sticky;top:0}}tbody tr:nth-child(even){{background:#f8fbfd}}
select,input,button{{font:inherit}}button{{cursor:pointer}} summary{{cursor:pointer}} .warn{{color:#8a4112}}
#programs td{{white-space:normal;line-height:1.45}}#programs>tr>td:nth-child(2){{min-width:180px;font-weight:600}}#programs td:last-child{{min-width:170px}}#programs td:nth-child(3){{min-width:152px}}
#programs .panel{{background:#eef6fb;padding:12px}}.panel table{{background:white}}.panel th{{position:sticky;top:0}}#programs .panel td:nth-child(3){{min-width:0}}#programs button,#clear{{color:#065780;background:#edf6fc;border:1px solid #b0d1e4;border-radius:5px;padding:5px 8px;cursor:pointer}}#programs button:hover{{background:#d4ecfc}}#programs tr:hover>td{{background:#f1f8fc}}
.changes{{border-top:1px solid #cfdae6;padding:14px 0 6px}}.changes button,.badge{{padding:7px 10px;border:0;border-radius:6px;font-size:14px;font-weight:600}}.changes button{{cursor:pointer;margin:9px 8px 0 0}}.changes button:hover{{outline:2px solid #4682a9}}.changes b{{padding-left:10px;font-size:18px}}.c0{{color:#106444;background:#d5f4e6}}.c1{{color:#843c05;background:#ffebcd}}.c2{{color:#184998;background:#e0edff}}.c3{{color:#465469;background:#edf0f6}}
</style><main><header><h1>Roman WFI Public MAST Inventory</h1>{info}
<p><b>{len(set(x['pid'] for x in rows)):,} programs · {visits:,} visits · {len(rows):,} exposures</b></p>
<p>{escape(' · '.join(f'{k}: {unique[k]} PIDs / {counts[k]:,} exposures' for k in sorted(counts)))}</p>
<p>Source: <a href="{FORM}">MAST WFI Search</a>. Public detector datasets only; no preselected PID or category. SCA products are collapsed into exposures.</p>
<details><summary>{'File Date queries' if status else 'UTC coverage'} (end exclusive)</summary><p>{escape(coverage)}</p></details>
<p class="warn">Gaps in latest requested window: {escape(gap_text)}.</p>
<small>Guide mode is a planned configuration, not proof of guiding performance. DEFO modes flag configured defocus; other records are not certified in focus. PA is spacecraft V3.</small></header>
{Path(__file__).with_name('sky.html').read_text()}
<section><h2>Programs</h2><p>Choose a PID or expand its fields, then inspect 3′ groups to filter exposures. The center shown is the largest sky field.</p>
<label>Find program <input id="findProgram" placeholder="PID, name or filter"></label>
<details><summary>Pointing groups and 8-filter days</summary>
<p>Approximate RA and Dec in degrees. Within each PID, 3′ groups join the closest field seed within 1°. Field-wide filter counts can combine different pointings. Use 3′ groups for PSF comparisons. Each exposure joins the nearest existing seed within 3 arcmin, or starts a new group. Centers are spherical means. Visits can span groups. Internal calibrations and missing coordinates are listed separately.</p>
<p>Centers use the mean of 18 MAST detector positions corrected for the focal-plane offset using PA V3 and STScI commissioning visits. Groups indicate nearby directions, not identical sky coverage.</p>
<p>An 8-filter day has all eight imaging filters in WIM configuration in this group on one UTC date. Expand a nonzero count to see dates. Counts beside elements are exposures.</p></details><div class="scroll"><table><thead><tr><th>PID</th><th>Name</th><th>Pointing center · RA, Dec</th><th>Category</th><th>Visits</th><th>Exposures</th><th>Days</th><th>UTC range</th><th>Optical elements</th></tr></thead><tbody id="programs"></tbody></table></div></section>
<section><h2>Exposures</h2><b id="selection">All programs</b> <button id="clear">Clear filters</button><br>
<label>Search <input id="q" type="search" placeholder="PID, Obs, filter, date…"></label>
<label>Category <select id="category"><option value="">All</option></select></label>
<label>Guide configuration <select id="guide"><option value="">All</option><option value="nominal">WIM / WSM only</option><option value="defo">DEFO flagged</option><option value="none">NONE / unknown</option></select></label>
<label>Last change <select id="event"><option value="">All</option><option>New observation</option><option value="Reprocess">Likely reprocessed</option><option value="products">Added products</option><option>Baseline</option></select></label>
<label><input type="checkbox" id="latest"> This refresh only</label>
<label>Order <select id="order"><option value="time">Exposure start ↓</option><option value="file">File Date ↓</option><option value="detected">Change detected ↓</option><option value="obs">PID / Obs / Visit</option></select></label>
<p><button id="prev">Previous</button> <button id="next">Next</button> <span id="status" role="status"></span></p>
<div class="scroll"><table><thead><tr><th>Last change</th><th>File Date UTC</th><th>Start UTC</th><th>PID</th><th>Category</th><th>Obs</th><th>Visit</th><th>Exposure</th><th>Optical</th><th>Mode</th><th>Guide mode</th><th>PA V3 °</th><th>SCAs</th><th>Levels</th><th>Group</th><th>Field</th><th>Status</th><th>Detected UTC</th><th>Sets</th></tr></thead><tbody id="exposures"></tbody></table></div>
</section></main>
<script id="catalog" type="application/json">{catalog}</script><script id="data" type="application/json">{data}</script>
<script>
const el=id=>document.getElementById(id), all=JSON.parse(el('data').textContent), cats=new Set();
for(const r of all){{cats.add(r[2]); }}
for(const c of [...cats].sort())el('category').add(new Option(c,c));
let pid=null,page=0; const size=150;
{Path(__file__).with_name('programs.js').read_text()}
function draw(){{
 const terms=el('q').value.trim().toLowerCase().split(/\\s+/), cat=el('category').value,g=el('guide').value;
 const filtered=all.filter(r=>{{const modes=r[8].split(', ');return (!skyMatch||skyMatch(r))&&(!el('event').value||r[16].includes(el('event').value))&&(!el('latest').checked||r[17]===el('run')?.textContent)&&(pid===null||r[1]===pid)&&(group===null||r[12]===group||r[13]===group)&&(!cat||r[2]===cat)
 &&(!g||(g==='nominal'?modes.every(m=>['WIM','WSM'].includes(m)):g==='defo'?modes.some(m=>m.startsWith('DEFO')):modes.some(m=>['NONE','Unknown'].includes(m))))
 &&terms.every(v=>r.join(' ').toLowerCase().includes(v));}});
 const sortIndex=el('order').value==='file'?15:el('order').value==='detected'?17:0;
 filtered.sort((a,b)=>el('order').value==='obs'?(a[1]-b[1]||a[3]-b[3]||a[4].localeCompare(b[4])||a[5].localeCompare(b[5])):b[sortIndex].localeCompare(a[sortIndex])||b[0].localeCompare(a[0]));
 const max=Math.max(0,Math.ceil(filtered.length/size)-1);page=Math.min(max,Math.max(0,page));
 const tbody=el('exposures');tbody.replaceChildren();for(const r of filtered.slice(page*size,(page+1)*size)){{const tr=tbody.insertRow();const tag=tr.insertCell();tag.textContent=r[16].replace('Reprocess','Likely reprocessed')||'—';
 if(r[16])tag.className='badge '+(r[16].startsWith('Reprocess')?'c1':r[16]==='Added products'?'c2':r[16]==='Baseline'?'c3':'c0');
 for(const c of [r[15]||'—',...r.slice(0,15),r[17],r[18]])tr.insertCell().textContent=c;}}
 el('prev').disabled=page===0;el('next').disabled=page===max;
 el('status').textContent=filtered.length.toLocaleString()+' exposures · page '+(page+1)+' / '+(max+1);
}}
el('q').oninput=()=>{{page=0;draw();}};for(const i of ['category','guide','order','event','latest'])el(i).onchange=()=>{{page=0;draw();}};
el('prev').onclick=()=>{{page--;draw();}};el('next').onclick=()=>{{page++;draw();}};draw();
</script><script>
{Path(__file__).with_name('sky.js').read_text()}
</script></html>"""

def main():
    p=argparse.ArgumentParser(description=__doc__)
    today=datetime.now(timezone.utc).replace(hour=0,minute=0,second=0,microsecond=0)
    p.add_argument('--start',type=utc,default=today-timedelta(days=3))
    p.add_argument('--end',type=utc,default=today,help='exclusive UTC date/time')
    p.add_argument('--hours',type=int,default=6,help='initial query-window size')
    p.add_argument('--workers',type=int,choices=[1,2,3,4],default=2)
    p.add_argument('--missing-only',action='store_true',help='only fill previously unqueried windows; default refreshes, catching later ingest')
    p.add_argument('--out',type=Path,default=Path(__file__).resolve().parent/'output')
    args=p.parse_args()
    if args.start>=args.end or args.hours<1 or any(t.microsecond for t in (args.start,args.end)):
        p.error('Use start < end, window size >= 1 hour, and whole-second UTC endpoints.')
    args.out.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(args.out/'inventory.sqlite3')
    db.executescript('CREATE TABLE IF NOT EXISTS exposures(k TEXT PRIMARY KEY,t TEXT NOT NULL,payload TEXT NOT NULL);'
                     'CREATE INDEX IF NOT EXISTS exposure_time ON exposures(t);'
                     'CREATE TABLE IF NOT EXISTS covered(a TEXT,b TEXT,PRIMARY KEY(a,b));')
    requested=(stamp(args.start),stamp(args.end))
    scope=gaps(*requested,union(db.execute('SELECT a,b FROM covered'))) if args.missing_only else [requested]
    bounds=[w for a,b in scope for w in windows(utc(a),utc(b),args.hours)]
    def run(bounds):
        a,b=bounds
        try:
            raw=search(a,b)
            return a,b,len(raw),collapse(raw),None
        except Exception as err:
            return a,b,0,[],str(err) or type(err).__name__
    failures=0
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for a,b,n,result,error in pool.map(run,bounds):
            x,y=stamp(a),stamp(b)
            if error is not None:
                print(f'FAILED {x} … {y}: {error}',file=sys.stderr,flush=True);failures+=1;continue
            new_items={v['key']:json.dumps(v,sort_keys=True) for v in result}
            old_items=dict(db.execute('SELECT k,payload FROM exposures WHERE t>=? AND t<?',(x,y)))
            with db:
                db.execute('DELETE FROM exposures WHERE t>=? AND t<?',(x,y))
                db.executemany('INSERT OR REPLACE INTO exposures VALUES (?,?,?)',
                               ((v['key'],v['time'],new_items[v['key']]) for v in result))
                db.execute('INSERT OR IGNORE INTO covered VALUES (?,?)',(x,y))
            print(f'{x} … {y}: {n} detector rows → {len(result)} exposures; '
                  f'{len(new_items.keys()-old_items.keys())} new, '
                  f'{sum(old_items[k]!=new_items[k] for k in old_items.keys() & new_items.keys())} changed, '
                  f'{len(old_items.keys()-new_items.keys())} absent',flush=True)
    rows=[json.loads(v) for v, in db.execute('SELECT payload FROM exposures ORDER BY t,k')]
    cover=union(db.execute('SELECT a,b FROM covered'))
    db.close()
    if not failures:
        atomic(args.out/'exposures.json',json.dumps(rows,ensure_ascii=False,separators=(',',':'))+'\n')
        from pointings import build, export
        bundle=build(rows,args.out)
        export(bundle,args.out)
        atomic(args.out/'index.html',render(rows,cover,requested,bundle))
    print(f'{len({v["pid"] for v in rows})} programs; {len({v["visit"] for v in rows})} visits; '
          f'{len(rows)} exposures; {failures} failed windows; '
          + ('kept last HTML/JSON' if failures else f'report: {args.out / "index.html"}'),flush=True)
    return bool(failures)

if __name__ == '__main__':
    sys.exit(main())

