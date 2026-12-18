"""Evidence-aware procedure for OSM open platform-axis (not platform-face) geometry."""
import math,json,runpy,collections
from pathlib import Path
from shapely import from_wkb
from shapely.geometry import Point,LineString
from shapely.ops import transform
P=Path(__file__).resolve().parent;g=runpy.run_path(str(P/'apply-dated-reuse.py')); db=g['opened'](g['CAN'])
from frontier_exact import sources,rail_rows
gs,_=sources(db)
ox,oy=114.3748,23.1832; dx=111195*math.cos(math.radians(oy))
def metres(x,y,z=None): return ((x-ox)*dx,(y-oy)*111195)
gbox=(114.37222,23.18110,114.37712,23.18540)
rails={}
for id,wkb in rail_rows(db,gbox):
 row=db.execute("""select a.source_ref,a.class,a.status,s.tags,e.meters,e.forward,e.reverse from entity a join edge e using(id)
                   join source_object s on s.ref=a.source_ref where a.id=?""",[id]).fetchone()
 if not row or row[2]!='operating' or row[4]<50:continue
 rails[id]=(transform(metres,from_wkb(bytes(wkb))),row)
def glob(x,y):return (x/dx+ox,y/111195+oy)
def pick_side(mid,dx0,dy0,sgn,cross):
    arr=[]
    for id,(L,rr) in rails.items():
       loc=L.intersection(cross)
       if loc.geom_type=='Point': vv=[loc]
       elif loc.geom_type=='MultiPoint': vv=list(loc.geoms)
       else:continue
       for v in vv:
        p=(v.x-mid.x)*dx0+(v.y-mid.y)*dy0
        if p*sgn<=.2:continue
        f=L.project(v,normalized=True)
        x=L.interpolate(max(0,f-.01),normalized=True); z=L.interpolate(min(1,f+.01),normalized=True)
        d=math.hypot(z.x-x.x,z.y-x.y)
        if not d:continue
        cos=min(1.,abs(((z.x-x.x)*(-dy0)+(z.y-x.y)*dx0)/d))
        arr.append((abs(p),id,f,math.degrees(math.acos(cos))))
    return min(arr,default=None)
res=[]
for w in range(1504509810,1504509815):
 ref=f'osm:way:{w}';q=db.execute("""select o.tags,g.wgs84_wkb from source_object o join entity a on a.source_ref=o.ref
     join geometry g on g.entity_id=a.id where o.ref=?""",[ref]).fetchone()
 tags=json.loads(q[0]); h=transform(metres,from_wkb(bytes(q[1]))); assert h.geom_type=='LineString' and not h.is_ring and tags['operator']=='中国铁路广州局集团有限公司'
 shots=[]
 for frac in (.30,.35,.40,.45,.50,.55,.60,.65,.70):
    z=h.interpolate(frac,normalized=True);a=h.interpolate(frac-.018,normalized=True);b=h.interpolate(frac+.018,normalized=True)
    d=math.hypot(a.x-b.x,a.y-b.y); vx,vy=(b.y-a.y)/d,(a.x-b.x)/d
    cross=LineString([(z.x-16*vx,z.y-16*vy),(z.x+16*vx,z.y+16*vy)])
    l,r=(pick_side(z,vx,vy,s,cross) for s in (-1,1));sh=dict(axis_fraction=frac,left=l,right=r)
    sh['symmetric_candidate']=bool(l and r and l[1]!=r[1] and 4<=l[0]<=9.5 and 4<=r[0]<=9.5 and max(l[3],r[3])<8
       and all(rails[e][1][1] in ('high_speed','siding','yard') for e in (l[1],r[1])))
    shots.append(sh)
 groups=collections.defaultdict(list)
 for sh in shots:
    if sh['symmetric_candidate']:groups[(sh['left'][1],sh['right'][1])].append(sh)
 for group,seq in groups.items():
    if len(seq)<5:continue
    pick=seq[len(seq)//2]
    out=dict(face_axis=ref,platform_refs=tags['ref'],n_cross_sections=len(seq),geometry_measurement='actual mapped faces absent; use two adjacent directed tracks and open rail-platform line as evidence only',
            sides=[])
    for side,k in (('left',pick['left']),('right',pick['right'])):
     off,id,f,ang=k; rr=rails[id][1]
     out['sides'].append(dict(side=side,edge=id,source=rr[0],class_raw=rr[1],frac=f,side_distance=off,
                               relative_heading_deg=ang,directions=[bool(rr[5]),bool(rr[6])]))
    res.append(out)
 print(ref,tags['ref'],[(len(s),[rails[e][1][0] for e in k]) for k,s in groups.items()],flush=True)
out=P/'R228-huizhou-national-platform-axis-candidates.json'
with out.open('x',encoding='utf8') as f:
 f.write(g['js'](dict(graph=g['graph_sig'](),strict_passenger_bearing_proof=False,formal_writes=0,rows=res)))
