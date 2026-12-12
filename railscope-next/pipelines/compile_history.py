"""Normalize published milestones and retain their evidence and date precision."""

import datetime
import json
import re
import sqlite3
from collections import defaultdict
from functools import lru_cache

from shapely import from_wkb
from shapely.geometry import Point
from shapely.ops import linemerge, substring
from shapely.strtree import STRtree

from compile_research import float_or_none, import_sources, normalized, rows, source_id, station_name, text_json
from research_graph import distance


STATES = {'运营':'operating','在建':'construction','规划':'planned','停运':'disused','未知':'unknown'}


def evidence_date(value):
    value = (value or '').strip()
    if not re.fullmatch(r'\d{4}(?:-\d{2}(?:-\d{2})?)?', value):
        return None,None
    try:
        datetime.date.fromisoformat(value+{4:'-01-01',7:'-01',10:''}[len(value)])
    except ValueError:
        return None,None
    return value,{4:'year',7:'month',10:'day'}[len(value)]


def lifecycle(kind):
    if re.search(r'日期待核|异说|异文|通车典礼|电气化|扩能|复线|二线|全线双线|升级改造',kind): return None
    if re.search(r'停运|停用|废弃',kind): return 'disused'
    if re.search(r'非载客|空载|不载客|调试',kind): return None
    if re.search(r'获批|批复|规划',kind): return 'planned'
    if re.search(r'开通|通车|交付运营|交付营业|正式营[业运]|正式运营|竣工营运|试运营|试营运|试营业|恢复运营|投入运营|启用运营|开办客货运输|贯通运营|载客(?:免费)?试乘|收费运营',kind): return 'operating'
    if re.search(r'开工|动工|开始建设|建设起[始点]|始建|复工|在建状态',kind): return 'construction'
    return None


def rail_name(value):
    value = normalized(value)
    return re.sub(r'(高速铁路|高速线|高铁|客运专线|客专)$','高铁',
                  re.sub(r'(铁路|线)$','',value) if not re.search(r'(高速铁路|高速线|高铁|客运专线|客专)$',value) else value)


def urban_name(value, city=''):
    value=normalized(value).split('：')[0].split(':')[0]
    for prefix in (city,'轨道交通','地铁','轻轨'):
        if prefix:
            value=value.removeprefix(prefix)
    number=re.fullmatch(r'(?:line)?(\d+)[号號]?[线線]?',value)
    return number.group(1) if number else value


def merge_station_overlay(out, archive):
    name='现行地图_非历史轨道/站序和坐标/current_urban_overlay.sqlite'
    if name not in archive.NameToInfo:
        return 0
    view=sqlite3.connect(':memory:')
    view.deserialize(archive.read(name))
    view.execute('PRAGMA trusted_schema=OFF')
    view.execute('PRAGMA query_only=ON')
    out.execute("INSERT OR IGNORE INTO source VALUES(?,?,?,?)",
       ('urban:current-overlay','移交包 · 现状站序','','现状地图'))
    matched={}
    for key,line in out.execute("SELECT s.id,s.line FROM section s JOIN line l ON l.id=s.line WHERE l.mode='metro'"):
        matched[key]=line
    existing={sec for (sec,) in out.execute("SELECT DISTINCT section FROM line_station WHERE section IS NOT NULL")}
    count=0
    for city,raw,seq,name,x,y in view.execute("""SELECT city,section_key,sequence,name,longitude,latitude
      FROM section_current_overlay_wgs84 WHERE use='current_map_only' ORDER BY city,section_key,sequence"""):
        section=f'urban:{city}:{raw}'
        if section not in matched or section in existing or not name:
            continue
        out.execute("INSERT INTO line_station VALUES(?,?,?,?,?,?,?)",
          (matched[section],section,seq,name,x,y,'urban:current-overlay'))
        count+=1
    view.close()
    return count


def endpoint_names(value):
    chinese=r'[\u3400-\u9fff]'
    tokens=[]
    for part in re.split(r'[、/|；;]',value or ''):
        part=normalized(part.strip())
        tokens.append(part)
        tokens.extend(re.findall(chinese+r'+',part))
    return {station_name(token) for token in tokens if token}


def endpoint_matches(scope, terminal):
    if scope & terminal:
        return True
    return any(len(a)>=2 and b.startswith(a) and
               b[len(a):] in {'东','西','南','北','朝阳','丰台','虹桥'}
               for a in scope for b in terminal)


def current_line_shapes(canonical, entity):
    row=canonical.execute("""SELECT json_extract(o.tags,'$.from'),json_extract(o.tags,'$.to')
      FROM entity e CROSS JOIN source_object o ON o.ref=e.source_ref WHERE e.id=?""",(entity,)).fetchone()
    edges=canonical.execute("""SELECT DISTINCT e.id,g.wgs84_wkb FROM line_member m
      CROSS JOIN entity e ON e.id=m.member_id CROSS JOIN geometry g ON g.entity_id=e.id
      CROSS JOIN edge ed ON ed.id=e.id CROSS JOIN source_object o ON o.ref=e.source_ref
      WHERE m.line_id=? AND e.kind='rail' AND e.status='operating'
      AND e.class NOT IN ('yard','spur','siding','crossover','platform')
      AND coalesce(json_extract(o.tags,'$.service'),'')=''""",(entity,))
    lines=[shape for _,wkb in edges if wkb
           if (shape:=from_wkb(wkb)).geom_type=='LineString' and shape.length>0]
    if not lines:
        return row,[]
    merged=linemerge(lines)
    parts=list(merged.geoms) if merged.geom_type=='MultiLineString' else [merged]
    return row,parts


def clip_current_parts(parts, tree, stations, origin, destination):
    def hits(name):
        result=defaultdict(list)
        for _,x,y in stations.get(station_name(name),()):
            point=Point(x,y)
            for rank in tree.query(point,predicate='dwithin',distance=.016):
                part=parts[rank]
                fraction=part.project(point,normalized=True)
                at=part.interpolate(fraction,normalized=True)
                error=distance((x,y),(at.x,at.y))
                if error<=850:
                    result[rank].append((error,fraction,(x,y)))
        return result
    starts,ends=hits(origin),hits(destination)
    choices=[]
    for rank in starts.keys() & ends.keys():
        for a,p,xy in starts[rank]:
            for b,q,uv in ends[rank]:
                part=parts[rank]
                span=distance(xy,uv)
                length=part.length*111195*abs(p-q)
                if span>1000 and span*.7<=length<=span*2.75:
                    choices.append((a+b+length*.024,rank,p,q,xy,uv))
    if not choices:
        return None
    choices.sort()
    cost,rank,p,q,xy,uv=choices[0]
    if any(score<cost+180 and max(distance(xy,aa),distance(uv,bb))>1700
           for score,_,_,_,aa,bb in choices[1:]):
        return None
    return substring(parts[rank],p,q,normalized=True)


def bind_current_rail_display(out, canonical, stations):
    """Draw the modern relation only for a whole-line record or a precise span."""
    groups=defaultdict(list)
    for row in out.execute("""SELECT min(x.entity),s.id,s.name,s.origin,s.destination FROM section s
        JOIN line l ON l.id=s.line JOIN line_entity x ON x.line=l.id
        WHERE l.mode='rail' AND s.geometry IS NULL AND s.origin<>'' AND s.destination<>''
        GROUP BY s.id HAVING count(DISTINCT x.entity)=1"""):
        groups[row[0]].append(row[1:])
    mapped=0
    for entity,sections in groups.items():
        ends,parts=current_line_shapes(canonical,entity)
        if not parts:
            continue
        tree=STRtree(parts)
        for section,caption,origin,destination in sections:
            if re.search(r'待复核|待核|无法定位|不可定位',caption or ''):
                continue
            left,right=(endpoint_names(part) for part in (ends or (None,None)))
            a,b=endpoint_names(origin),endpoint_names(destination)
            exact_ends=(endpoint_matches(a,left) and endpoint_matches(b,right) or
                        endpoint_matches(a,right) and endpoint_matches(b,left))
            whole=re.search(r'全线|全项目|工程总范围|全程',caption or '')
            clip=clip_current_parts(parts,tree,stations,origin,destination)
            if whole and exact_ends:
                geometry_parts=parts
            elif clip is not None:
                geometry_parts=[clip]
            else:
                continue
            paths=[[[round(x,6),round(y,6)] for x,y,*_ in shape.simplify(.00012).coords]
                   for shape in geometry_parts if shape.geom_type=='LineString' and shape.length>0]
            if not paths:
                continue
            geom={'type':'LineString','coordinates':paths[0]} if len(paths)==1 else {
                'type':'MultiLineString','coordinates':paths}
            out.execute("UPDATE section SET geometry=?,geometry_source=? WHERE id=?",
                        (text_json(geom),'RailScope / OSM · 现状线路成员参考',section))
            mapped+=1
    return mapped


class History:
    def __init__(self,out,canonical,graph,stations,sample):
        self.out,self.canonical,self.graph,self.stations,self.sample=out,canonical,graph,stations,sample
        self.rail_index=defaultdict(set)
        self.urban_relations=[]
        for key,name,kind,source in canonical.execute("""
          SELECT e.id,e.name,e.class,s.tags FROM entity e JOIN source_object s ON s.ref=e.source_ref
          WHERE e.kind='line' AND e.class IN ('railway','train','subway','light_rail','tram','monorail')
        """):
            tags=json.loads(source)
            names={name,tags.get('name:zh',''),tags.get('official_name',''),tags.get('alt_name','')}
            if kind in ('railway','train'):
                for alias in names-{''}:
                    self.rail_index[rail_name(alias)].add(key)
            else:
                self.urban_relations.append((key,names,str(tags.get('ref','')),
                  ' '.join(str(tags.get(k,'')) for k in ['network','network:zh','operator','operator:zh','name','name:zh'])))

    def bind_aliases(self,key,aliases):
        self.out.executemany("INSERT OR IGNORE INTO line_entity VALUES(?,?)",((key,x) for x in sorted(aliases)))

    def milestone(self,line,section,date,kind,forecast,label,source,locator):
        day,precision=evidence_date(date)
        self.out.execute("INSERT INTO milestone(line,section,date,precision,kind,status,forecast,label,source,locator) VALUES(?,?,?,?,?,?,?,?,?,?)",
                         (line,section,day,precision,kind,lifecycle(kind),int(forecast),label,source,locator))

    def urban(self,archive):
        locations=sorted(n.removesuffix('lines.csv') for n in archive.namelist()
                         if n.startswith('数据库/按城市/') and n.endswith('/lines.csv'))
        if self.sample:
            locations=[p for p in locations if p.split('/')[-2] in ('北京','上海','成都')]
        matches={}
        geo='现行地图_非历史轨道/matched_existing_operational_sections.geojson'
        if geo in archive.NameToInfo:
            for feature in json.loads(archive.read(geo))['features']:
                section=feature['properties'].get('section_key')
                if section and feature['geometry']['type'] in ('LineString','MultiLineString'):
                    matches[section]=feature['geometry']
        for base in locations:
            city=base.split('/')[-2]
            prefix='urban:'+city+':'
            import_sources(self.out,archive,base+'sources.csv',prefix,'城轨建设资料')
            lines={}
            sections={}
            for item in rows(archive,base+'lines.csv'):
                code=item['line_key']
                if not code or code in lines:
                    continue
                key=lines[code]=prefix+code
                name=item['线名'] or code
                cities=item.get('经过城市','').split('|')
                variants={urban_name(n,city) for n in [name,item.get('线路编号',''),*item.get('别名或曾用名','').split('|')] if n}
                aliases=set()
                for entity,names,ref,network in self.urban_relations:
                    if city not in network and not any(c and c in network for c in cities):
                        continue
                    if variants.intersection(urban_name(n,city) for n in names|{ref} if n):
                        aliases.add(entity)
                self.out.execute("INSERT INTO line VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                  (key,'metro',city,name,item.get('制式'),STATES.get(item.get('状态'),'unknown'),None,None,item.get('运营方'),
                   item.get('线路色HEX'),source_id(prefix,item.get('source_id'))))
                self.bind_aliases(key,aliases)
            for item in rows(archive,base+'line_endpoints.csv'):
                if item['line_key'] in lines:
                    self.out.execute("UPDATE line SET origin=?,destination=? WHERE id=?",
                       (item.get('起点站'),item.get('终点站'),lines[item['line_key']]))
            for item in rows(archive,base+'sections.csv'):
                raw,item_line=item['section_key'],item['line_key']
                if not raw or raw in sections or item_line not in lines:
                    continue
                key=sections[raw]=prefix+raw
                geom=matches.get(raw)
                self.out.execute("INSERT INTO section VALUES(?,?,?,?,?,?,?,?,?)",
                  (key,lines[item_line],item.get('分期或项目名'),item.get('起点站'),item.get('终点站'),
                   STATES.get(item.get('状态'),'unknown'),source_id(prefix,item.get('source_id')),text_json(geom) if geom else None,
                   '移交包 · 现状轨道参考' if geom else None))
            for item in rows(archive,base+'events.csv'):
                line=lines.get(item['line_key'])
                if line:
                    self.milestone(line,sections.get(item['section_key']),item.get('日期'),item['事件类型'],
                        item['实际或预计']!='实际',item.get('事件说明'),source_id(prefix,item.get('source_id')),item.get('来源定位'))
            for item in rows(archive,base+'stations.csv'):
                section=sections.get(item['section_key'])
                if not section or not item['站名'] or not item['站序'].isdigit():
                    continue
                self.out.execute("INSERT INTO line_station SELECT line,id,?,?,?,?,? FROM section WHERE id=?",
                  (int(item['站序']),item['站名'],float_or_none(item.get('经度WGS84')),float_or_none(item.get('纬度WGS84')),
                   source_id(prefix,item.get('source_id')),section))
        merge_station_overlay(self.out,archive)

    @lru_cache(maxsize=240)
    def allowed_edges(self,aliases):
        result=set()
        for entity in aliases:
            result.update(key for (key,) in self.canonical.execute(
              "SELECT member_id FROM line_member WHERE line_id=?",(entity,)) if key in self.graph.edges)
        return result

    def rail_shape(self,origin,destination,aliases):
        if not (origin and destination and aliases):
            return None
        a=self.stations.get(station_name(origin),[])
        b=self.stations.get(station_name(destination),[])
        allowed=self.allowed_edges(tuple(sorted(aliases)))
        if not allowed:
            return None
        def near(options):
            ranked=[]
            for _,x,y in options:
                candidates=[item for item in self.graph.anchors(x,y,'mixed') if item[1] in allowed]
                if candidates:
                    ranked.append((candidates[0][0],x,y))
            if ranked:
                ranked.sort()
                cost,x,y=ranked[0]
                if any(error<cost+80 and distance((x,y),(u,v))>700 for error,u,v in ranked[1:]):
                    return None
                return x,y
        ends=near(a),near(b)
        if None in ends:
            return None
        course=self.graph.search(*ends,'mixed',extra_budget=True,allowed=allowed,single=False)
        if not course:
            return None
        points=self.graph.geometry(course)
        if len(points)>1:
            return {'type':'LineString','coordinates':[p[:2] for p in points]}

    def rail(self,archive):
        prefix='rail:'
        lines={}
        for base in ['数据库/','本轮补证/']:
            import_sources(self.out,archive,base+'sources.csv',prefix,'国铁建设资料')
        for i,item in enumerate(rows(archive,'数据库/lines.csv')):
            code=item['line_key']
            if not code or code in lines or self.sample and i>=18:
                continue
            key=prefix+code
            name=item['线路名称']
            alias_names=[name,*re.split(r'[|、；]',item.get('别名或曾用名',''))]
            candidates=[self.rail_index.get(rail_name(n),set()) for n in alias_names if n]
            primary=candidates[0] if candidates else set()
            aliases=primary or set().union(*candidates)
            lines[code]=(key,aliases)
            self.out.execute("INSERT INTO line VALUES(?,?,?,?,?,?,?,?,?,?,?)",
               (key,'rail','全国',name,item.get('线路类别'),'unknown',item.get('起点描述'),item.get('终点描述'),
                None,None,source_id(prefix,item.get('source_id'))))
            self.bind_aliases(key,aliases)
        sections={}
        for base in ['数据库/','本轮补证/']:
            for item in rows(archive,base+'sections.csv'):
                raw=item['section_key']
                if not raw or raw in sections or item['line_key'] not in lines:
                    continue
                key=sections[raw]=prefix+raw
                line,aliases=lines[item['line_key']]
                a,b=item.get('起点描述'),item.get('终点描述')
                geom=self.rail_shape(a,b,aliases)
                self.out.execute("INSERT INTO section VALUES(?,?,?,?,?,?,?,?,?)",
                  (key,line,item.get('阶段或范围'),a,b,None,source_id(prefix,item.get('source_id')),
                   text_json(geom) if geom else None,'RailScope · 线路成员连续参考' if geom else None))
        for base in ['数据库/','本轮补证/']:
            for item in rows(archive,base+'events.csv'):
                if item['line_key'] in lines:
                    line=lines[item['line_key']][0]
                    self.milestone(line,sections.get(item['section_key']),item.get('事件日期'),item['事件类型'],
                         bool(re.search(r'预计|计划开通',item['事件类型'])),item.get('备注'),
                         source_id(prefix,item.get('source_id')),item.get('核验状态'))
        titles={'设计速度_kmh':'设计速度','工程里程_km':'工程里程','正线数量':'正线数量','轨距_mm':'轨距',
                '电气化状态':'电气化','电压_V':'电压','频率_Hz':'频率','技术等级或用途':'技术等级或用途'}
        units={'设计速度_kmh':' km/h','工程里程_km':' km','轨距_mm':' mm','电压_V':' V','频率_Hz':' Hz'}
        for item in rows(archive,'数据库/technical_specs.csv'):
            if item['line_key'] not in lines:
                continue
            for field,label in titles.items():
                if item.get(field):
                    self.out.execute("INSERT INTO profile VALUES(?,?,?,?,?,?)",
                       (lines[item['line_key']][0],sections.get(item.get('section_key')),item.get('属性时间'),
                        label,item[field]+units.get(field,''),source_id(prefix,item.get('source_id'))))
        bind_current_rail_display(self.out,self.canonical,self.stations)

    def summary(self):
        result={}
        for mode,lines,sections,mapped,milestones in self.out.execute("""
          SELECT l.mode,count(*),
            (SELECT count(*) FROM section s JOIN line t ON t.id=s.line WHERE t.mode=l.mode),
            (SELECT count(*) FROM section s JOIN line t ON t.id=s.line WHERE t.mode=l.mode AND geometry IS NOT NULL),
            (SELECT count(*) FROM milestone m JOIN line t ON t.id=m.line WHERE t.mode=l.mode)
          FROM line l GROUP BY l.mode
        """):
            result[mode]={'lines':lines,'sections':sections,'mapped':mapped,'milestones':milestones}
        return result
