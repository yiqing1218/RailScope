"""Import dated, sourced display phases and report archive coverage by section."""

import csv
import json
from collections import Counter

from compile_history import evidence_date, rail_name, urban_name
from compile_research import digest


def import_evidence(db, file, limit=None):
    data = json.loads(file.read_text(encoding='utf-8'))
    stats = Counter()
    records = data['events'][:limit]
    for city, mode, name, origin, destination, date, kind, status, source in records:
        url, label = data['sources'][source]
        date, precision = evidence_date(date)
        if not date or not url.startswith('https://') or status not in (None, 'operating', 'construction'):
            raise ValueError(f'Invalid evidence for {city}/{name}/{origin}/{destination}')
        normalized = (lambda value: urban_name(value, city)) if mode == 'metro' else rail_name
        matches = [(id_, title) for id_, title in db.execute('SELECT id,name FROM line WHERE city=? AND mode=?', (city, mode))
                   if normalized(title) == normalized(name)]
        if len(matches) > 1:
            stats['ambiguous_line'] += 1
            continue
        line = matches[0][0] if matches else 'evidence-line:'+digest([city, mode, name])
        ref = 'evidence-source:'+digest(url)
        db.execute('INSERT OR IGNORE INTO source VALUES(?,?,?,?)', (ref, label, url, data['version']))
        db.execute('INSERT OR IGNORE INTO line VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                   (line, mode, city, name, None, status or 'unknown', None, None, None, None, ref))
        section = None
        if origin and destination:
            pairs = [
                (id_, a, b) for id_, a, b in db.execute('SELECT id,origin,destination FROM section WHERE line=?', (line,))
                if {a, b} == {origin, destination}
            ]
            if len(pairs) == 1:
                section = pairs[0][0]
            else:
                section = 'evidence-section:'+digest([line, origin, destination])
                db.execute('INSERT OR IGNORE INTO section VALUES(?,?,?,?,?,?,?,?,?)',
                           (section, line, origin+'—'+destination, origin, destination, status or 'unknown', ref, None, None))
        if db.execute('''SELECT 1 FROM milestone WHERE line=? AND section IS ? AND date=?
                         AND status IS ? AND forecast=0''', (line, section, date, status)).fetchone():
            stats['existing'] += 1
            continue
        db.execute('''INSERT INTO milestone(line,section,date,precision,kind,status,forecast,label,source,locator)
                       VALUES(?,?,?,?,?,?,0,?,?,?)''', (line, section, date, precision, kind, status, kind, ref, label))
        stats['added'] += 1
    return dict(stats)


def coverage_rows(db):
    yield from db.execute('''SELECT l.mode,l.city,l.name,l.id,coalesce(s.name,''),coalesce(s.id,''),
       coalesce(s.origin,''),coalesce(s.destination,''),
       CASE WHEN NOT EXISTS(SELECT 1 FROM milestone m WHERE m.line=l.id AND m.section IS s.id
                            AND m.date IS NOT NULL AND m.forecast=0) THEN 1 ELSE 0 END,
       CASE WHEN s.id IS NULL OR coalesce(s.origin,'')='' OR coalesce(s.destination,'')='' THEN 1 ELSE 0 END,
       CASE WHEN s.geometry IS NULL THEN 1 ELSE 0 END,
       CASE WHEN EXISTS(SELECT 1 FROM milestone m WHERE m.line=l.id AND m.section IS s.id
                        AND m.date IS NOT NULL AND m.status IS NOT NULL AND m.forecast=0)
                 AND s.geometry IS NOT NULL THEN 1 ELSE 0 END,
       coalesce(src.url,'')
       FROM line l LEFT JOIN section s ON s.line=l.id LEFT JOIN source src ON src.id=coalesce(s.source,l.source)
       ORDER BY l.mode,l.city,l.name,s.name,s.id''')


def write_gaps(db, output):
    counts = Counter()
    with output.open('w', encoding='utf-8-sig', newline='') as file:
        writer = csv.writer(file)
        writer.writerow(['制式','城市','线路','线路ID','区段','区段ID','起点','终点',
                         '缺实际日期','缺分期边界','缺几何','可回放','原始资料'])
        for row in coverage_rows(db):
            if not any(row[8:11]):
                continue
            writer.writerow(row)
            for flag, key in zip(row[8:11], ('date', 'boundary', 'geometry')):
                if flag:
                    counts[row[0]+':'+key] += 1
    return dict(counts)
