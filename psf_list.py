"""Read a local snapshot and rank multi-filter sequences by UTC day."""
import csv, json, sqlite3
from pathlib import Path
from collections import Counter, defaultdict
from inventory import union, gaps, stamp, utc

root=Path(__file__).resolve().parent
import os
out=Path(os.environ.get('ROMAN_OUT',root/'postfocus')).resolve()
filters='F062 F087 F106 F129 F146 F158 F184 F213'.split()
a,b=map(lambda x:stamp(utc(x)),('2026-10-13',json.loads((out/'query.json').read_text())[1] if (out/'query.json').exists() else '2026-12-19'))
visits={x['visit_id']:x for x in json.loads((root.parent/'commissioning_inventory/public/visits.json').read_text())} if (root.parent/'commissioning_inventory/public/visits.json').exists() else {}
db=sqlite3.connect((out/'inventory.sqlite3').as_uri()+'?mode=ro',uri=True)
db.execute('BEGIN')
if db.execute("select 1 from sqlite_master where name='file_windows'").fetchone():
    missing=gaps(json.loads((out/'query.json').read_text())[0],b,union(db.execute('select a,b from file_windows')))
else:
    missing=gaps(a,b,union(db.execute('select a,b from covered')))
rows=[json.loads(r[0]) for r in db.execute('select payload from exposures where t>=? and t<? order by t,k',(a,b))]
db.close()
def save(name,header,data):
    with (out/(name+'.csv')).open('w',newline='') as f:
        w=csv.writer(f)
        w.writerow(header)
        w.writerows(data)
save('gaps',['start UTC','end exclusive'],missing)
groups=defaultdict(Counter)
coords=defaultdict(set)
details=[]
for x in rows:
    v=x['visit']
    day=x['time'][:10]
    key=(day,x['pid'],v[:10])
    m=visits.get(v,{})
    pos=(m.get('wfi_cen_ra',''),m.get('wfi_cen_dec',''))
    ok=x['mode']=='WFI_IMAGE' and x['guide']==['WIM'] and x['optical'] in filters
    details.append([x['time'],x['pid'],x['category'],x['key'],x['mode'],x['optical'],' '.join(x['guide']),len(x['scas']),' '.join(x['levels']),*pos,ok,x.get('filedate',''),x.get('event',''),x.get('detected',''),x.get('affected','')])
    if ok:
        groups[key][x['optical']]+=1
        coords[key].add(pos)
save('all',['UTC','PID','category','exposure','mode','filter','planned guide','SCAs','levels','visit RA','visit Dec','PSF candidate','Latest File Date UTC','Last change','Detected UTC','Affected file sets'],details)
rank=[]
for k,c in groups.items():
    pts=coords[k]
    center=next(iter(sorted(pts)))
    rank.append([*k,len(c),min(c.values()),*[c[f] for f in filters],*center,len(pts),'' if ('','') in pts else 'matched'])
rank.sort(key=lambda r:(-r[3],-r[4],r[0]))
save('psf',['UTC day','PID','visit prefix','filters','min per present filter',*filters,'sample RA','sample Dec','position entries','curated coordinates'],rank)
print(len(rows),len(set(x['visit'] for x in rows)),Counter(x['category'] for x in rows),missing[:3],Counter(r[3] for r in rank))
print(*rank[:6],sep='\n')
from math import radians, sin, cos, asin, sqrt, degrees
def distance(p,q):
    a,d=map(radians,map(float,p))
    b,e=map(radians,map(float,q))
    return degrees(2*asin(sqrt(min(1,sin((d-e)/2)**2+cos(d)*cos(e)*sin((a-b)/2)**2))))*60
summary=[]
for pid in sorted({x['pid'] for x in rows}):
    records=[x for x in rows if x['pid']==pid]
    image=[x for x in records if x['mode']=='WFI_IMAGE' and x['optical'] in filters]
    wim=[x for x in image if x['guide']==['WIM']]
    c=Counter(x['optical'] for x in wim)
    dates=sorted({r[0] for r in rank if r[1]==pid and r[3]==8})
    summary.append([pid,records[0]['category'],len(records),len(image),len(wim),len(c),*[c[f] for f in filters],len(dates),' '.join(dates)])
save('programs',['PID','category','exposures','imaging','WIM imaging','WIM filter count',*filters,'8-filter sequence dates','UTC dates'],summary)
compact=[]
for r in rank:
    k=tuple(r[:3])
    pts=coords[k]
    if len(groups[k])<5 or ('','') in pts or not all(all(p) for p in pts):continue
    ref=sorted(pts)[0]
    radius=max(distance(ref,p) for p in pts)
    if radius<=3:compact.append(r[:13]+[*ref,round(radius,4)])
for r in compact:
    dates=sorted({s[0] for s in compact if s[3]==8 and distance(r[13:15],s[13:15])<=3})
    r.extend([len(dates),' '.join(dates)])
save('compact',['UTC day','PID','prefix','filters','min per present filter',*filters,'reference RA','reference Dec','max offset arcmin','nearby 8-filter days','UTC dates'],compact)
print(len(summary),'PIDs',len(compact),'compact sequences')
