---
description: Execute one named phase from the optical link-engineering plan
agent: lead-integrator
---

Execute only Phase $ARGUMENTS from `AI_AGENT_PLAN_OPTICAL_LINK_ENGINEERING.md`.

First read the full plan, inspect the current task/evidence ledger and verify that the phase prerequisites and prior acceptance gates are satisfied. If prerequisites are missing, report the exact blocker and perform only prerequisite work that is explicitly part of the earlier phase; do not skip gates. Use the appropriate specialist agents and their path ownership rules. Run the phase's required tests, update the durable evidence, and report changed files, PASS/FAIL/BLOCKED results, unresolved risks and the next dependency-ready task. Do not commit or push.
