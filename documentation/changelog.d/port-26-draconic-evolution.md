# MC 26.4 port: Draconic Evolution and its core libraries (in progress)

- `port/patches/codechicken-lib` and `port/patches/brandons-core`: the 26.4 patches for both libraries, which compile, with their known stubs listed. The CCL shader path is a no-op, so CCL-shader effects draw nothing yet.
- `port/patches/draconic-evolution`: work in progress, not compiling yet (javac error lines 8730 → 4124). Registration, worldgen features, modular tools and armor, interaction results, tooltips and moved imports are ported. Render code, the transfer API and the reactor shaders are still to do.
- The 1.21.1 pack is unchanged.
