"""Fork only: every message of two worldlab captures compared, and in what the road graphs differ (counts, no map data)."""
import json
import sys
sys.path[:0] = ["tools/worldlab", "server"]
import report
import scene


def walk(a, b, path, out):
    if type(a) is type(b) and isinstance(a, dict):
        for k in sorted(set(a) | set(b), key=str):
            walk(a.get(k), b.get(k), path + ("{}" if len(a) > 40 else "." + str(k)), out)
    elif type(a) is type(b) and isinstance(a, list) and len(a) == len(b):
        for x, y in zip(a, b):
            walk(x, y, path + "[]", out)
    elif a != b:
        size = [f"{type(v).__name__} of {len(v)}" if isinstance(v, (dict, list, str)) else repr(v) for v in (a, b)]
        out.setdefault(path, []).append(size)


a, b = (scene.Capture(p) for p in sys.argv[1:3])
print("EVERY MESSAGE:", report.differences(a, b) or "the same")
la, lb = ({(r["m"].get("type"), str(r["m"].get("key"))): r for r in c.records if r["d"] == "in"} for c in (a, b))
for c, last in ((a, la), (b, lb)):
    print("NAVGRAPH messages", sum(r["d"] == "in" and r["m"].get("type") == "navgraph" for r in c.records))
for k in sorted(set(la) | set(lb), key=str):
    if k[0] == "navgraph" and report._content(a, la.get(k)) != report._content(b, lb.get(k)):
        out = {}
        walk(report._content(a, la.get(k)), report._content(b, lb.get(k)), "", out)
        for p, v in list(out.items())[:12]:
            print("  differs at", p[:120], len(v), "times, first", str(v[0])[:160])
