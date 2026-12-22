# BeamNG.Earth server kit (combined build) with a web UI

A private BeamMP server for this combined BeamNG.Earth build, in one Docker container. It is on no server list:
players join with Direct Connect to the server's public address and the game port.

What is in the container:
- BeamMP's own server program, tini and the libraries, from the official image
  `ghcr.io/tecnagamer/beamng.earth-server:1.11.6-beta`.
- `webui/app.py`: the web page (settings, mods, log, console, start/stop/restart, updates). It runs the server
  process itself and needs no Docker socket. Python standard library only.
- The BeamNG.Earth plugin and client mod are downloaded by the web UI from this fork's GitHub releases (the asset
  `BeamNG.Earth-BeamMP-Server-<version>.zip`, made by `tools/package.py --beammp`), checked against the SHA-256
  GitHub gives for it, and kept in the data folder. BeamMP sends the client mod to every player who joins, so every
  player needs the BeamNG.Earth app of the same version (the `.exe` of the same release).

The setup this was made for (2026-12-19): a homelab behind CGNAT, a VPS that forwards TCP and UDP 30312 through
WireGuard to it (and masquerades), the data folder on an HDD at `/mnt/sdd2/beamng-earth-server/data`. Change the
ports and the data path in `compose.yaml` for another machine.

## First install

On the server machine:

    mkdir -p /mnt/sdd2/beamng-earth-server/data && touch /mnt/sdd2/beamng-earth-server/data/.bnge-data
    cd /mnt/sdd2/beamng-earth-server
    git clone --depth 1 --filter=blob:none --sparse -b merged https://github.com/gorevyoneticisi/BeamNG.Earth.git src
    cd src && git sparse-checkout set server-kit && cd server-kit
    docker compose up -d --build && docker logs --tail 40 beamng-earth-server

The `.bnge-data` marker tells the web UI the folder is the real data folder (without it nothing is written and the
game server is not started). Open `http://<server>:8097`, set the page password, enter the BeamMP AuthKey (free, from
https://keymaster.beammp.com) and the server name in Settings, Save. On its first start the web UI downloads the
newest bundle from GitHub; then press Start (or it starts by itself when the AuthKey is set and "Start the server when
the container starts" is on).

## Updates

- A new BeamNG.Earth release: the page shows a banner; the Updates tab installs it (the server restarts, players are
  disconnected for a moment). Players update their app to the same version.
- The web UI itself is in the release's zip too (`Panel/`): the same button installs a newer one and the page reloads.
  `webui/boot.py` starts it, and goes back to the image's own when a new one ends with an error at its start.
- The container itself (the Dockerfile, `boot.py`, `entrypoint.sh`, a new BeamMP server program), rarely; the Updates
  tab says so when a new panel needs it:

      cd /mnt/sdd2/beamng-earth-server/src && git pull && cd server-kit && docker compose up -d --build

The data folder (settings, page password, mods, the shared road plans, the installed bundle) stays.

## Files

- `compose.yaml`: ports, data folder, restart policy, the release repository (`UPDATE_REPO`).
- `Dockerfile`: the official base, python3, the web UI, `Resources/Client` linked to `/data/mods`.
- `entrypoint.sh`: a copy of `docker/entrypoint.sh` (the Docker build context is this folder); the web UI runs it
  to start BeamMP. `tests/test_webui.py` checks the two are the same.
- `webui/`: the web UI. `python tests/test_webui.py` tests it end to end with a stand-in server and a stand-in
  GitHub.

In the data folder: `ServerConfig.toml`, `store/` `bake/` `spool/` (the plugin's shared road plans and packs),
`mods/` (what BeamMP sends to players; `name.zip.disabled` is turned off), `bundle/` (the installed release),
`webui/` (settings and the hashed page password), `uploads/`, `logs/server.log`.

Forgotten page password: delete `data/webui/auth.json` and restart the container; the page then asks for a new one.
