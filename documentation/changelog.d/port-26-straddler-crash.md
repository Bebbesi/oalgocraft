- **port-26:** a Straddler (Alex's Mobs, Nether) no longer crashes the game. `port/tools/patch_swarm_v24_dead_overrides_26_4.py`
  had connected two methods that call each other; the script now breaks that loop and repairs jars that were patched
  before.
