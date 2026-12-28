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
7. #1780 (bridge collision during teleport), ported onto the road fork's readiness check (roads.readyAround's
   decksOnly, core's _refreshTerrain), with its own tests.
8. #1516 "Map ahead", in pieces: its standalone commits (tree cells, traffic islands, town signs, rivers, the block
   reach step) and, ported by hand, the map data along the way ahead built in processes of their own, the trees
   geotiles in their own processes (beside upstream's small-machine lane), the Windows background priority (the work
   for later in the idle class), what the car reaches within 10 s built before the server's other work (road tiles and
   blocks, budget.rush), and the predicted blocks kept in the block cache. Not in: its road-chain prefetch (upstream
   prefetches along the road itself, follow.rs's reach tree), the road tiles' patience, the loading map, and its
   later scheduling commits built on those.
9. #1556, ported: platforms over a drop without slabs where upstream has no track bed, the station-outline rule,
   piers kept off motorway and trunk verges. Its rail bridge ends over motorways are not wired (the road fork's spans
   do that).
10. #1510: generic crop plants on cropland (GENERIC_CROP after upstream's BUSH; the masks keep crops outside New
    Zealand).
11. #1129: mapped boundaries (walls, fences, hedges) and gate openings; its conflicts drafted by gemini-3.8-flash and
    reviewed and corrected here.
12. #1156: park paths and promenades, sports pitch lines and mown turf (BNE_PARKS / BNE_PITCHES, on). Fixed for today's
    dev: the park test splits at the park's edge (upstream's _merc_k moved the bushes' median), the paver texture
    and the red cycleway material use DDS.
13. #1130: mapped hedges from the game's stock hedge foliage (only its own commit was new, on top of #1129). Fixed for
    today's dev: its trees.update wrapper passes upstream's fill and cover flags (new shapes came all at once), a
    replaced hedge tile is retired like dropKey's, the hedge handoff touches only hedge tiles' visibility.
14. #1512: fictional storefronts, mall frontages and mapped roadside signs (opt-in, Settings > Experimental).
15. #1669: a paved-road colour selector.
16. #1247: Poland's official LoD1 building outlines, downloaded on demand (opt-in, BNE_PL_LOD1=1). Fixed for today's
    dev: IGN_BDTOPO stays a trusted footprint source; upstream's newer test_mapdata stand-in passes lod1 on.
17. #1485: Polish road signs and named locality boards (resolved by hand). Fixed for today's dev: its key-time
    revisit scope no longer hidden by upstream's build scope (a short read for the key keeps the tile retryable
    and unkept), test stand-ins take upstream's newer arguments. Its optional plate preparer needs resvg-py and
    runs from a source copy only, as in the PR.
18. #1492: Hong Kong's lamp posts as mapped street lamps (resolved by hand: kept beside upstream's MEASURED sources;
    hklamps calls road_specs without left_hand, as upstream reads the driving side from the layer).
19. #1425: France's BD TOPO hedgerows (resolved by hand: upstream's group table kept, the cypress and olive groups
    used where the tiles list them, poplar and the Mediterranean mix otherwise; vegetation VERSION 37).
20. #1483: drive a real bus line from OpenStreetMap (resolved by hand: the route profile threaded through upstream's
    setStops). Fixed: gtfsbus closes the feed's zip before removing it (Windows refused the unlink).

## Left out, and why

Superseded by the road fork's 3D solve (written for dev's grading, which the fork replaces): #997, #1375, #1502,
#1524, #1528, #1538, #1765's grading commits. #1779's markings commit builds on those #1765 base commits.

#1438: upstream's review found four bugs (speed in a persistent cache key, persisted fallback grading, a Lua queue
that can drop road messages, a decode budget bypass); #1516's pieces cover the high-speed scheduling.

Superseded by upstream's own later fix: #1257, #1277, #1286, #1394, #1479, #1560. #1605: upstream took a reduced
version and parked the landing part after review.

No effect on play (tools only): #1313, #1523. #1388: replaced by its split, #1621-#1624.

Not taken: #1449 (Hong Kong road heights: rewrites code the road fork replaced), #1615 (replaces upstream's 3dmr
bridge plumbing).

Queued (need a hand port; most conflict with the road fork or with upstream's newer code): #1423,
#1424, #1425, #1485, #1492, #1512, #1669, and not yet tried: #1130, #1156, #1177, #1392, #1453, #1483,
#1509, #1571, #1663.

Upstream already merged parts of these in slices, so their open heads are not merged raw: #1214, #1232, #1249,
#1328, #1484, #1545, #1566, #1574, #1588, #1607, #1612, #1613, #1625, #1635, #1693, #1713, #1714.

## Rebuilding the Rust module

`python tools/build_native.py` (release; `--fast` for a quicker development build). Rust 1.100 and Visual Studio
2022 are installed on this PC. earthfast VERSION and fast.MIN_VERSION are 708 (above dev's 703 and the reverted fork's
706); a merged PR's own kernel number stays below it.

## Fixes made in this build after merging

Found by the test suite and pyflakes: an undefined name in #1595's sidewalk sides (every road specs build failed); a
typo in #1469's round shield; #1542's German states missing from the accepted imagery names; #1715's lake-ice
material dropped when the far-tile material file is written; #1404's balcony and loggia shapes named so the engine
never drew them; #1154's PNG textures (made DDS) and its new picnic columns (older files, the batched read and the row
cache lost them); the city packs' materials no longer last in the list; the road processes' and earthd's
geotile keys made the same way; upstream's building archives skipped (#1446's columns).

## Tests on this PC

The simulated drive (test_integration_drive) passes, and all 205 Lua test modules. Server modules that still fail:
the ones that already failed on the road-fork base here (Windows-only tests, timeouts on this laptop, the fork's
unfinished grading and road-law tests), #1778's and #1595's tests written for dev's grading, test_cisbuildings's
baked-data check (it needs a commit only its author has), test_determinism (#1179's and #1154's maths are not the
cross-platform kind; every player on Windows builds alike), and one Hong Kong / France fixture interplay
(test_hkbuildings).

## Releases, the fork and the server kit

- Public fork: https://github.com/gorevyoneticisi/BeamNG.Earth (branch `merged`, the default). VERSION is
  `<upstream version>.<n>` (now 1.11.6-beta.merged.3) with `merged.<n>` counting this build's releases (semver: it sorts above 1.11.4-beta and its dev
  builds, so the update check does not offer upstream's).
- The packaged app's update check, the BeamMP "install the app" link, the in-game update notice and bug reports point
  to the fork (`updates.REPO`); data sources stay upstream.
- A release has two assets: `BeamNG.Earth-<version>.exe` (tools/build_app.py; PyInstaller 6.22.3 with the
  bootloader built by tools/build_bootloader.py) and `BeamNG.Earth-BeamMP-Server-<version>.zip`
  (tools/package.py --beammp). Build both from the tagged commit with the release earthfast build installed.
- `server-kit/`: the BeamMP server in Docker with a web UI that installs the newest release's server zip (README.md
  there). The homelab runs it from a sparse clone of the fork.

Left out in round 3 (2026-12-20), for now:
- #1362 (standalone paths and driveways, opt-in): overlaps #1156's park paths, and its author tested it only without
  #1156; both on would draw footways twice. Its driveways and lit-path lamps could be ported, exclusive of #1156.
- #1453 (autodrive cruise offset): conflicts in 11 files; not detail work.
- #1571 (snow and winter road sync): not taken. It restructures snow.py's provider around per-cell tables and wind
  (snowwind.py) against an older snow.py; upstream has since built its own local-weather snow field (S1), site
  tracking and road-skin commits (_commit_roads, snow_roads_changed) on the same code. A port would redesign one
  onto the other.

Known failure added by the merges, not by a bug: test_vegetation's CellKeyTest pins upstream dev's default identity
(the road fork's road facts version and a merged PR's forest key differ).
- #1509 (Bulgaria): upstream merged #1504 (Bulgarian road and direction signs); the shared sign atlas (a generated
  texture) conflicts; its speed defaults, markings and Sofia paving would need picking apart from the signs.
- #1424 (French vineyards and olive groves from the RPG) and #1423 (lavender rows, the same RPG source): #1424 rewrites
  vineyard_items, which upstream has since rebuilt (rows down the slope, row fill to the field's edge); the parcel
  fallback would need redesigning onto upstream's rows.
- #1663 (lossless cell store and sharded map packs): a new on-disk format for the map and plan caches, active as
  soon as the native module has it (step 1 of #1659); its mapdata.py conflicts are against cache code upstream has
  reworked since (stand-ins, CIP, the mirror). Not taken without a decision to change the cache format.
- Deferred to a session of their own (size, and the areas they touch): #1392 (trams: 48 conflicts, 5 in grading.py,
  which the road fork replaced, and 14 in railways.py against upstream's railway rework, with native changes) and
  #1177 (Australian scenery: 73 conflicts). #1453 (autodrive cruise offset) and #1362 (paths and driveways, overlapping
  #1156) stay set aside as before.

## The drivability fork reverted (merged.4, 2026-12-20)

The fork's 3D road solve made the build unplayable on the player's laptop: a first drive in Ahmedabad ran 54 block
solves, ~5,300 s of solver time (median 54 s a block, up to 396 s, some with no answer), the ground held back and the
game at ~30 fps while it ran, for 15 minutes standing. The fork has no switch back to another height pipeline, so it is
reverted whole (git revert -m 1 9383504ba8, 1,185 commits): the build grades roads with upstream dev's code again.
The later PRs stay; what they had been adapted to on the fork was put back on dev's API (left_hand parameters, the
4-field road rows, readyAround with #1780's decksOnly, #1556's platform rule without the track bed). earthfast VERSION
and fast.MIN_VERSION are 707 so the fork's 706 module, whose kernels have other signatures, never loads. The fork can
come back later as a revert of the revert, once its solve is fast enough.

## Piers through lower decks, and the deck solve's cost (2026-12-20)

At a Yokohama interchange (35.43644 N, 139.66574 E) an upper expressway's pier stood through the ramp under it.
roadmesh._piers_clear did drop such piers, but it looked only at the deck chunks the deck mesh draws itself: with
BNE_ROADSYS=surface (the road revamp switch) the road system draws the decks and their chunks are hidden ("rs_hide"),
so the check saw none of them; it also measured to a deck's nearest point, not its segments, which misses a shaped
deck's long straight rows. Now:

- roads.pier_sites takes the decks round the part (BridgeProfiles._pier_decks: the chain's own parts at their solved
  heights, the cells' other bridge parts by map level) and moves a pier along its span off them, as it does off a road
  under it, or leaves it out. BNE_PIER_DECKS=off: as before.
- roadmesh._piers_clear tests each pier's footprint across its deck against every deck chunk of the tile and its
  context, the hidden ones included, by segment (roads.pier_hits_deck).
- Not covered: railway bridges' piers (earthfast rail_pier_sites keeps them off ground roads and footways only).

The road tiles' slow stages there were the bridge chains' height solve (about two thirds of the stack samples of the
road processes), with two parts of it doing quadratic work on long decks:

- dnp.convolve: a moving average (roads._curve_try's vertical curves, windows up to 1,600 m) summed every window
  in full, an (n, m) temporary of 60-190 MB a call; now from one running sum (dnp._box). 27 ms to 0.09 ms for a 3 km
  deck's window, the heights within 1e-10 m.
- roads._ground_envelope: the whole (n, n) table in blocks, ~210 ms a call on a 3 km chain, twice per part per
  solve; now earthfast.deck_tents' two sweeps (a straight fall) or a parabola envelope (the crest floor), 0.2-2.6 ms,
  the same values (the parabolas' bit for bit, the straight fall's within 1e-13 m). BNE_ENVELOPE_FAST=off: the table.
- roads.pier_sites tests the road segments near the part only (it tested every road of the chain's cells for every
  pier candidate); same answers.

The cache key holds the server's code, so after this update every place is built again on its first visit.

## Upstream 1.11.6 and its newest PRs (1.11.6-beta.merged.1, 2026-12-22)

Merged: upstream dev at 8c09ea1d64 (1.11.6 beta: the Overture 2026-12-16.0 index, release tools), and these open PRs:

- Speed: #1997, #2004, #2012 (Revamped roads: the road network, deck tops and junction layout made once, or with less
  work), #1936, #1945, #1956, #1964, #1974 (the bridge height solve in Rust).
- Roads and bridges: #2098 (piers and trusses out of the lanes below), #2077 (railway bridges over roads), #1988 (no
  lamp, gate or barrier in a lane), #2005 (sidewalks out of the lanes), #1995 (no ballast on a road), #2020 (piers in
  one order), #1795 (puddles on very narrow roads stopped a tile).

#2098's pier placement replaces this build's of 2026-12-20. Kept from this build: piers also clear other chains' lower
decks by map level (BridgeProfiles._lower_decks, BNE_PIER_DECKS), and roadmesh._piers_clear's check when the deck is
drawn. None of these PRs says it was tested in the game.

Not taken: #1809 and the PRs stacked on it (the Rust rewrite, unfinished); #1984, #1992, #2001, #2053, #2010, #1983,
#2019, #2022, #2047, #2079, #2082, #2085, #2105 (they conflict in the plan and road-system format numbers); #1987,
#1999 (Cargo.toml). The server kit's base image is upstream's 1.11.6-beta.

## No road dug under the sea with Revamped roads (2026-12-22, earthfast 709)

Under the Haulover bridge (Bal Harbour, 25.8988 N, 80.1246 W) two streets 0.7-1 m up were dug to -0.5 and -1.0 m for
the deck's clearance and lay under the sea. Standard roads keep a dip UNDER_SEA_M over the sea (grading.py); the
Revamped profile solve did not. native/roadsys prof.rs off_sea keeps the same rule and numbers (QP_FORMAT 12,
BNE_ROADSYS 18). That block rebuilt with the player's switches: the two streets at +0.5 m, no inland ground under the sea.

## Less repeated server work (2026-12-22)

Measured with the real server on a simulated 3 km drive in Miami Beach, everything built fresh, 8 GB, Revamped roads
off: 955 CPU-s before, 705 after (one run each; runs differ by some percent).

- The footpaths' road clip (walkways._clip_roads) is in Rust: 36 to 1.5 CPU-s. A point is cut when any road reaches it;
  before, only the nearest road's half width was looked at.
- Route shields (routerepeaters): the ways read from the road tags' file are kept in route-ways/ by release, and the
  candidates in memory also without the memberships' index. That index does not load here at the moment ("Unsupported
  route membership manifest"), and nothing was kept without it: 97 to 37 CPU-s for the sign tiles.
- The far ground's 1 km squares are shared by the processes (genfar/ in the cache, per server run): 175 renders to 54 for
  the same 44 squares. BNE_FAR_SHARED=off: as before.
- A block's photo marked again by a gas station's pad waits until 10 s after its last render (BASE_AGAIN_S): the first
  block's was made 9 times while a new place loaded.

## Less server work and memory (2026-12-23)

Compared with the build of 2026-12-22 (2bd71bbe2c): elevation tiles, road layers and sea rasters are held once in memory
shared by the processes, and searches in the road plan, islands, decks, rail and markings leave out what is out of reach.
Results are meant to be the same; a five-tile Istanbul build and a Yokohama cell were compared and are identical.

Simulated drives with the real server, no game running, 8 GB set, Revamped roads off, built results wiped before each
run. CPU-s and peak private memory of all server processes. "Before" is the better of two runs, "after" the mean of two
(the long drive: one run each). Runs of the same version differ a lot, by up to a factor of two.

| Drive | CPU-s before | after | Peak GB before | after | Late road tiles before | after |
|---|---|---|---|---|---|---|
| Miami Beach 3 km | 703 | 572 | 9.1 | 7.0 | 0 of 13 | 0 of 13 |
| Istanbul 2 km | 1045 | 969 | 12.5 | 9.7 | 4 of 12 | 0 of 12 |
| Yokohama 2 km | 1228 | 1049 | 14.7 | 12.5 | 9 of 9 | 9 of 9 |
| Berlin 2 km | 1465 | 722 | 13.9 | 9.2 | 13 of 13 | 13 of 13 |
| Stelvio 2 km | 670 | 555 | 7.7 | 4.4 | 0 of 14 | 0 of 14 |
| Miami 9.5 km | 1430 | 1233 | 9.8 | 9.5 | 0 of 38 | 0 of 38 |

Not solved: central Yokohama and Berlin still get no road tile along the route in time on a first visit, and dense
cities and the long drive go over the 8 GB set. Not yet tried in the game.

## Less server work, second part (2026-12-24)

Added since the build of 2026-12-23: finished map tiles of a visited place kept in a larger store (up to a quarter of
the cache limit), road layers decoded once and kept across most updates, viaducts planned in parts so that Yokohama's
roads are not all blocked by a few cells, the thinning of road and sidewalk lines and the paving at building fronts in
Rust, airports and distant textures without repeated work, and upstream's PRs #1718, #2101, #2188 and #2194.

Simulated drives with the real server against this build as it was on 22 December (15e834c8bcf, NOT the official version), no game running, 8 GB set, built results wiped
before each run, both versions back to back. First number: laptop limited to 35 W, second: turbo mode. One pair each.

| Drive | CPU saved | Peak memory saved | Late or missing road tiles before | after |
|---|---|---|---|---|
| Miami Beach 3 km | 49 %, 46 % | 41 %, 43 % | 0 of 13 | 0 of 13 |
| Stelvio 2 km | 45 %, 46 % | 71 %, 70 % | 0 of 14 | 0 of 14 |
| Berlin 2 km | 44 %, 39 % | 29 %, 27 % | 13 of 13 | 1 and 2 of 13 |
| Yokohama 2 km | 37 %, 42 % | 35 %, 37 % | 9 of 9 | 6 and 5 of 9 (8 in a third run) |
| Safranbolu 2 km | 37 %, 36 % | 39 %, 38 % | 0 of 12 | 0 of 12 |
| Rothenburg 2 km | 36 %, 34 % | 34 %, 33 % | 0 of 12 | 0 of 12 |
| Istanbul 2 km | 28 %, 23 % | 24 %, 21 % | 0 of 12 | 0 of 12 |

Against the OFFICIAL version (upstream dev 8c09ea1d64a, native module built the same way): 24 December, turbo mode, three
runs of each in changing order, first visits, medians. This is the comparison that counts for the project.

| Drive | CPU-s official | this build | Peak GB official | this build | Late or missing road tiles official | this build |
|---|---|---|---|---|---|---|
| Istanbul 2 km | 1060 | 728 (-31 %) | 11.9 | 8.6 (-27 %) | 0 of 12 | 0 |
| Berlin 2 km | 1513 | 975 (-36 %) | 12.5 | 9.7 (-22 %) | 13 of 13 | 1 |
| Yokohama 2 km | 1849 | 991 (-46 %) | 14.9 | 10.5 (-29 %) | 9 of 9 | 5 |
| Miami Beach 3 km | 666 | 404 (-39 %) | 9.3 | 5.3 (-43 %) | 0 of 13 | 0 |

Mean: 38 % less CPU, 31 % less peak memory. The goal of 50 % is not reached. The drives have a fixed length, so where the
official version did not finish its roads the work done is not equal. Not measured: frame time, a stay until all is loaded.

Tests: 747 server test files, no failure that the build of 22 December does not have. test_integration_drive: 5 parts pass, 4 fail
at "no prune of the previous anchor's files was observed"; the one of the four tried on that build fails there too.
Not solved: Yokohama's first visit still has late roads, and it goes over the 8 GB set. Installed on 24 December and played once by its user: loads faster, more playable, CPU still at 100 % at times.

## Upstream dev of 27 December (2026-12-27, earthfast 710)

Upstream `dev` 701504ac41a merged in (195 commits after 8c09ea1d). 37 files conflicted. Where upstream took a newer
copy of a pull request this build already had (German bridge railings #1587, ghost traffic #1769, mapped footpaths
#1614, plain motorway lane tags, the sea tilt and Japan's parked cars, which are our #2175 and #2176), upstream's
copy is used. Own additions are kept. The vegetation cache starts again once (version 38).

Tested on this PC with the module built from this source:

- Server tests: 752 files (without test_integration_drive), 13,142 passed, 216 failed; no failure that the build
  before did not have (it had 220).
- Mod script tests: 209 modules, all passed. Native tests: 828 passed, 4 failed, the 4 known on this PC.
- Berlin, 2 km drives without the game, three each in changing order, Balanced power mode (35 W): CPU 1070, 1015, 1069 s
  against 1075, 1081, 1025 s for the build before; 1, 0, 1 late road tiles against 1, 1, 0. No gain and no loss.

Not tested: the game itself, other places, multiplayer.
Not in it: upstream's open #2136, #2141, #2161, #2197, #2200, #2201, #2203.

A first module of this merge was wrong: cargo took the pyo3 of another worktree from a shared target folder.
`test_rule_row_slice_refs` found it. Touch `native/earthfast/vendor` before a build in a shared target folder.

## Upstream dev of 28 December (1.11.6-beta.merged.2, 2026-12-28, earthfast 710)

Upstream `dev` 5390f8a389e merged in. 64 files conflicted, most because upstream merged pull requests this build already
had (#1154 local points of interest, now off by default; #1221, #1281, #1328, #1446, #1477, #1480, #1483 bus lines, #1583,
#1661, #1662, #1726, #1757, #1758 and others): upstream's versions are used. #2243's runway rows replace this build's own.
#1362 (standalone paths, off by default) is in it beside this build's park paths: with both on, paths may be drawn twice.
Dropped: Västtrafik's timetable source; upstream's bus lines read OpenStreetMap alone. Upstream's building archives are
read again (this build's extra columns for them are gone).

Tested on one Windows PC: 762 server test files (without test_integration_drive): 13,491 passed, 238 failed. Of the
failures the build before did not have, merge mistakes were fixed and their files run again; what is left:
test_airportgrade's run file test and test_session_temp_cleanup's live process test (both fail on upstream's dev on this PC
too) and test_lod2roofs_today (Tallinn's houses: this build's own rules for the former Soviet Union). 215 mod script test
files passed. The native module's source is the one of 27 December (828 tests passed, 4 known failures).

Not tested: the game itself, multiplayer.

## Four fixes (1.11.6-beta.merged.3, 2026-12-28, earthfast 711)

Found by the automated reviews of #2137, #2276 and #2277. No newer upstream in it: `dev` was still 5390f8a389e.

- Revamped roads: the rule against digging a road under the sea (709) held every ground knot at its own ground, so on
  ground from -1 to 0.5 m a road with no bridge near it lay on the peaks of the elevation data, 0.08 to 0.25 m up in a
  synthetic test. It may now come down to the lowest ground within 20 m, at most 0.3 m under its own; in that test it is
  the same as on high ground. QP_FORMAT 13, BNE_ROADSYS 19: Revamped roads are built again once.
- Idle plan sets (plansetmem): shortening one while another thread kept its slopes on it could raise. Not seen in play.
- Mapped level ranges (roads.home_ranges): the kept list is copied out, as in #2274; before, a caller could change it.
- Line thinning: lines of 8 columns stay with numpy, whose sum is not left to right there.

Tested on one Windows PC with the module built from this source: 763 server test files, 13,506 passed, 226 failed; new
against the build of 27 December are only the three named in the section before (airportgrade, session_temp_cleanup,
lod2roofs_today); four others failed once in the full run and passed alone. Native road system tests: 143 passed. The
mod is the one of merged.2. Not tested: the game itself, multiplayer, a real place by the sea.
