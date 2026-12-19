"""Find directional station-port repair witnesses on an admitted track graph.

Return at most one minimum-distance witness per destination. This is not a
route enumerator and is not evidence that a dated train used any witness.
Track tuples are (start_node, end_node, metres, class, forward, reverse).
Port tuples are (track_id, forward, fraction), where 0 < fraction < 1.
Clips are (track_id, forward, entry_fraction, exit_fraction).
"""
from collections import defaultdict
from heapq import heappop, heappush
from math import inf


def directed_port_witnesses(tracks, adjacency, permits_turn, origin, destinations):
    """Dijkstra on (node, incoming track, orientation), not node alone."""
    def admitted(port):
        track_id, forward, fraction = port
        edge = tracks.get(track_id)
        return edge is not None and 0 < fraction < 1 and edge[4 if forward else 5]

    if not admitted(origin):
        return {}, 0
    goals_at = defaultdict(list)
    witnesses = {}
    start_edge, forward, fraction = origin
    for goal in destinations:
        if not admitted(goal):
            continue
        edge_id, toward_end, end_fraction = goal
        edge = tracks[edge_id]
        delta = end_fraction - fraction
        if edge_id == start_edge and toward_end == forward and abs(delta) > 1e-8 and (delta > 0) == forward:
            witnesses[goal] = edge[2] * abs(delta), ((*origin, end_fraction),)
        goals_at[edge[int(not toward_end)]].append(goal)
    if not goals_at:
        return {}, 0

    edge = tracks[start_edge]
    start = (edge[int(forward)], start_edge, forward)
    dist = {start: edge[2] * abs(int(forward) - fraction)}
    previous = {}
    queue = [(dist[start], start)]
    visited = 0
    while queue:
        metres, state = heappop(queue)
        if dist[state] != metres:
            continue
        node, incoming, incoming_direction = state
        visited += 1
        for goal in goals_at.get(node, ()):
            edge_id, toward_end, end_fraction = goal
            if not permits_turn(node, (incoming, incoming_direction), (edge_id, toward_end)):
                continue
            weight = metres + tracks[edge_id][2] * abs(end_fraction - int(not toward_end))
            if weight >= witnesses.get(goal, (inf,))[0]:
                continue
            current = state
            clips = [(edge_id, toward_end, int(not toward_end), end_fraction)]
            while current != start:
                _, edge_id, toward_end = current
                clips.append((edge_id, toward_end, int(not toward_end), int(toward_end)))
                current = previous[current]
            clips.append((*origin, int(forward)))
            clips.reverse()
            if len({clip[:2] for clip in clips}) == len(clips):
                witnesses[goal] = weight, tuple(clips)

        for next_node, edge_id, toward_end in adjacency.get(node, ()):
            edge = tracks.get(edge_id)
            if (edge is None or not edge[4 if toward_end else 5]
                    or edge[int(not toward_end)] != node or edge[int(toward_end)] != next_node
                    or not permits_turn(node, (incoming, incoming_direction), (edge_id, toward_end))):
                continue
            successor = (next_node, edge_id, toward_end)
            weight = metres + edge[2]
            if weight < dist.get(successor, inf):
                dist[successor] = weight
                previous[successor] = state
                heappush(queue, (weight, successor))
    return witnesses, visited
