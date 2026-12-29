- **port-26:** a Capsid (Alex's Mobs) with an item in it no longer crashes the game.
  `port/tools/patch_swarm_v23_boost_wave_d2_26_4.py` had given its renderer a random source that cannot be seeded; the
  script now leaves such classes alone and repairs jars that were patched before.
