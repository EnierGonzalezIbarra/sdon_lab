#!/bin/bash
# TASK-A3-001: Mininet-Optical + Mininet installation inside the emulator container
# (a3-mnoptical-spike). Recipe = preflight MN_CMD baseline + INSTALL.md Mininet step.
set -ex
export DEBIAN_FRONTEND=noninteractive
export PIP_BREAK_SYSTEM_PACKAGES=1

# --- baseline packages (preflight MN_CMD + curl for REST tests) ---
apt-get update -qq
apt-get install -y -qq git make sudo python3 python3-pip python3-dev build-essential iproute2 iputils-ping openvswitch-switch curl

# --- Mininet (INSTALL.md: required for topology examples; >= 2.3.0; ./util/install.sh -nv) ---
git clone https://github.com/mininet/mininet /opt/mininet
cd /opt/mininet
git log -1 --format='MININET COMMIT: %H %ci %s'
./util/install.sh -nv

# --- Mininet-Optical at the pinned commit (master HEAD 7ba048f...) ---
git clone https://github.com/mininet-optical/mininet-optical.git /opt/mininet-optical
cd /opt/mininet-optical
git rev-parse HEAD
test "$(git rev-parse HEAD)" = "7ba048f4b91413baf1e0e916fa4d2bc3d963bea7"
make depend
make install
python3 -c 'import mnoptical; print("mnoptical import OK:", mnoptical.__file__)'
which mn ovs-vsctl python3
