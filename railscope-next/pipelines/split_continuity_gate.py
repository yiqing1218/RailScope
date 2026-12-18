"""Prove source segmentation preserves the same local node sequence.

This does not change admissibility or permit a switch to the crossing track.
Chronology, source provenance, endpoint direction, in-service state, physical
attributes and the itinerary are separate checks for the caller.
"""


def split_continuity(before, incoming, outgoing, crossing):
    """Return exact traversal triple if a single historical way carries it."""
    if min(len(before), len(incoming), len(outgoing)) < 2:
        return None
    if any(path.count(crossing) != 1 for path in (before, incoming, outgoing)):
        return None
    if incoming[-1] == crossing:
        x = incoming[-2]
    elif incoming[0] == crossing:
        x = incoming[1]
    else:
        return None
    if outgoing[0] == crossing:
        y = outgoing[1]
    elif outgoing[-1] == crossing:
        y = outgoing[-2]
    else:
        return None
    ix = before.index(crossing)
    if x == y or ix == 0 or ix + 1 == len(before):
        return None
    triplet = (x, crossing, y)
    source_triple = tuple(before[ix - 1:ix + 2])
    return triplet if source_triple in (triplet, triplet[::-1]) else None
