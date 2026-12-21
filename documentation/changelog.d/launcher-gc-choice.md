## Launcher: choose the garbage collector

- OalgoCraft Launcher: a **Garbage collector** button under the memory slider picks the Java GC the game starts
  with. **ZGC** is now the default (generational, pauses under a millisecond); **G1** keeps the tuned client flags
  used before; **Shenandoah** falls back to ZGC on a Java build without it. The choice is kept in the launcher
  settings and applies from the next start.
