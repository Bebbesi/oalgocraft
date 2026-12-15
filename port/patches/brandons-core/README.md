# brandons-core

- **Upstream**: https://github.com/Draconic-Inc/BrandonsCore
- **Base**: `6d6c5a5 Properly hide hud elements in F1 mode`
- **License**: `LicenseRef-CoFH-Dont-Be-a-Jerk-License`
- **Status**: `COMPILED` (`BrandonsCore-26.4-3.2.1.9999.jar`, published to Maven local, not committed)
- Patch: `changes.patch.txt` (126 changed files plus 2 new ones: `api/INBTSerializable`, `client/render/MultiBufferSource`).

## Known gaps
- `ShaderEnergyBar`: the custom-shader energy bar falls back to the sprite bar on Vulkan.
- One immediate-mode draw is left as a TODO (`type.rebuild()`, to draw through `SubmitNodeCollector`).
- Spawn egg (`TypedEntityData`) and the equipped-item model layer are untested.
