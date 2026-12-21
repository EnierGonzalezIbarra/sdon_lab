---
description: Execute the complete optical link-engineering implementation plan from baseline through final independent acceptance
agent: lead-integrator
---

Execute the complete implementation described in `AI_AGENT_PLAN_OPTICAL_LINK_ENGINEERING.md` in this repository. Do not merely summarize or rewrite the plan.

Start with Phase 0 and do not edit implementation code until the baseline and protected-file hashes are captured. Then follow the plan's phase order and acceptance gates. Freeze interfaces before delegating. Use the configured specialist subagents with the file ownership rules. Keep the analytical engine independent from ONOS, Mininet-Optical and GNPy. Preserve the current reference diamond, topology-v1 constraints and pinned GNPy baseline.

Continue through all dependency-ready phases in order. At every gate, run its tests and record PASS/FAIL/BLOCKED with evidence. If a long run reaches a context or tool limit, leave a precise durable checkpoint in `.tasks/TASK-LE-*` and `engineering/evidence/implementation/`, including the next exact task and commands. Do not claim completion for blocked or unrun work. Do not commit, push or run destructive cleanup operations.
