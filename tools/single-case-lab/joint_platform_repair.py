"""Read-only two-interval repair at a passenger stop on a signed through corridor."""
import json,math
from collections import Counter
from wide_pilot import SQL,Graph
from functools import lru_cache

class ProvisionalBranchGraph(Graph):
    """Candidate-only geometry for unlabelled Y points. The native gate is unchanged."""
    @lru_cache(None)
    def transfer(self,a,b,n):
        if super().transfer(a,b,n):return True
        t,degree=self.junction(n)
        if a==b or degree!=3 or t.get("railway") in (
           "crossing","railway_crossing","diamond_crossing","level_crossing") or t.get("crossing")=="diamond":
            return False
        dot=self.tangent_dot(a,b,n)
        if dot is None or dot>-.9659258263:return False
        edges=[self.edge(e) for e,_ in self.arcs(n) if self.edge(e)[6:8]==("operating","rail")]
        refs=Counter(e[5] for e in edges)
        if len(refs)!=2 or sorted(refs.values())!=[1,2]:return False
        node=self.g.execute("select source_ref from node where id=?",(n,)).fetchone()
        raw=node[0].removeprefix("osm:node:") if node and node[0].startswith("osm:node:") else ""
        if not raw.isdecimal():return False
        for ref,count in refs.items():
            way=ref.removeprefix("osm:way:") if ref.startswith("osm:way:") else ""
            if not way.isdecimal():return False
            row=self.g.execute("select node_ids from source_way where osm_id=?",(int(way),)).fetchone()
            if not row:return False
            nn=json.loads(row[0])
            if nn.count(int(raw))!=1:return False
            idx=nn.index(int(raw))
            if (1 if idx in (0,len(nn)-1) else 2)!=count:return False
        tags=[self.edge(e)[9] for e in (a,b)]
        if tags[0].get("gauge","")!=tags[1].get("gauge",""):return False
        if any(z.get("bridge") not in (None,"no") or z.get("tunnel") not in (None,"no") for z in tags):return False
        return any(z.get("service") in ("crossover","siding") for z in tags)

def bounds(clips,at,margin):
    if not (0<=at<len(clips) and margin>=1):return None
    l=max(0,at-margin);r=min(len(clips)-1,at+margin)
    if not l<at<r:return None
    return l,r

def compact(parts):
    out=[]
    for c in parts:
        if abs(c[2]-c[3])<1e-8:continue
        if out and out[-1][:2]==c[:2] and abs(out[-1][3]-c[2])<1e-7:
            out[-1][3]=c[3]
        else:out.append(list(c))
    return out

def timing(g,clips):
    return sum(g.track(e,d,True)[2]*abs(b-a)*3.6/g.track(e,d,True)[3] for e,d,a,b in clips)

def _station_name(value):
    """Normalize only explicit station names; never match generic names/addresses alone."""
    if not isinstance(value,str):return ''
    value=value.strip()
    for suffix in ('铁路客运站','火车站','铁路站','车站','站'):
        if value.endswith(suffix):return value[:-len(suffix)].strip()
    return value


def _same_station_building(primary,other):
    """A legacy station-building feature may duplicate one named station point.

    Require actual containment and strong exact address/network evidence. Neither
    geographic proximity nor a shared railway operator is sufficient on its own.
    """
    _,pt,point=primary;_,bt,building=other
    pname=_station_name(pt.get('name') or pt.get('name:zh'))
    bname=_station_name(bt.get('name') or bt.get('name:zh'))
    if not pname or pt.get('train')!='yes' or bt.get('train')!='yes':return False
    if bname and bname!=pname:return False
    if bt.get('building') not in ('yes','train_station') or pt.get('building') not in (None,'no'):return False
    if point.geom_type!='Point' or building.geom_type not in ('Polygon','MultiPolygon') or not building.is_valid or not building.covers(point):return False
    if not pt.get('network') or pt.get('network')!=bt.get('network'):return False
    keys=('addr:city','addr:district','addr:province','addr:street','addr:postcode')
    return all(pt.get(k) and pt.get(k)==bt.get(k) for k in keys)


def _explicit_platform_identity(pt,platform):
    """Positive boarding-area evidence for widening a point-based boundary.

    An operator such as a railway bureau is not a station identity. The platform
    must name this station itself and match its network. Otherwise keep the
    pre-existing near-point candidates and return no additional platform cuts.
    """
    names={_station_name(k) for k in [pt.get('name'),pt.get('name:zh'),*(pt.get('alt_name') or '').split(';')]}-{''}
    return bool(names and platform.get('train')=='yes' and platform.get('public_transport')=='platform' and
        _station_name(platform.get('operator')) in names and pt.get('network') and pt.get('network')==platform.get('network'))


def station_platform_options(graph,station,*,require_explicit_identity=False):
    from shapely import wkb
    from shapely.geometry import LineString
    from shapely.ops import transform
    rail_id,x,y=station
    if not rail_id or x is None or y is None:return [],'station_missing'
    g=graph.g
    scale=math.cos(math.radians(y))*111195
    if scale<30000:return [],'station_outside_supported_latitudes'
    # Restrict to the uniquely identified passenger station before considering its platforms.
    cond='s.max_x>? and s.min_x<? and s.max_y>? and s.min_y<?'
    radius=800
    box=(x-radius/scale,x+radius/scale,y-radius/111195,y+radius/111195)
    base=f"""from spatial s cross join geometry f on s.rowid=f.rowid cross join
      entity j on j.id=f.entity_id cross join source_object o on o.ref=j.source_ref WHERE {cond}"""
    owners=g.execute("select distinct j.id,o.tags,f.wgs84_wkb "+base+" and j.kind='station' and json_extract(o.tags,'$.railway')='station' and coalesce(json_extract(o.tags,'$.station'),'')!='subway' and coalesce(json_extract(o.tags,'$.subway'),'no')!='yes' limit 4",box).fetchall()
    primary=[row for row in owners if row[0]==rail_id]
    if len(primary)!=1:return [],'station_ownership_ambiguous'
    station_tags=json.loads(primary[0][1])
    if len(owners)!=1:
        # Only a single contained station-building duplicate may be collapsed;
        # other stations in the vicinity still block platform attribution.
        others=[row for row in owners if row[0]!=rail_id]
        if len(owners)!=2 or len(others)!=1 or not primary[0][2] or not others[0][2]:return [],'station_ownership_ambiguous'
        p=(rail_id,station_tags,wkb.loads(primary[0][2]))
        b=(others[0][0],json.loads(others[0][1]),wkb.loads(others[0][2]))
        if not _same_station_building(p,b):return [],'station_ownership_ambiguous'
        require_explicit_identity=True
    conv=lambda a,b,z=None:((a-x)*scale,(b-y)*111195)
    plats=g.execute("select j.source_ref,f.wgs84_wkb,o.tags "+base+" and j.class='platform' and json_extract(o.tags,'$.railway')='platform' and coalesce(json_extract(o.tags,'$.subway'),'no')!='yes' limit 40",box).fetchall()
    faces=[]
    for raw,blob,tags in plats:
        if not blob or (require_explicit_identity and not _explicit_platform_identity(station_tags,json.loads(tags))):continue
        face=transform(conv,wkb.loads(blob))
        if face.geom_type not in ('Polygon','MultiPolygon') or not face.is_valid or face.is_empty:continue
        if math.hypot(face.centroid.x,face.centroid.y)>650:continue
        faces.append((raw,face,face.buffer(5)))
    if not faces:return [],'station_has_no_mapped_passenger_platform'
    out=[]
    for e, in g.execute("select distinct j.id "+base+" and j.kind='rail' and j.status='operating' limit 250",box):
        if not (graph.track(e,True) or graph.track(e,False)):continue
        if require_explicit_identity:
            z=graph.edge(e)
            if z[8] in ('yard','spur','industrial','freight') or z[9].get('usage') in ('industrial','military') or z[9].get('service') in ('yard','spur') or z[9].get('railway:traffic_mode')=='freight':continue
        track=transform(conv,LineString(graph.shape(e))) if len(graph.shape(e))>=2 else None
        if track is None or track.length<=0:continue
        for raw,face,buf in faces:
            gap=track.distance(face)
            if not .25<=gap<=5:continue
            hit=track.intersection(buf.difference(face))
            clips=[hit] if hit.geom_type=='LineString' else [s for s in getattr(hit,'geoms',[]) if s.geom_type=='LineString']
            if not clips:continue
            close=max(clips,key=lambda z:z.length)
            if close.length<120:continue
            f=track.project(close.interpolate(.5,normalized=True),normalized=True)
            if .02<f<.98:
                for d in (False,True):
                    if graph.track(e,d):out.append((e,d,f,raw,round(gap,1),round(close.length)))
    return sorted(out,key=lambda z:(z[4],-z[5],z[0],z[1]))[:16],'platform_tracks' if out else 'no_boarding_track'

def route_alternatives(g,donor,platforms,before,after,station_xy,trace):
    """Find a real boarding track then leave it in the same direction; prefer minimal edits."""
    from shapely.geometry import Point,LineString
    from shapely.ops import transform
    if not donor or before<=0 or after<=0:return
    x,y=station_xy;scale=math.cos(math.radians(y))*111195
    conv=lambda a,b,z=None:((a-x)*scale,(b-y)*111195)
    center=Point(0,0);near=[]
    for k,c in enumerate(donor):
        ll=g.shape(c[0])
        if len(ll)>=2:near.append((transform(conv,LineString(ll)).distance(center),k))
    if not near:return
    dist,k=min(near)
    if dist>750 or k==0 or k==len(donor)-1:return
    for delta in (5,14,34):
        lr=bounds(donor,k,delta)
        if not lr:continue
        i,j=lr
        a,b=donor[i],donor[j];f=(a[2]+a[3])/2;h=(b[2]+b[3])/2
        pref=donor[:i]+[[a[0],a[1],a[2],f]]
        suff=[[b[0],b[1],h,b[3]]]+donor[j+1:]
        try:t1,t2=before-timing(g,pref),after-timing(g,suff)
        except TypeError:continue
        if t1<=0 or t2<=0:continue
        trace['windows']+=1
        al=[a[0],a[1],f,f];br=[b[0],b[1],h,h]
        for e,d,p,raw,gap,overlap in platforms:
            cut=[e,d,p,p]
            first=g.search(al,cut,t1,None,6500,prefer_continuity=True)
            if not first:continue
            last=g.search(cut,br,t2,None,4200,prefer_continuity=True)
            if not last:continue
            start,finish=compact(pref+first),compact(last+suff)
            trace['pairs']+=1
            yield start,finish,{'platform':raw,'track':g.edge(e)[5],'boarding_overlap_m':overlap,'platform_gap_m':gap,'donor_window':[i,j]}

def pair_candidates(plan,research,g,st,day,k,existing,trace):
    left,mid,right=st[k:k+3]; before=mid[3]-left[4] if mid[3] is not None and left[4] is not None else 0
    after=right[3]-mid[4] if right[3] is not None and mid[4] is not None else 0
    if min(before,after)<=0 or (mid[4] or 0)<(mid[3] or 0):return
    station=plan.execute("select rail_id,x,y from station where id=?",(mid[1],)).fetchone()
    if station is None:return
    seen=set()
    for db in (plan,research):
        for raw,code in db.execute(SQL,(left[1],right[1],day)):
            if raw in seen:continue
            seen.add(raw)
            path=json.loads(raw)
            sig=tuple((e,d,round(a,7),round(b,7)) for e,d,a,b in path)
            if not path or sig in seen:continue
            seen.add(sig)
            a=existing[k-1][-1] if k>0 and existing[k-1] else None
            b=existing[k+2][0] if k+2<len(existing) and existing[k+2] else None
            def meets(x,y):return x[:2]==y[:2] and abs(x[3]-y[2])<1e-7
            if a and not meets(a,path[0]) or b and not meets(path[-1],b):continue
            # Donor supplies only a physical through corridor. Never copy the skipped stop.
            if 'ports' not in trace:
                ports,reason=station_platform_options(g,station)
                trace.update(ports=len(ports),station_evidence=reason)
                if not ports:return
            for p,q,evidence in route_alternatives(g,path,ports,before,after,station[1:],trace):
                yield p,q,dict(evidence,donor=code)
            if len(seen)>=8:return
