## What and why

<!-- One or two sentences. Link the ADR if this implements a decision. -->

## Checklist

- [ ] `make lint` passes
- [ ] `make validate` passes (if `agents/`, `demo/` or `platform/` changed)
- [ ] `make eval` passes and the scorecard is pasted below (if agents, prompts, models or scenarios changed)
- [ ] No secrets in files, values or commit messages
- [ ] New agent tools are read-only, or an ADR allows them and they set `requireApproval`
- [ ] README / docs updated
