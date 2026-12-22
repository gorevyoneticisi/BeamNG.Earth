# BeamNG.Earth BeamMP server (the combined build) with a web UI.
# The official image is the base, for BeamMP's own unmodified server program, tini and the runtime libraries. The
# BeamNG.Earth plugin and client mod are not baked in: the web UI downloads the bundle from this fork's GitHub
# releases into the data folder and installs it (the Updates tab). The base image's own plugin folder is removed:
# the one installed at each start is the bundle's. boot.py runs the web UI: this image's, or a newer one an update brought. entrypoint.sh is docker/entrypoint.sh of this tree.
ARG BASE=ghcr.io/tecnagamer/beamng.earth-server:1.11.6-beta
FROM ${BASE}

USER root
RUN apt-get update \
 && apt-get install -y --no-install-recommends python3 \
 && rm -rf /var/lib/apt/lists/* \
 && rm -rf /beammp/Resources/Client /beammp/builtin /beammp/Resources/Server/BeamNGEarth \
 && ln -s /data/mods /beammp/Resources/Client

COPY entrypoint.sh /usr/local/bin/bnge-entrypoint
COPY webui /webui
RUN chmod 755 /usr/local/bin/bnge-entrypoint \
 && chmod -R a+rX /webui \
 && chown -R beammp:beammp /beammp

USER beammp
WORKDIR /beammp
ENV WEBUI_PORT=8097 GAME_PORT=30312 UPDATE_REPO=gorevyoneticisi/BeamNG.Earth
EXPOSE 30312/tcp 30312/udp 8097/tcp
ENTRYPOINT ["tini", "--", "python3", "/webui/boot.py"]
