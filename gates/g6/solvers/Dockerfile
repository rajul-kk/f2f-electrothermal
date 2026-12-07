# G6 solver image: G2's pinned solver image (opentsense:g93a, sha256:76e26852...) plus three patches that let each
# solver take a per-cell factor on its top heat-transfer coefficient from a file named by an environment variable
# (PACT_TOP_HTC_FACTOR, TDICE_TOP_HTC_FACTOR, HOTSPOT_SINK_HTC_FACTOR). Without the variable each solver runs its
# unpatched arithmetic. Built by gates/g6/solvers/build.sh; G2-G5 stay on the base image.
FROM opentsense:g93a@sha256:76e2685256694157a3b1937008377de4f8554be7b712776f88dbbde878716e98
COPY pact-top-htc.patch 3d-ice-top-htc.patch hotspot-sink-htc.patch /tmp/
RUN cd /opt/pact && patch -p1 < /tmp/pact-top-htc.patch && \
    cd /opt/3d-ice && patch -p1 < /tmp/3d-ice-top-htc.patch && \
    { make > /tmp/ice.log 2>&1 || { tail -60 /tmp/ice.log; exit 1; }; } && test -x bin/3D-ICE-Emulator && \
    cd /opt/hotspot && patch -p1 < /tmp/hotspot-sink-htc.patch && \
    { make SUPERLU=1 hotspot > /tmp/hs.log 2>&1 || { tail -40 /tmp/hs.log; exit 1; }; } && test -x hotspot
