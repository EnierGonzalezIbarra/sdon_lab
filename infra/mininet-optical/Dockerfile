# infra/mininet-optical/Dockerfile — TASK-A1-001 (Phase 2, gate G2).
#
# Containerized Mininet-Optical runtime. NO host-native Mininet install
# (plan Phase 2 rule). Reproduces the PROVEN A3 spike recipe verbatim:
#   evidence/spikes/onos-mininet-optical/COMMANDS.md §4b
#   evidence/spikes/onos-mininet-optical/02-mininet-optical/emulator-install.sh
#   evidence/spikes/onos-mininet-optical/02-mininet-optical/emulator-install-2.sh
#
# Container-local deviations (all documented in the A3 evidence, §4b):
#   1. pep8 -> python3-pep8 in mininet's util/install.sh (Ubuntu 24.04
#      obsoleted pep8; upstream's own Debian>=11 branch uses that name).
#   2. PEP 668 opt-out: EXTERNALLY-MANAGED marker removed from the
#      container-local system Python + PIP_BREAK_SYSTEM_PACKAGES=1. The
#      upstream Makefile invokes `sudo pip`, which strips env vars, so the
#      marker itself must go (same rationale as scripts/preflight-ubuntu.sh
#      MN_CMD note). The container is disposable; this never touches the host.
#
# Runtime requirements supplied by compose.yaml, NOT by this image:
#   - privileged: true + network_mode: host (A0 ruling, proven pattern)
#   - /var/run/openvswitch mounted from the host (ovs-vsctl/mn talk to the
#     host OVSDB; do NOT start an in-container ovs-vswitchd — one vswitchd
#     per kernel datapath, A3 COMMANDS.md §4b)
#   - no Docker socket.
ARG BASE_IMAGE=ubuntu:24.04@sha256:168a88cc61bdd95c8f871e3903d4e0a525e340c2b28a70dadd6d1503ecc7c391
FROM ${BASE_IMAGE}

ARG MININET_COMMIT=6eb8973c0bfd13c25c244a3871130c5e36b5fbd7
ARG MININET_OPTICAL_COMMIT=7ba048f4b91413baf1e0e916fa4d2bc3d963bea7

ENV DEBIAN_FRONTEND=noninteractive

# Proven apt baseline (A3 emulator-install.sh). sudo is required by the
# upstream mininet-optical Makefile; openvswitch-switch provides the ovs-vsctl
# CLI used against the mounted host OVSDB socket.
# NOTE: apt lists are deliberately NOT removed (unlike typical Dockerfiles):
# mininet's util/install.sh runs further apt-get installs internally (e.g.
# lsb-release when lsb_release is absent) and needs the lists present. The A3
# proven recipe never removed them; build 1 failed exactly here
# (evidence/phase2/02-builds/emulator-build-1-fail-lsb-release.log).
RUN apt-get update -qq \
 && apt-get install -y -qq \
      git make sudo python3 python3-pip python3-dev build-essential \
      iproute2 iputils-ping openvswitch-switch curl

# PEP 668 opt-out (deviation 2 above), AFTER the apt layer: the python3
# package itself ships /usr/lib/python3.*/EXTERNALLY-MANAGED, so removing the
# marker before apt would be undone (build 2 failed exactly here; the A3
# proven order is apt-first, marker-removal-second — emulator-install-2.sh).
# The assert below proves no marker survives.
RUN rm -f /usr/lib/python3.*/EXTERNALLY-MANAGED \
 && ! find /usr/lib -name EXTERNALLY-MANAGED | grep -q .
ENV PIP_BREAK_SYSTEM_PACKAGES=1

# Mininet at the pinned commit, installed via upstream's own installer
# (proven flags: -nv). Includes the A3-proven one-line pep8 patch.
RUN git clone https://github.com/mininet/mininet /opt/mininet \
 && cd /opt/mininet \
 && git checkout "$MININET_COMMIT" \
 && test "$(git rev-parse HEAD)" = "$MININET_COMMIT" \
 && sed -i 's/^        pep8=pep8$/        pep8=python3-pep8/' util/install.sh \
 && ./util/install.sh -nv

# Mininet-Optical at the pinned commit (asserted), built with upstream's
# Makefile (make depend && make install — the preflight/preflight-qualified
# path; sudo present as installed above).
RUN git clone https://github.com/mininet-optical/mininet-optical /opt/mininet-optical \
 && cd /opt/mininet-optical \
 && git checkout "$MININET_OPTICAL_COMMIT" \
 && test "$(git rev-parse HEAD)" = "$MININET_OPTICAL_COMMIT" \
 && make depend \
 && make install

# Build-time verification (A3 parity check; see spike 02-mininet-optical/versions.txt):
RUN python3 -c 'import mnoptical; print("mnoptical import OK:", mnoptical.__file__)' \
 && mn --version \
 && ovs-vsctl --version

# The container stays alive; topologies and the REST runner are started via
# `docker exec` (A3 proven pattern; e.g. evidence/spikes/.../a3-serve.py).
CMD ["sleep", "infinity"]