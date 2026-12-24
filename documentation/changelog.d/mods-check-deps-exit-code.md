- **mods:** `scripts/check_deps.py` exits with 1 when a mandatory dependency is missing and names the mod that needs it.
  Before, CI could not fail on a missing dependency.
