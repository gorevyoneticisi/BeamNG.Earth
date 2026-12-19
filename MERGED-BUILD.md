# BeamNG.Earth, combined build (local)

A local build of BeamNG.Earth that combines upstream `dev` with community work that is not (yet) in an official
release. It is not an official release and is not published anywhere. Branch: `merging` (and `merged`, the last
tested point). Base: upstream `dev` at 8c0a3c4a (2026-12-19, the 1.11.5 beta release candidate).

## How to play it

Double-click `BeamNG.Earth-Merged-Play.bat` in the game folder. It runs `launcher.py` from this folder: it copies
this build's mod into the game's user folder, starts the world server and starts the game through Steam. To go back
to the official version, start `BeamNG.Earth-1.11.4-beta.exe` (it puts its own mod back).

Everyone playing together in multiplayer needs this same build.

## What is in it

1. LorenzoBoccaccia's drivability fork (upstream PR #1565): a 3D solve for road, bridge, tunnel and interchange
   heights, retaining walls, and a 29-place drivability measure. It needs the `highspy` package (added to
   `server/requirements.txt`). Its author describes it as slower for now.
2. Road, sidewalk and bridge fixes: #1421, #1490, #1595, #1614, #1697, #1723, #1724, #1725, #1726, #1759, #1760,
   and #1778's own commit (softer paved road roughness). #1557, #1563 and #1631 were already in.
3. Speed and memory: #1221, #1468, #1477, #1570, #1583, #1661, #1662.
4. Countries: Poland #1503 #1519, Norway #1621-#1624 (opt-in: `BNE_NVDB_MARKINGS`, `BNE_NVDB_WIDTHS`,
   `BNE_NORWAY_ROCK_PORTALS`, `BNE_NVDB_SIGNS`, `BNE_SR16`), France #1422, Germany #1542 #1577 #1578 #1587
   (railings opt-in: `BNE_BRIDGE_RAILINGS`), Hong Kong #1466, Warsaw #1446, United States #1179 #1469,
   former Soviet Union #1404, Chile #1633 (`BNE_CITY_PACKS`), Eastern European trees #1608.
5. Detail and features: #494, #1154, #1381, #1640, #1671, #1673, #1715, #1757, #1758, #1764, #1781.
6. Traffic: #1281, #1620 (off by default), #1769, #1776, #1480.

## Left out, and why

Superseded by the road fork's 3D solve (written for dev's grading, which the fork replaces): #997, #1375, #1502,
#1524, #1538, #1765's grading commits.

Superseded by upstream's own later fix: #1257, #1277, #1286, #1394, #1479, #1560. #1605: upstream took a reduced
version and parked the landing part after review.

No effect on play (tools only): #1313, #1523. #1388: replaced by its split, #1621-#1624.

Not taken: #1449 (Hong Kong road heights: rewrites code the road fork replaced), #1615 (replaces upstream's 3dmr
bridge plumbing).

Queued (need a hand port; most conflict with the road fork or with upstream's newer code): #1362, #1423, #1424,
#1425, #1485, #1492, #1512, #1516 (Map ahead), #1556, #1779 (road markings), #1780, and not yet tried: #1129,
#1130, #1156, #1177, #1247, #1392, #1438, #1453, #1483, #1509, #1510, #1528, #1571, #1663, #1669.

Upstream already merged parts of these in slices, so their open heads are not merged raw: #1214, #1232, #1249,
#1328, #1484, #1545, #1566, #1574, #1588, #1607, #1612, #1613, #1625, #1635, #1693, #1713, #1714.

## Rebuilding the Rust module

`python tools/build_native.py` (release; `--fast` for a quicker development build). Rust 1.100 and Visual Studio
2022 are installed on this PC. earthfast VERSION and fast.MIN_VERSION are 706 (one above dev's 703 and the fork's
705); a merged PR's own kernel number stays below it.
