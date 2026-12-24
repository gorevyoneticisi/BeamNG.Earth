"""Which cells' tunnel plans can change the graded ground at given points, told from the map before any tunnel is solved.

A bridge chain's solve reads the graded ground at its supports and crossings. Every cell round them was planned whole,
its tunnels with it, and each tunnel network asked for the road stages of further cells: one Yokohama road tile planned
23 cells whole for a viaduct, and in 19 of them no tunnel came near a point (2026-12-23). grading._Planner._part_set
takes the road plans alone of the cells this module clears, and the heights are those of the whole plans, bit for bit.

What a tunnel plan (an open section, a mouth) can do, by planset.rs and gradebins.rs, each step taken wider than it is:
- grade the ground up to its half width + T_MAX from its line, or keep it (its cover, half width + TUNNEL_KEEP_M);
- weld a road's end that meets its own: that road's heights over WELD_TAPER_M (weld_core);
- cut a lower road's end back to its edge (trim_core), and that road, moved, the still lower ones that end on it;
- join or part the pieces counted as one road (PlanPack's rid) where ends meet, and so everything in those roads;
- be, or cease to be, what a road's end goes on into (lk, and abutment distances over up to ABUT_NEAR_M).
The plans changed in any of these ways are looked for on the cells' road plans; a cell is cleared when neither its
tunnels' lines nor one of those plans comes within its reach of a point."""
import numpy as np

SLACK_M = 0.5       # m added to every distance: the lines are mapped between the networks' frame and the plans'
JOINT_M = 0.2       # m between ends counted as one point (planset.rs end_groups: 0.1 m squares), the diagonal and more
F = np.float64


def mapped_tunnels(pl, key):
    """[(line (k, 2) in pl's frame, half width, grade rank)] every tunnel plan of cell key lies on: its own copy of each
    part grading._tunnel_sections takes, and the copy the network is solved on (TunnelProfiles._resolve: the map alone,
    nothing solved). None when they are not known (the cell is planned whole then)."""
    import geotiles
    import grading
    import mapcells
    import roads
    box = pl._clip_box(key, grading.TUNNEL_OWN_MARGIN_M)
    if box is None:
        return None
    feats = pl.md.cell(key, layers=("roads",), kind="demand").layers.get("roads")
    if feats is None or not len(feats):
        return []
    specs, chains, out = roads.tunnel_specs(feats), None, []
    for i in range(len(feats)):
        if specs[i] is None:
            continue
        for j, ring in roads._keyed(roads.TunnelProfiles.keys_of, roads.tunnel_parts, feats, i):
            if len(ring) < 2:
                continue
            r = np.asarray(ring, F)
            e, n, _ = pl.frame.geodetic_to_enu(r[:, 1], r[:, 0], 0.0)
            e, n = np.asarray(e, F), np.asarray(n, F)
            if e.max() < box[0] or e.min() > box[2] or n.max() < box[1] or n.min() > box[3]:
                continue
            half, rank = specs[i].width / 2 + grading.shoulder(specs[i]), grading.grade_rank(specs[i])
            out.append((np.stack([e, n], axis=1), half, rank))
            chains = pl._tunnel_chains() if chains is None else chains
            st = chains.store_at(float(ring[0][1]), float(ring[0][0]))
            k = (str(feats.ids[i]), j)
            with st.lock:
                got = st.done.get(st._canon_key(k))
            if got is not None:
                line = got[1]
            else:
                pool, ground, loaded = {}, {}, set()
                for p in (ring if st.CANON_LOAD else (ring[0], ring[-1])):      # (as parts_todo asks for it)
                    ck = mapcells.cell_of(float(p[1]), float(p[0]))
                    if str(ck) not in loaded:
                        loaded.add(str(ck))
                        st._load(ck, pool, ground)
                if k not in pool:       # (no solve has it: _chain_solve)
                    continue
                try:
                    comp = st._resolve(k, pool, ground, loaded)
                except roads._Capped:
                    return None
                q = k if k in comp else st._canon_key(k)
                if q not in pool:
                    return None
                line = pool[q][1]
            line = np.asarray(line, F)[:, :2]
            la, lo, _ = geotiles.world_to_geodetic(st.frame, np.c_[line, np.zeros(len(line))])
            e, n, _ = pl.frame.geodetic_to_enu(la, lo, 0.0)
            line = np.stack([np.asarray(e, F), np.asarray(n, F)], axis=1)
            if not np.isfinite(line).all():
                return None
            out.append((line, half, rank))
    return out


def _segments(lines, reach):
    """(starts, ends, reaches) of the lines' segments, a line's own reach on each."""
    if not lines:
        return np.zeros((0, 2)), np.zeros((0, 2)), np.zeros(0)
    return (np.ascontiguousarray(np.concatenate([ln[:-1, :2] for ln in lines]), F),
            np.ascontiguousarray(np.concatenate([ln[1:, :2] for ln in lines]), F),
            np.concatenate([np.full(len(ln) - 1, float(r)) for ln, r in zip(lines, reach)]))


def near(pts, segs):
    """(n,) bool: the points within its reach of any segment of segs (_segments)."""
    a, b, r = segs
    if not len(pts) or not len(a):
        return np.zeros(len(pts), bool)
    import fast
    fast.require(0, "points_near_segments")
    return np.asarray(fast._ef.points_near_segments(np.ascontiguousarray(pts, F), a, b, np.ascontiguousarray(r, F)),
                      bool)


class Reach:
    """The plans of a set as they went into its merge (plans, in order), as they came out (merged) and its PlanPack."""

    def __init__(self, plans, merged, pack):
        import grading
        self.n = len(plans)
        self.xy = [np.asarray(p.xy, F)[:, :2] for p in plans]
        self.ends = np.array([q for xy in self.xy for q in (xy[0], xy[-1])], F).reshape(-1, 2)
        self.ends_out = np.array([p.xy[k][:2] for p in merged for k in (0, -1)], F).reshape(-1, 2)
        self.of = np.repeat(np.arange(self.n), 2)
        self.rank = np.array([int(getattr(p, "rank", -1)) for p in plans], np.int64)
        abut = np.array([p.abut for p in plans], bool).reshape(-1)
        self.free = ~abut & (self.rank[self.of] >= 0)       # (the ends weld_core and trim_core take)
        self.half = np.array([p.half for p in plans], F)
        wide = np.array([float(np.max(p.widen)) if p.widen is not None and len(p.widen) else 0.0 for p in plans], F)
        # (a cutting's top is seen by every point of a BUCKET square its road's reach touches: gradebins.rs)
        far = np.array([grading.BUCKET * 1.5 if p.cut is not None else 0.0 for p in plans], F)
        self.reach = self.half + wide + grading.T_MAX + far + SLACK_M
        # (a bank or widen not as long as its line moves the plans' after it, planset.rs: nothing is cleared then)
        self.odd = any(v is not None and len(v) and len(v) != len(p.xy) for p in merged for v in (p.bank, p.widen))
        rows = [k for k, p in enumerate(merged) if len(p.xy) >= 2 and bool(
            (np.hypot(*np.diff(np.asarray(p.xy, F)[:, :2], axis=0).T) > grading.DUPE_XY_M).any())]
        self.road = np.full(self.n, -1, np.int64)
        if len(rows) != int(pack.n or 0):
            self.odd = True
        elif rows:
            self.road[rows] = np.asarray(pack.rid)[np.asarray(pack.s0)[:-1]]

    def _moved(self, tunnels):
        """(plans,) 0: as without the tunnels, 1: welded (heights, WELD_TAPER_M from an end), 2: cut otherwise."""
        import grading
        side = grading.JUNCTION_REACH_M + SLACK_M
        rank = self.rank[self.of]
        lines = [t[0] for t in tunnels]
        weld = self.free & near(self.ends, _segments(lines, [grading.CHAIN_JOIN_M + SLACK_M] * len(lines)))
        cut = self.free & (rank < max(t[2] for t in tunnels)) \
            & near(self.ends, _segments(lines, [t[1] + side for t in tunnels]))
        moved = np.zeros(self.n, np.int64)
        moved[self.of[weld]] = 1
        moved[self.of[cut]] = 2
        todo = np.flatnonzero(moved).tolist()
        while todo:
            i = todo.pop()
            xy, r = self.xy[i], self.half[i] + side
            lo, hi = xy.min(0) - r, xy.max(0) + r
            c = np.flatnonzero(self.free & (rank < self.rank[i]) & (moved[self.of] < 2)
                               & (self.ends >= lo).all(1) & (self.ends <= hi).all(1))
            c = c[near(self.ends[c], _segments([xy], [r]))] if len(c) else c
            if not len(c):
                continue
            part = None
            if moved[i] == 1:       # (its line stays: only the roads beside the stretch whose heights changed)
                s = np.r_[0.0, np.cumsum(np.hypot(*np.diff(xy, axis=0).T))]
                t = grading.WELD_TAPER_M + SLACK_M
                k = np.flatnonzero((s[:-1] <= t) | (s[-1] - s[1:] <= t))
                part = np.ascontiguousarray(xy[:-1][k]), np.ascontiguousarray(xy[1:][k])
            for j in np.unique(self.of[c]).tolist():
                if part is not None:
                    q = self.xy[j]
                    d = np.diff(q, axis=0)
                    pts = np.concatenate([q[:-1] + d * f for f in np.linspace(0.0, 1.0, 9)])
                    gap = float(np.hypot(*d.T).max()) / 16      # (half the samples' distance)
                    if not near(pts, part + (np.full(len(part[0]), r + gap),)).any():
                        continue
                moved[j] = 2
                todo.append(j)
        return moved

    def changed(self, tunnels):
        """(plans,) bool: the plans the tunnels (mapped_tunnels) could change in the merge or the pack."""
        import grading
        moved = self._moved(tunnels)
        out = moved > 0
        # the points where ends that change meet others: on a tunnel's line, on a cut road's, at a welded road's ends
        lines = [t[0] for t in tunnels] + [self.xy[i] for i in np.flatnonzero(moved == 2).tolist()]
        a, b, _ = _segments(lines, [0.0] * len(lines))
        w = self.ends[moved[self.of] == 1]
        a, b = np.ascontiguousarray(np.concatenate([a, w])), np.ascontiguousarray(np.concatenate([b, w]))
        ends, of = np.concatenate([self.ends, self.ends_out]), np.concatenate([self.of, self.of])
        out[of[near(ends, (a, b, np.full(len(a), grading.ABUT_NEAR_M + SLACK_M)))]] = True
        at = of[near(ends, (a, b, np.full(len(a), JOINT_M + SLACK_M)))]
        roads_ = np.unique(np.concatenate([self.road[at], self.road[moved > 0]]))
        return out | np.isin(self.road, roads_[roads_ >= 0])

    def segments(self, tunnels):
        """The segments a point must be out of reach of for the tunnels to be left out (near)."""
        import grading
        k = np.flatnonzero(self.changed(tunnels)).tolist()
        own = max(grading.T_MAX, grading.RANK_SIDE_FADE_M, grading.TUNNEL_KEEP_M) + SLACK_M
        return _segments([t[0] for t in tunnels] + [self.xy[i] for i in k],
                         [t[1] + own for t in tunnels] + [self.reach[i] for i in k])


class Part:
    """A plan set made of whole cells and of cells' road plans alone (grading._Planner._part_set): whole, the keys planned
    whole; reach {key: segments} of the others; decks: the cells' corrected decks (_pack_of); short: made short of
    something; count: its plans."""
    __slots__ = ("whole", "reach", "decks", "short", "count")

    def __init__(self, whole, reach, decks, short, count):
        self.whole, self.reach, self.decks, self.short, self.count = whole, reach, decks, short, count

    def reached(self, pts):
        """The cells whose tunnels can change the ground at a point of pts (n, 2)."""
        return [k for k, segs in self.reach.items() if near(pts, segs).any()]
