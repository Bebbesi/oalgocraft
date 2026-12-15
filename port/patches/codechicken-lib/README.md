# codechicken-lib

- **Upstream**: https://github.com/TheCBProject/CodeChickenLib
- **Base**: `5b35f50 Fix shaders crashing with amd drivers.`
- **License**: `LGPL-2.1-or-later`
- **Status**: `COMPILED` (`CodeChickenLib-26.4-4.6.1.1.jar`, published to Maven local, not committed)
- Patch: `changes.patch.txt` (151 files changed).

## Known gaps (stubs from the port)
- `AbstractShaderObject` / `CCShaderInstance` / `CCUniform`: OpenGL shader compilation and uniform uploads are no-ops. Mods that draw with CCL shaders (Draconic Evolution's reactor, energy core, crystals) render nothing until those effects are rebuilt as 26.4 `RenderPipeline`s.
- `VBORenderType`: no longer backed by a vertex buffer.
- `CCBlockRendererDispatcher`: stubbed (26.4 removed `BlockRenderDispatcher`).
- `ItemRendererMixin` (IItemRenderer) disabled.
- `ItemFileRenderer` screenshots throw `UnsupportedOperationException`.
