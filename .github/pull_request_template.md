<!--
Keep PR bodies concise and factual.
- Open as READY FOR REVIEW by default once local checks pass and the task is complete.
- Reserve Draft strictly for WIP, incomplete, or `blocked` tasks.
- Every commit must carry DCO sign-off (`git commit -s`).
- Never include secrets, tokens, internal hostnames/IPs, or third-party jars.
- See CONTRIBUTING.md for branch naming and exact Windows/Linux CI commands.
-->

## Summary

-

## Task / Block (optional)

<!-- Link task ID (e.g. `agents/tasks/<id>.json`) or block name if using `agent/<block>`. Leave brief for standard feature branches (`fix/*`, `feat/*`, `docs/*`, `port/*`). -->

## Verification

- [ ] Commits signed off with `git commit -s` (DCO)
- [ ] Local checks/tests run (list exact commands below, and note anything not run and why)
- [ ] `port/jar-patches.json` updated and `port/tools/jar_patches.py check` passed (if touching `port/tools/patch_*.py`)
- [ ] PR is ready for review (or explain why it is still Draft: WIP / blocked)

```text
# Paste exact commands and pass/fail summaries here
```

## Cross-block paths

None.
