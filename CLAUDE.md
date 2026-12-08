# CLAUDE.md

@AGENTS.md

## Claude Code specifics

- **Skills** in `.claude/skills/`:
  - `add-agent`: scaffold a new kagent Agent, wire it into the coordinator, update the docs
  - `validate-lab`: run the validation ladder and interpret failures
  - `write-adr`: record an architecture decision in `docs/adr/`
- **Subagent** in `.claude/agents/`:
  - `manifest-reviewer`: review YAML diffs against the rules in AGENTS.md before you commit
- **Permissions** live in `.claude/settings.json`. Read-only `kubectl` against the local kind cluster and the `make` lint/validate targets are pre-approved. Anything that mutates a cluster or touches git remotes asks first.

## Working loop

1. Read the relevant ADRs before changing agents or the kagent version.
2. Make the change.
3. Run `make lint`. If you touched manifests, run `make validate`.
4. If you changed an agent, prompt, model or scenario, run `make eval` and keep the scorecard for the PR.
5. For non-trivial YAML changes, ask the `manifest-reviewer` subagent to review the diff.
6. Commit with a conventional message, one logical change per commit.

If a command needs `ANTHROPIC_API_KEY` and it is not set, stop and ask. Never invent or hard-code a key.
