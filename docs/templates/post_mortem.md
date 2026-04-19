# Post-Mortem — [one-line title]

**Trigger PR**: #...
**Bug pattern**: `BUG_PREVENTION.md` item #...
**Previous occurrences**: v..., v..., v... (list commit SHAs)
**Author**: ...
**Date**: YYYY-MM-DD

## 1. What was patched each time

| Version | Commit | Symptom | Patch |
|---------|--------|---------|-------|
| v3.X.Y  | ...    | ...     | ...   |
| v3.X.Y  | ...    | ...     | ...   |
| v3.X.Y  | ...    | ...     | ...   |

## 2. Architectural root cause

What common structural feature — missing abstraction, fragmented state,
implicit contract, lack of boundary — makes this bug re-appear?
Be specific; "bad luck" and "edge case" are not root causes.

## 3. Why individual patches didn't converge

Describe why fixing the symptom in each local site does not prevent
re-appearance at new sites. (Example: five `if is_crypto` branches
scattered across modules — patching one does not patch the other four.)

## 4. Canonical fix proposed

The single architectural change that removes the possibility of this
pattern re-appearing. Must satisfy:
- [ ] Deletes more LOC than it adds (PR net-negative),
- [ ] Reduces number of places where the bug could recur from N to 1,
- [ ] Testable at the boundary, not at every call site.

## 5. Remaining items if canonical fix is not immediately feasible

List the concrete follow-up PRs needed and their order. Without this
section, a post-mortem is just an audit report in disguise.
