- **port-26 (P2y):** new `port/tools/patch_swarm_p2y_pb_entity_ids_26_4.py` fixes the client crash ("Tried to
  access entity ID before ID assignment") when Productive Bees draws a bee in a jar (as an item or placed) or an
  entity in amber, the cases the JEI fix of P2t leaves: those entities now get an entity ID first.
