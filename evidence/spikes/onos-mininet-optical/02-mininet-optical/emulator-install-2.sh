#!/bin/bash
# TASK-A3-001 emulator container: continuation of install after PEP 668 failure.
# Proven-workaround per task brief: remove EXTERNALLY-MANAGED marker inside the
# disposable container (documented deviation; container is throwaway).
set -ex
export DEBIAN_FRONTEND=noninteractive
export PIP_BREAK_SYSTEM_PACKAGES=1

# PEP 668 opt-out (per task brief's proven MN_CMD note)
rm -f /usr/lib/python3.*/EXTERNALLY-MANAGED

# --- Mininet (re-run; apt steps idempotent, pep8->python3-pep8 patch already applied) ---
cd /opt/mininet
timeout 1500 ./util/install.sh -nv

# --- Mininet-Optical at pinned commit ---
git clone https://github.com/mininet-optical/mininet-optical.git /opt/mininet-optical
cd /opt/mininet-optical
test "$(git rev-parse HEAD)" = "7ba048f4b91413baf1e0e916fa4d2bc3d963bea7"
make depend
make install
python3 -c 'import mnoptical; print("mnoptical import OK:", mnoptical.__file__)'
which mn ovs-vsctl python3
mn --version 2>&1 | head -2 || true
