---
name: check-all
description: Run backend tests and frontend lint, type check and build, then report.
---
Run the commands in CLAUDE.md: backend pytest, then in frontend/ lint, build and
`npx tsc --noEmit`. Do not fix anything. Report a table of check, result and counts,
with the file and line for each failure.
