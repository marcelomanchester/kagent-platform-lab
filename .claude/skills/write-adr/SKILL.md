---
name: write-adr
description: Record an architecture decision as a numbered ADR in docs/adr/. Use when a change picks between alternatives, changes the kagent version, grants agents new tool permissions, or the user says "write an ADR" or "document this decision".
---

# Write an ADR

1. Find the next number: the highest `docs/adr/NNNN-*.md` + 1, zero-padded to 4 digits.
2. Create `docs/adr/NNNN-<kebab-slug>.md` with this structure:

   ```markdown
   # ADR-NNNN: <decision as a short statement>

   - Status: Proposed | Accepted | Superseded by ADR-XXXX
   - Date: YYYY-MM-DD

   ## Context
   What forces the decision. Facts, constraints, links.

   ## Decision
   What we will do, in one paragraph.

   ## Alternatives considered
   | Option | Pros | Cons |

   ## Consequences
   What gets easier, what gets harder, and what would make us revisit this.
   ```

3. Use status **Proposed** unless the human has accepted it in this conversation.
4. Never edit the decision of an accepted ADR. Write a new one and mark the old one `Superseded by ADR-NNNN`.
5. Link the ADR from the "Decisions" list in `README.md`.
6. Commit as `docs(adr): NNNN <slug>`.
