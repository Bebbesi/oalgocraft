## CI tooling speedups and workflow hardening

- Accelerated `scripts/ci_registry.py` (`25x`), `scripts/ci_coverage.py` (`7.3x`), and `scripts/agents.py` (`47x`) while keeping full test parity (`test_ci` 51/51, `test_agents` 22/22).
- Hardened `.github/workflows/ci.yml` and `.github/workflows/static.yml` with SHA-pinned actions, cache size guards, and path-diff gating.
- Added `guardvillagers` to `REQUIRED_LOCAL_CONFIG_MIRRORS` in `scripts/ci_checks.py` (merge after the `pack-config` optimization PR).
