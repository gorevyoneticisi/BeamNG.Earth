"""Props on the roads: which street objects (benches, bins, bus stop poles and shelters, hydrants, bollards, signs ...)
a place's road tiles stand on the drawn carriageways. Builds the road tiles within N tiles of the point as the server
does (blockworker.roads_tile, the revisit cache off), takes the props each tile writes (roads.write_tile's props) and
sets each prop's point against the tile's ground carriageways (buildings.carriageway_segments: road_specs' widths, the
placement, the tapers; no driveways or lot aisles). A prop counts as on the road when its point is more than TOL_M
inside a carriageway's edge.
    python tools/propsroadscan.py LAT LON [--n 2] [--left-hand] [--out DIR]
Prints, per model group, the props built and the ones on the road, and writes DIR/props.json with each prop on the
road (group, lat, lon, depth into the asphalt, the road's half width). Props over a ground road on a bridge deck or a
gantry over the lanes count too: read the group names (a sign gantry belongs there, a bench does not)."""
import argparse
import json
import logging
import os
import queue
import sys
import time
from collections import Counter

os.environ.setdefault("BNE_REVISIT", "off")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "server"))
sys.path.insert(0, os.path.join(ROOT, "tools"))
try:
    import npyfirst  # noqa: F401
except ImportError:
    pass
import numpy as np  # noqa: E402

TOL_M = 0.3         # m inside a carriageway's edge: on the road
DEEP_M = 2.5        # m inside: past a kerbside parking lane (a parked car's centre stands ~1 m in)
PARKED = "(parked car)"


def depth_into(px, py, seg, half):
    """Per point: how far inside the nearest carriageway it stands (m, > 0 inside), and that carriageway's half width."""
    a = seg[:, :2]
    b = seg[:, 2:4]
    ab = b - a
    ll = np.maximum((ab * ab).sum(1), 1e-12)
    out_d = np.full(len(px), -np.inf)
    out_h = np.zeros(len(px))
    for i, (x, y) in enumerate(zip(px, py)):
        p = np.array([x, y])
        t = np.clip(((p - a) * ab).sum(1) / ll, 0.0, 1.0)
        q = a + ab * t[:, None]
        d = np.hypot(*(p - q).T)
        inside = half - d
        k = int(np.argmax(inside))
        out_d[i] = inside[k]
        out_h[i] = half[k]
    return out_d, out_h


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("lat", type=float)
    ap.add_argument("lon", type=float)
    ap.add_argument("--n", type=int, default=2, help="road tiles from -n to n-1 on each axis (256 m each)")
    ap.add_argument("--left-hand", action="store_true")
    ap.add_argument("--country", default=None)
    ap.add_argument("--offline", action="store_true", help="the cache only (no downloads)")
    ap.add_argument("--cache-dir", default=os.path.expanduser("~/.cache/beamng-earth"))
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    logging.basicConfig(level=logging.WARNING)
    os.makedirs(a.out, exist_ok=True)
    tiles_dir = os.path.join(a.out, "tiles")
    os.makedirs(tiles_dir, exist_ok=True)

    import blockworker
    blockworker.init(a.cache_dir, a.offline, True, True, True, True, queue.Queue(), 30, blockworker.AIRPORTS_POINTER, True)
    import buildings as B
    import dem as demmod
    import geodesy
    import roads

    captured = {}
    orig = roads.write_tile

    def capture(out_dir, vfs_dir, aid, tx, ty, chunks, *args, **kw):
        # (write_tile(out_dir, vfs_dir, aid, tx, ty, chunks, walks, road_mesh, deck_mesh, bld, props, ...))
        props = list(kw.get("props") or (args[4] if len(args) > 4 else None) or [])
        park = list(kw.get("park") or (args[6] if len(args) > 6 else None) or [])
        # (parked cars: [x, y, ...] rows, written apart from the props; counted as the group PARKED)
        captured[(tx, ty)] = props + [[PARKED] + list(r) for r in park if len(r) >= 2]
        return orig(out_dir, vfs_dir, aid, tx, ty, chunks, *args, **kw)
    roads.write_tile = capture

    frame = geodesy.EnuFrame(a.lat, a.lon)
    zoom = demmod.zoom_for(a.lat, 2.5)
    st = blockworker._s
    urban = st.surface.urban if getattr(st, "surface", None) is not None else None
    built, on_road, deep, rows = Counter(), Counter(), Counter(), []
    t0 = time.time()
    for tx in range(-a.n, a.n):
        for ty in range(-a.n, a.n):
            t1 = time.time()
            try:
                blockworker.roads_tile(1, a.lat, a.lon, zoom, tx, ty, tiles_dir, "/temp/x", True, 0.0, True,
                                       a.left_hand, False, None, True, 0.0, None, a.country)
            except Exception as ex:
                print(f"tile {tx},{ty}: FAILED {type(ex).__name__}: {ex}", flush=True)
                continue
            props = [r for r in captured.get((tx, ty), []) if isinstance(r, (list, tuple)) and len(r) >= 3]
            x0, y0, x1, _y1 = roads.tile_bbox(tx, ty)
            cds = [st.md.cell(k, layers=("roads",), kind="demand")
                   for k in roads.cells_of_tile(frame, tx, ty, margin=0.0)]
            cw = B.carriageway_segments(frame, [c.layers.get("roads") for c in cds], x0, y0, x1 - x0, urban_fn=urban,
                                        widths=st.widths, left_hand=a.left_hand, force=True)
            for r in props:
                built[str(r[0])] += 1
            if cw is None or not len(cw[0]) or not props:
                print(f"tile {tx},{ty}: {len(props)} props, no carriageways ({time.time() - t1:.0f} s)", flush=True)
                continue
            px = np.array([float(r[1]) - x0 for r in props])
            py = np.array([float(r[2]) - y0 for r in props])
            dep, half = depth_into(px, py, np.asarray(cw[0], np.float64), np.asarray(cw[1], np.float64))
            n_on = 0
            for r, d, h in zip(props, dep.tolist(), half.tolist()):
                if d > TOL_M:
                    n_on += 1
                    on_road[str(r[0])] += 1
                    if d > DEEP_M:
                        deep[str(r[0])] += 1
                    la, lo, _ = frame.enu_to_geodetic(float(r[1]), float(r[2]), 0.0)
                    rows.append({"group": str(r[0]), "lat": round(float(la), 6), "lon": round(float(lo), 6),
                                 "z": round(float(r[3]), 2) if len(r) > 3 else None, "depth": round(d, 2),
                                 "half": round(h, 2), "tile": [tx, ty]})
            print(f"tile {tx},{ty}: {len(props)} props, {n_on} on a carriageway ({time.time() - t1:.0f} s)", flush=True)
    rows.sort(key=lambda r: -r["depth"])
    with open(os.path.join(a.out, "props.json"), "w") as f:
        json.dump({"place": [a.lat, a.lon, a.n], "built": built, "on_road": on_road, "deep": deep, "rows": rows}, f, indent=1)
    print(f"\n{sum(built.values())} props in {(2 * a.n) ** 2} tiles, {sum(on_road.values())} on a carriageway "
          f"({time.time() - t0:.0f} s)")
    print(f"{'group':<34} {'built':>6} {'on road':>8} {'> ' + str(DEEP_M) + ' m in':>9}")
    for g, n in sorted(built.items(), key=lambda kv: (-on_road.get(kv[0], 0), -kv[1])):
        print(f"{g:<34} {n:6d} {on_road.get(g, 0):8d} {deep.get(g, 0):9d}")


if __name__ == "__main__":
    main()
