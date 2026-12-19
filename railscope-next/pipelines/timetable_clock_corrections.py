"""Audited service-day correction. Raw snapshots stay unchanged."""
N79_TRIP = "3800000N7900"
N79_ARRIVAL_RAW = 172140
N79_ARRIVAL = 85740
N79_PREFIX = (("ZZF", 81600, 81600), ("YSF", N79_ARRIVAL_RAW, 86700), ("LYF", 87960, 88320))
N79_END = ("WAR", 198300, 198300)


def corrected_arrival_index(trip_id, stops):
    if trip_id.rsplit(":", 1)[-1] != N79_TRIP or len(stops) != 18:
        return None
    if tuple(stops[:3]) != N79_PREFIX or stops[-1] != N79_END:
        return None
    values = [v for _, a, d in stops for v in (a, d)]
    if any(v is None for v in values):
        return None
    values[2] = N79_ARRIVAL
    if values != sorted(values):
        return None
    return 1, N79_ARRIVAL
