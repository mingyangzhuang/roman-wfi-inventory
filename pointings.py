"""Build offline program and pointing summaries from cached MAST detector centroids."""
from collections import Counter, defaultdict
import csv, json, math
from pathlib import Path


def vector(a,d):
    a,d=map(math.radians,(a,d))
    return math.cos(a)*math.cos(d),math.sin(a)*math.cos(d),math.sin(d)

def center(vecs):
    x,y,z=map(sum,zip(*vecs))
    return math.degrees(math.atan2(y,x))%360, math.degrees(math.atan2(z,math.hypot(x,y)))

def summary(rows):
    days=defaultdict(set)
    elements=Counter()
    for x in rows:
        d=x['time'][:10]
        days[d]
        elements[x['optical']]+=1
        if x['mode']=='WFI_IMAGE' and x['guide']==['WIM']:
            days[d].add(x['optical'])
    full=[d for d,s in days.items() if set('F062 F087 F106 F129 F146 F158 F184 F213'.split())<=s]
    return [len({x['visit'] for x in rows}),len(rows),len(days),len(full),
            ' · '.join(f'{k} ×{v}' for k,v in sorted(elements.items())),
            min(days),max(days),' '.join(full)]

def corrected(a,d,pa):
    # Approximate inverse offset in arcmin, calibrated on matched commissioning visits.
    p=math.radians(pa)
    east=-(3.41*math.cos(p)-1.96*math.sin(p))
    north=3.41*math.sin(p)+1.96*math.cos(p)
    theta=math.atan2(east,north)
    radius=math.radians(math.hypot(east,north)/60)
    dec=math.radians(d)
    dest=math.asin(math.sin(dec)*math.cos(radius)+math.cos(dec)*math.sin(radius)*math.cos(theta))
    da=math.atan2(math.sin(theta)*math.sin(radius)*math.cos(dec),math.cos(radius)-math.sin(dec)*math.sin(dest))
    return (a+math.degrees(da))%360,math.degrees(dest)

def build(rows,out):
    data={}
    for f in sorted((out/'centers').glob('*.json')):
        data.update(json.loads(f.read_text()))

    programs=defaultdict(list)
    for i,r in enumerate(rows):programs[r['pid']].append((i,r))
    result=[]
    labels=['']*len(rows)
    for pid,items in sorted(programs.items()):
        names=set()
        groups=[]
        for i,r in items:
            title,a,d=data.get(r['key'],(None,None,None))
            if title:names.add(title)
            if a is not None and r['pa'] and max(r['pa'])-min(r['pa'])<0.1:
                a,d=corrected(a,d,sum(r['pa'])/len(r['pa']))
            else:
                a=None
            internal=r['mode'] in ('WFI_FLAT','WFI_IM_DARK','WFI_SP_DARK','WFI_LOLO')
            tag='Internal calibration' if internal else 'Unknown' if a is None else ''
            v=None if tag else vector(a,d)
            dist,j=min(((math.dist(v,g[1][0]) if v else 0,j) for j,g in enumerate(groups) if g[0]==tag),default=(99,None))
            if dist>2*math.sin(math.radians(3/60)/2):
                j=len(groups)
                groups.append((tag,[],[]))
            groups[j][1].append(v)
            groups[j][2].append((i,r))
        sub=[]
        for n,(tag,vs,pairs) in enumerate(sorted(groups,key=lambda g:-len(g[2])),1):
            code=f'{pid}-{n:02}'
            for i,_ in pairs:labels[i]=code
            pos=tag
            if not tag:
                a,d=center(vs)
                pos=f'{a:.4f}°, {d:+.4f}°'
            sub.append([code,pos,*summary([r for i,r in pairs])])
        main=next((s[1] for s in sub if '°' in s[1]),sub[0][1])
        result.append([pid,' / '.join(sorted(names)) or 'Unknown',main,items[0][1]['category'],*summary([x for _,x in items]),sub])
    return result,labels

def export(bundle,out):
    programs,labels=bundle
    header=['Visits','Exposures','UTC days','8-filter WIM days','Optical elements','First UTC','Last UTC','8-filter UTC dates']
    for name,cols,records in [
        ('program_centers',['PID','Name','Largest sky group RA Dec','Category',*header],[r[:-1] for r in programs]),
        ('pointing_groups',['PID','Name','Group','Center RA Dec',*header],[[*r[:2],*s] for r in programs for s in r[-1]])]:
        with (out/(name+'.csv')).open('w',newline='',encoding='utf-8-sig') as f:
            w=csv.writer(f)
            w.writerow(cols)
            w.writerows(records)

def fields(bundle,rows):
    programs,labels=bundle
    by_group=defaultdict(list)
    for label,r in zip(labels,rows):by_group[label].append(r)
    mapping={}
    catalog=[]
    for program in programs:
        clusters=[]
        for s in program[-1]:
            pos=s[1]
            v=vector(*map(float,pos.replace('°','').split(','))) if '°' in pos else None
            dist,j=min(((math.dist(v,c[0]),j) for j,c in enumerate(clusters) if v and c[0]),default=(99,None))
            if dist>2*math.sin(math.radians(.5)):
                j=len(clusters)
                clusters.append((v,[],[],[]))
            _,vs,members,items=clusters[j]
            members.append(s)
            items.extend(by_group[s[0]])
            if v:vs.extend([v]*s[3])
        sub=[]
        for n,(_,vs,members,items) in enumerate(sorted(clusters,key=lambda c:-len(c[3])),1):
            code=f'{program[0]}-F{n:02}'
            for s in members:mapping[s[0]]=code
            pos=members[0][1]
            if vs:
                a,d=center(vs)
                pos=f'{a:.4f}°, {d:+.4f}°'
            sub.append([code,pos,*summary(sorted(items,key=lambda x:x['time'])),members])
        main=next((s[1] for s in sub if '°' in s[1]),sub[0][1])
        catalog.append([*program[:2],main,*program[3:-1],sub])
    return catalog,mapping
