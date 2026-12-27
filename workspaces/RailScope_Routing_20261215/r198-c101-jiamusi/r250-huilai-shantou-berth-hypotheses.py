"""Geometric plausibility of missing-platform and centerline-only stations; never boarding certification."""
import math,runpy
from pathlib import Path
from shapely import Point,LineString,wkb
ROOT=Path(__file__).resolve().parent
g=runpy.run_path(str(ROOT/'apply-dated-reuse.py'))
m=g['opened'](g['CAN']); b=g['opened'](g['BASE'])
from frontier_exact import sources,rail_rows
gs,_=sources(m)
HGA={'1478717251','1478717250','1478717252','818797814','1478717249','1478717248'}
OTQ={'1458062669','1458062670','1458050784','1458050782','1458050783','1458050785','1458062671','1458062668'}

def site(s):
 x,y=b.execute('select * from station where id=?',(s,)).fetchone()[3:5]
 X=111195*math.cos(math.radians(y));p=Point(x,y);D={}
 for e,_ in rail_rows(m,(x-.007,y-.008,x+.007,y+.008)):
  a=m.execute('select t.source_ref,t.class,k.meters,t.status from entity t join edge k using(id) where t.id=?',(e,)).fetchone()
  if a and a[3]=='operating':D[e]=(gs(e)[1],*a[:3])
 return p,X,D

def cross(track,reference,f,X,radius=100):
 a=reference.interpolate(max(0,f-.01),normalized=True);z=reference.interpolate(min(1,f+.01),normalized=True)
 u,v=(z.x-a.x)*X,(z.y-a.y)*111195;n=math.hypot(u,v);nx,ny=-v/n,u/n
 c=reference.interpolate(f,normalized=True)
 L=LineString([(c.x-radius*nx/X,c.y-radius*ny/111195),(c.x+radius*nx/X,c.y+radius*ny/111195)])
 row=[]
 for e,(geo,sr,cl,dist) in track.items():
  q=L.intersection(geo)
  if q.geom_type=='Point':row.append(((q.x-c.x)*X*nx+(q.y-c.y)*111195*ny,e,sr,cl,geo.project(q,normalized=True)))
 return sorted(row)
p,X,D=site('HGA'); selected={}
for k in HGA:
 cert=[(e,x) for e,x in D.items() if x[1]==f'osm:way:{k}' and x[3]>650]
 e,x=min(cert,key=lambda item:item[1][0].distance(p));selected[e]=x
e,a=next((e,x) for e,x in selected.items() if x[1]=='osm:way:1478717252')
f=a[0].project(p,normalized=True)
hg=[cross(selected,a[0],f+d/a[3],X) for d in range(-200,201,50)]
assert all(len(v)==6 for v in hg)
pairs=[dict(side=i,ways=[hg[4][i][2],hg[4][i+1][2]],mid_gap=hg[4][i+1][0]-hg[4][i][0],
            gaps=[v[i+1][0]-v[i][0] for v in hg]) for i in (0,4)]
p,X,D=site('OTQ'); axes={}
for k in OTQ:
 a=m.execute('select g.wgs84_wkb from entity t join geometry g on g.entity_id=t.id where t.source_ref=? and t.class=?',(f'osm:way:{k}','platform')).fetchone()
 ax=wkb.loads(a[0]);assert ax.geom_type=='LineString' and not ax.is_ring
 cols=[cross(D,ax,n/10,X,12) for n in range(1,10)]
 candidate=[]
 for sel in (-1,1):
  sides=[min((q for q in v if q[0]*sel>0.25),key=lambda q:abs(q[0]),default=None) for v in cols]
  if None not in sides and len({q[1] for q in sides})==1 and all(3.5<abs(q[0])<11 for q in sides):
   candidate.append(dict(side=sel,edge=sides[4][1],way=sides[4][2],raw_class=sides[4][3],diagnostic_mark=sides[4][4],lateral=[q[0] for q in sides]))
 axes[k]=candidate
dest=ROOT/'R250-huilai-shantou-berth-hypotheses.json'
g['save'](dest,dict(graph=g['graph_sig'](),formal_writes=0,boarding_proven=False,
         huilai_inferred_pairs=pairs, shantou_axis_only=axes))
print('Huilai pairs:',[(r['ways'],round(r['mid_gap'],2)) for r in pairs])
print('Shantou axes with stable adjacent rails:',sum(bool(x) for x in axes.values()),'of',len(axes))
