"""Plot two exact G301 throat witnesses over the public-source RailScope graph."""
import json, runpy
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from shapely import from_wkb
from shapely.geometry import box
from shapely.ops import substring

p=Path(__file__).resolve().parent
g=runpy.run_path(str(p/'apply-dated-reuse.py')); c=g['opened'](g['CAN'])
from frontier_exact import sources,rail_rows
geo,_=sources(c)
font='C:/Windows/Fonts/msyh.ttc'
if Path(font).exists():
 font_manager.fontManager.addfont(font); plt.rcParams['font.family']=font_manager.FontProperties(fname=font).get_name()
db=g['opened'](p/'r209-g301-preview-verified'/'research.sqlite')
parts=json.loads(db.execute('select parts from corridor').fetchone()[0])
def leg(i):
 return json.loads(db.execute('select edges from leg where id=?',[parts[i]]).fetchone()[0])
def geom(e,a,b): return substring(geo(e)[1],a,b,normalized=True)
def way(ref):
 return from_wkb(bytes(c.execute('select g.wgs84_wkb from geometry g join entity e on e.id=g.entity_id where e.source_ref=?',[ref]).fetchone()[0]))
def bounds(ids,yscale=.20,min_y=.0006):
 b=[geom(e,a,z).bounds for e,_,a,z in ids]
 lx,ly,rx,ry=min(k[0] for k in b),min(k[1] for k in b),max(k[2] for k in b),max(k[3] for k in b)
 h=max(min_y,(ry-ly)*yscale)
 return lx-(rx-lx)*.04,ly-h,rx+(rx-lx)*.04,ry+h
def draw(ax,ln,col,lw=1,z=1):
 if ln.is_empty:return
 if ln.geom_type=='LineString': ax.plot(*ln.xy,c=col,lw=lw,zorder=z,solid_capstyle='round')
 elif ln.geom_type in ('MultiLineString','GeometryCollection'):
  for q in ln.geoms:draw(ax,q,col,lw,z)
def point_for(row,end=True):
 e,_,a,b=row;t=geo(e)[1].interpolate(b if end else a,normalized=True);return (t.x,t.y)
def panel(filename,calls,title,subtitle,marks,stop=None,face=None,trackline=None):
 fig,ax=plt.subplots(figsize=(12,4.6),layout='constrained'); bg='#f6f7f4'
 ax.set_facecolor(bg); fig.set_facecolor(bg)
 view=bounds([r for r,_ in calls]); mask=box(*view)
 for _,wkb in rail_rows(c,view):draw(ax,from_wkb(bytes(wkb)).intersection(mask),'#a4adb4',.72)
 if face:
  a=way('osm:way:'+face).intersection(mask)
  if a.geom_type=='Polygon':ax.fill(*a.exterior.xy,color='#f2c65d',alpha=.65,zorder=2)
 for row,color in calls:
  e,_,a,b=row;draw(ax,geom(e,a,b).intersection(mask),color,3.2,4)
 for point,label,offset in marks:
  ax.scatter(*point,c='#ffffff',edgecolors='#183047',linewidths=1.6,zorder=6,s=38)
  ax.annotate(label,point,xytext=offset,textcoords='offset points',ha='center',fontsize=9,color='#172f43',
        bbox=dict(boxstyle='round,pad=.3',facecolor='white',edgecolor='#b8c6cc'),
        arrowprops=dict(arrowstyle='-',color='#6e8393',lw=.8),zorder=8)
 if stop:ax.scatter(*stop,c='#cf9306',edgecolors='white',s=70,zorder=7)
 l,b,r,t=view; ax.set(xlim=(l,r),ylim=(b,t),xticks=[],yticks=[])
 ax.set_aspect(1.299); ax.set_title(title,loc='left',fontsize=16,fontweight='bold',color='#123149',pad=12)
 ax.text(.002,-.17,subtitle,transform=ax.transAxes,fontsize=9,color='#42545c')
 for sp in ax.spines.values():sp.set_color('#c8d1d0')
 fig.savefig(p/'r209-g301-preview-verified'/filename,dpi=160);plt.close(fig)
a=leg(0); b=leg(1)
panel('G301-01-北京站西咽喉.png',[(r,('#007e87' if i<3 else '#cb6124' if i<5 else '#446cbd')) for i,r in enumerate(a[:9])]+[(a[9][:3]+[a[9][2]+.025*(a[9][3]-a[9][2])],'#79488b')],
 'G301｜北京站西咽喉：从联络线进地下直径线','青绿 北京联络线  ·  橙色 渡线  ·  蓝色 京沪线  ·  紫色 北京直通线   |   RailScope 底图上的候选，非当日实测',
 [(point_for(a[3],False),'经真实渡线转出',(0,52)),(point_for(a[4]),'接入京沪线',(0,-49)),(point_for(a[8]),'接入北京直通线',(-10,46))])
ports=[(r,'#79488b') for r in a[11:12]]+[(r,'#cb6124') for r in a[12:17]]+[(a[-1],'#007e87'),(b[0],'#007e87')]+[(r,'#446cbd') for r in b[1:6]]
panel('G301-02-北京西南侧站台.png',ports,
 'G301｜北京西：同一站台股道接入京西联络线','紫色 来自北京直通线  ·  橙色 东咽喉渡线  ·  青绿 停车股道  ·  蓝色 京广高速京西联络线   |   线路与股道标签来自 OSM',
 [(point_for(a[11]),'东咽喉：从直通线接出',(0,52)),(point_for(a[-1]),'同股同方向停车后继续西行',(12,60)),(point_for(b[1],False),'出站接京西联络线',(-30,-45))],
 stop=point_for(a[-1]),face='102968933')
