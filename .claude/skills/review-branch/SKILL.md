---
name: review-branch
description: Review the current branch against master before merging.
---
Diff against origin/master. Run the check-all skill. Use the security-reviewer agent
on the diff. Check the change against the matching phase in docs/blueprint.md.
Report: verdict (merge or not), blockers, smaller issues, what was not verified.
