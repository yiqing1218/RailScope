"""Geometry-only passenger platform contact check, in a local metric projection.

This is deliberately not an interlocking, platform-assignment, or train-specific
boarding rule. A mapped stop_position may be on a platformless through track.
"""
from shapely.geometry import LineString
from shapely.ops import nearest_points

def inspect_platform_contact(stop, platforms, rails, own_rails, *,
                             contact_band=(1.4,3.5), end_clearance=0.20,
                             own_tolerance=0.35):
    """Return ranked adjacency evidence, retaining contradictions for manual audit.

    A caller must pass all mapped rail axes near the tested platform faces and
    identify the ones carrying this stop by exact source membership. Missing
    inventory is inconclusive. Contact tolerances only screen mapped geometry;
    they must never be used as an operational safety limit.
    """
    lo,hi=contact_band
    if not 0<=lo<hi or not 0<=end_clearance<hi or own_tolerance<0:
        raise ValueError('invalid metric contact tolerances')
    own=set(own_rails)
    current=any(k in rails and rails[k].distance(stop)<=own_tolerance for k in own)
    output=[]
    for label,polygon in platforms.items():
        if polygon.is_empty or not polygon.is_valid:
            output.append(dict(platform=label,distance_m=None,adjacent=False,reason='invalid_platform_geometry',blockers=[]))
            continue
        _,near=nearest_points(stop,polygon)
        distance=stop.distance(near)
        blockers=[]
        if distance>2*end_clearance:
            ray=LineString([stop,near])
            interior=LineString([ray.interpolate(end_clearance),ray.interpolate(distance-end_clearance)])
            blockers=sorted((k for k,line in rails.items() if k not in own and line.intersects(interior)),key=str)
        if blockers:reason='intervening_track'
        elif not current:reason='rail_inventory_not_confirmed'
        elif not lo<=distance<=hi:reason='edge_outside_contact_band'
        else:reason='mapped_edge_clear'
        output.append(dict(platform=label,distance_m=distance,adjacent=reason=='mapped_edge_clear',reason=reason,blockers=blockers))
    return sorted(output,key=lambda x:(x['distance_m'] is None,x['distance_m'] or 0,str(x['platform'])))
