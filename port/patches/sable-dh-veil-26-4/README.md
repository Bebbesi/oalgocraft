# `sable-dh-veil-26-4` (Sable v9 × Distant Horizons 3.4.1 × Veil)

- **Target**: Sable `v9` (`GlslFunctionNode` / `NativeGlslNodeWriter` / `NativeGlslTreeWriter`)
- **Upstream alignment**: Complementary to `v1.0.37` (`#1145` DH SSAO Veil shader fix).
- **Root cause**: Forward-declaration ordering mismatch when Veil/DH SSAO shaders compile on MC 26.4 Native Vulkan (`GlslNodeList` error).
- **Fix**: Emitted proper GLSL function forward declarations in `GlslFunctionNode` / `NativeGlslNodeWriter` / `NativeGlslTreeWriter` so all DH 3.4.1 shaders compile cleanly alongside Sable `v9` and `DistantHorizonsSeedGen` 0.9.1.
- **Verification**: Gate 4 RTX 3070 live Vulkan 1.4.357 (`GlslNodeList=0`, `BlazeDhFogRenderer=0`, `Unexpected Renderer error=0`, `[Blaze3D: VULKAN]-[VULKAN]`).
