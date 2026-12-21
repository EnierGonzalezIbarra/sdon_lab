# OpenCode configuration: Optical Link Engineering extension

This is a project-local OpenCode configuration bundle for executing the AI-agent plan in `AI_AGENT_PLAN_OPTICAL_LINK_ENGINEERING.md` against the `sdon_lab` repository.

## Contents

```text
.opencode/
├── opencode.json
├── agents/
│   ├── lead-integrator.md
│   ├── schema-catalogue.md
│   ├── analytical-engine.md
│   ├── cli-reporting.md
│   ├── simulation-adapters.md
│   ├── independent-verification.md
│   └── documentation-evidence.md
└── commands/
    ├── optical-start.md
    ├── optical-phase.md
    ├── optical-resume.md
    ├── optical-audit.md
    └── optical-status.md
```

The archive also contains a copy of the implementation plan at the repository root path.

## Installation

1. Start from the root of the extracted `sdon_lab` repository. The directory should contain `scripts/labctl`, `topology/`, `qot/`, `orchestrator/` and `models/`.
2. Extract this archive into that repository root, preserving the `.opencode/` directory. Review the existing Git status first. The included plan is a copy of the plan supplied for this work; preserve your own edits if you have modified it.
3. Ensure OpenCode is installed and configured with a working provider/model. This bundle deliberately does not select a model or store API keys; it uses your normal OpenCode provider configuration.
4. Start OpenCode from the repository root:

   ```bash
   opencode
   ```

5. In the TUI, run:

   ```text
   /optical-start
   ```

   This asks the lead agent to execute the complete plan, starting with the baseline phase. For controlled incremental execution, use `/optical-phase 0`, `/optical-phase 1`, and so on. Use `/optical-resume` to continue from task/evidence records, `/optical-status` to inspect progress, and `/optical-audit` for independent acceptance.

## Agent model

- `lead-integrator` is the default primary agent and owns coordination, interface freeze, phase gates and integration.
- `schema-catalogue` owns schemas, catalogues, profiles and wavelength resolution.
- `analytical-engine` owns unit-safe physical calculations.
- `cli-reporting` owns the additive `labctl linkcalc` CLI and reports.
- `simulation-adapters` owns optional, capability-checked GNPy/Mininet-Optical adapters.
- `independent-verification` owns independent golden, property, negative and regression verification.
- `documentation-evidence` owns user documentation and evidence guides.

Specialists are subagents. The lead must freeze contracts and assign non-overlapping file ownership before parallel work. A specialist cannot launch more agents.

## Safety and execution behavior

- Shell commands ask for approval by default. Git inspection and common Python test/lint commands are allowlisted. Docker lifecycle operations and other commands require approval.
- `git push`, hard reset, clean, Docker system prune and `docker compose down -v` are blocked by configuration.
- File edits ask for approval by default. Each agent has narrowly scoped edit permissions for its assigned paths; the lead can edit only integration/ADR/task paths without additional approval.
- `.env` edits are blocked. Do not put credentials in repository files.
- The config does not auto-commit or push changes. Review diffs and make commits yourself.

Permission rules are not a substitute for reviewing shell commands. OpenCode's command matching is based on the full command string; unfamiliar commands, dependency installation, container operations and external downloads should be reviewed before approval.

## Model selection

No provider/model is hard-coded. Use a capable coding model with a large context window for `lead-integrator`; specialist agents inherit the selected model unless you configure per-agent model overrides in their frontmatter. Do not add API keys to this project configuration.

## Important notes

- This bundle is designed for the current OpenCode V2 configuration format (`permissions`, `shell`, `subagent`). It is not a legacy OpenCode V1 configuration.
- Check `opencode --version` and consult the current official docs if your installed version rejects a config property.
- The `experimental.todo` setting enables task tracking; `experimental.subagent_depth: 1` limits subagent nesting.
- OpenCode's project config is `.opencode/opencode.json`, with agents and commands discovered below `.opencode/agents/` and `.opencode/commands/`.
