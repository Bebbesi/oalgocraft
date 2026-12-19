- **port-26 (P2t):** new `port/tools/patch_swarm_p2t_pb_entity_ids_26_4.py` fixes the client crash ("Tried to
  access entity ID before ID assignment") when JEI shows a Productive Bees bee, and the same crash for bees in jars and
  amber: the bees Productive Bees draws without adding them to a level now get an entity ID first.
