"""Compile reference geometry from continuous, directed physical edges."""

from collections import defaultdict
from functools import lru_cache
from heapq import heappop, heappush
from itertools import count
from math import cos, hypot, inf, radians

from shapely import from_wkb
from shapely.geometry import LineString, Point


def distance(a, b):
    lat_scale = 111195
    return hypot((a[0] - b[0]) * cos(radians((a[1] + b[1]) / 2)), a[1] - b[1]) * lat_scale


class RailGraph:
    def __init__(self, db):
        self.db = db
        self.edges = {}
        self.adjacency = defaultdict(list)
        self.nodes = {}
        for key, a, b, length, forward, reverse, kind, ax, ay, bx, by in db.execute("""
            SELECT ed.id,ed.from_node,ed.to_node,ed.meters,ed.forward,ed.reverse,e.class,
                   a.longitude,a.latitude,b.longitude,b.latitude
            FROM entity e JOIN edge ed ON e.id=ed.id
            JOIN node a ON a.id=ed.from_node JOIN node b ON b.id=ed.to_node
            WHERE e.kind='rail' AND e.status='operating'
            AND e.class NOT IN ('spur','unknown')
        """):
            self.edges[key] = (a, b, length, kind, forward, reverse)
            self.nodes[a] = (ax, ay)
            self.nodes[b] = (bx, by)
            if forward:
                self.adjacency[a].append((b, key, True))
            if reverse:
                self.adjacency[b].append((a, key, False))

    @lru_cache(maxsize=8192)
    def anchors(self, x, y, profile):
        """Candidates attach only to the measured geometry of an existing edge."""
        point = Point(x, y)
        candidates = []
        degree = .016
        for key, wkb in self.db.execute("""
            SELECT e.id,g.wgs84_wkb FROM spatial s CROSS JOIN geometry g ON g.rowid=s.rowid
            JOIN entity e ON e.id=g.entity_id
            WHERE s.min_x<=?1 AND s.max_x>=?2 AND s.min_y<=?3 AND s.max_y>=?4
              AND e.kind='rail' AND e.status='operating'
            """, (x+degree, x-degree, y+degree, y-degree)):
            if key not in self.edges or not wkb:
                continue
            shape = from_wkb(wkb)
            if shape.geom_type != "LineString" or not shape.length:
                continue
            fraction = shape.project(point, normalized=True)
            at = shape.interpolate(fraction, normalized=True)
            error = distance((x, y), (at.x, at.y))
            if error > 900:
                continue
            a, b, length, kind, forward, reverse = self.edges[key]
            # A platform may be offset from the through track. Parallel
            # lines remain competing candidates, with the train class a prior.
            rank = error + 115 * (self.weight(kind, profile) - 1)
            candidates.append((rank, key, fraction, a, b, length, forward, reverse))
        candidates.sort()
        return candidates[:36]

    @staticmethod
    def weight(kind, profile):
        if kind == 'high_speed':
            return 1 if profile != 'classic' else 2.65
        if kind == 'crossover':
            return 1.55
        if kind == 'freight':
            return 2.4
        if kind in ('yard','siding'):
            return 5.0
        return {'fast': 1.65, 'mixed': 1.10, 'classic': 1.0}[profile]

    @lru_cache(maxsize=30000)
    def shape(self, edge):
        row = self.db.execute("SELECT wgs84_wkb FROM geometry WHERE entity_id=?", (edge,)).fetchone()
        return list(from_wkb(row[0]).coords) if row and row[0] else []

    @lru_cache(maxsize=150000)
    def tangent(self, edge, from_start):
        """Unit vector pointing away from the node along the source track."""
        vertices = self.shape(edge)
        if len(vertices) < 2:
            return None
        ordered = vertices if from_start else vertices[::-1]
        origin = ordered[0]
        # Use a short local chord so a curve elsewhere on the edge cannot
        # hide an impossible move at the actual turnout.
        walked = 0
        for a, b in zip(ordered, ordered[1:]):
            step = distance(a, b)
            if step <= 0:
                continue
            fraction = min(1, (25 - walked) / step)
            x = (a[0] + (b[0] - a[0]) * fraction - origin[0]) * cos(radians(origin[1]))
            y = a[1] + (b[1] - a[1]) * fraction - origin[1]
            walked += step
            if walked >= 25:
                break
        if not walked or not (norm := hypot(x, y)):
            return None
        return x / norm, y / norm

    @lru_cache(maxsize=250000)
    def permits_turn(self, incoming, outgoing):
        if incoming is None:
            return True
        if incoming[0] == outgoing[0]:
            return incoming == outgoing
        a = self.tangent(incoming[0], not incoming[1])
        b = self.tangent(outgoing[0], outgoing[1])
        # Both vectors point away from the switch. An angle below 60°
        # would require a reversal greater than 120° through the switch.
        return a is not None and b is not None and a[0]*b[0]+a[1]*b[1] <= .5

    @lru_cache(maxsize=8192)
    def station_node(self, x, y, profile):
        candidates={}
        for _,key,_,a,b,_,_,_ in self.anchors(x,y,profile):
            weight=self.weight(self.edges[key][3],profile)
            for node in (a,b):
                error=distance(self.nodes[node],(x,y))
                if error<=570:
                    score=error+130*(weight-1)
                    candidates[node]=min(score,candidates.get(node,inf))
        return min(candidates,key=lambda key:(candidates[key],key)) if candidates else None

    def search(self, origin, destination, profile, extra_budget=False, allowed=None, single=True, departure=None, nodes=False):
        starts, ends = self.anchors(*origin, profile), self.anchors(*destination, profile)
        if allowed is not None:
            starts = [a for a in starts if a[1] in allowed]
            ends = [a for a in ends if a[1] in allowed]
        if departure:
            starts = [a for a in starts if a[1] == departure[0]]
        if single:
            starts,ends = starts[:1],ends[:1]
        else:
            starts,ends = starts[:8],ends[:8]
        source_node=target_node=None
        if nodes:
            source_node=self.station_node(*origin,profile)
            target_node=self.station_node(*destination,profile)
            if not source_node or not target_node or source_node==target_node:
                return None
            starts,ends=[],[]
        elif not starts or not ends:
            return None
        targets = defaultdict(list)
        best, solution = inf, None
        for rank, key, t, a, b, length, forward, reverse in ends:
            cost = length * self.weight(self.edges[key][3], profile)
            if forward:
                targets[a].append((cost*t+rank*2, (key, True, 0., t)))
            if reverse:
                targets[b].append((cost*(1-t)+rank*2, (key, False, 1., t)))
            for start_rank, edge, f, *_ in starts:
                if edge == key and (departure is None or departure==(key,f<t)) and ((forward and f < t) or (reverse and f > t)):
                    score = abs(t-f)*cost + (start_rank+rank)*2
                    if score < best:
                        best, solution = score, [(key, f<t, f, t)]
        if target_node:
            targets[target_node].append((0,None))
            destination=self.nodes[target_node]
        queue, costs, previous = [], {}, {}
        sequence = count()
        end_dist = {}

        def estimate(node):
            if node not in end_dist:
                end_dist[node] = .96*distance(self.nodes[node], destination)
            return end_dist[node]

        def push(node, g, parent, clip):
            incoming = clip[:2] if clip and (departure or abs(clip[3]-clip[2]) > 1e-8) else None
            state = node, incoming
            if g >= costs.get(state, inf) or g + estimate(node) >= best:
                return
            costs[state] = g
            previous[state] = (parent, clip)
            heappush(queue, (g+estimate(node), g, next(sequence), state))

        for rank, key, t, a, b, length, forward, reverse in starts:
            cost = length * self.weight(self.edges[key][3], profile)
            if forward and (departure is None or departure==(key,True)):
                push(b, cost*(1-t)+rank*2, None, (key, True, t, 1.))
            if reverse and (departure is None or departure==(key,False)):
                push(a, cost*t+rank*2, None, (key, False, t, 0.))
        if source_node:
            push(source_node,0,None,None)
        visited = 0
        max_expansions = 26000 if extra_budget else 7500
        while queue:
            estimate_total, g, _, state = heappop(queue)
            node, incoming = state
            if estimate_total >= best:
                break
            if g != costs[state]:
                continue
            visited += 1
            if visited > max_expansions:
                break
            for cost, suffix in targets.get(node, ()):
                if g+cost >= best or (suffix and abs(suffix[3]-suffix[2]) > 1e-8 and
                                      not self.permits_turn(incoming, suffix[:2])):
                    continue
                best = g + cost
                solution = [suffix] if suffix else []
                step = state
                while step is not None:
                    parent, clip = previous[step]
                    if clip: solution.append(clip)
                    step = parent
                solution.reverse()
            for other, key, forward in self.adjacency.get(node, ()):
                if allowed is not None and key not in allowed:
                    continue
                if not self.permits_turn(incoming, (key, forward)):
                    continue
                length, kind = self.edges[key][2:4]
                push(other, g + length*self.weight(kind, profile), state,
                     (key, forward, 0. if forward else 1., 1. if forward else 0.))
        if solution:
            length = sum(self.edges[key][2]*abs(end-start) for key, _, start, end in solution)
            if length <= max(8000, 2.45*distance(origin, destination)+12000):
                return solution
        return None

    def geometry(self, course):
        from shapely.ops import substring

        coordinates = []
        for key, _, start, end in course:
            vertices = self.shape(key)
            if len(vertices) < 2 or abs(start-end) < 1e-8:
                continue
            clipped = list(substring(LineString(vertices), start, end, normalized=True).coords)
            if coordinates:
                if distance(coordinates[-1], clipped[0]) > 3:
                    return []
                if clipped[0] == coordinates[-1]:
                    clipped = clipped[1:]
            coordinates.extend(clipped)
        if len(coordinates) < 2:
            return []
        line = LineString(coordinates)
        points = list(line.simplify(.00004, preserve_topology=False).coords)
        length = 0.
        result = [[round(points[0][0],6), round(points[0][1],6), 0.]]
        for a, b in zip(points, points[1:]):
            length += distance(a,b)
            result.append([round(b[0],6), round(b[1],6), round(length,1)])
        return result

    def corridor(self, legs):
        """A train references one complete physical course or stays unresolved."""
        combined = []
        for leg in legs:
            if not leg:
                return None
            for key, forward, start, end in leg:
                if abs(start-end) < 1e-8:
                    continue
                if (key not in self.edges or not self.edges[key][4 if forward else 5]
                    or not (0 <= start <= 1 and 0 <= end <= 1) or forward != (end > start)):
                    return None
                if combined and combined[-1][0] == key:
                    old = combined[-1]
                    if old[1] != forward or abs(old[3]-start) > 1e-7:
                        return None
                    combined[-1] = (key, forward, old[2], end)
                    continue
                if combined:
                    old_key, old_forward, _, old_end = combined[-1]
                    exit = self.edges[old_key][1 if old_forward else 0]
                    entry = self.edges[key][0 if forward else 1]
                    if exit != entry or abs(old_end-int(old_forward))>1e-7 or abs(start-int(not forward))>1e-7:
                        return None
                    if not self.permits_turn((old_key, old_forward), (key, forward)):
                        return None
                combined.append((key, forward, start, end))
        return combined or None
