### Fixed
- Disabled shadow-breaking culling options in pack configs:
  - Set `"skipBlockEntityCulling": true` in `config/entityculling.json` because EntityCulling's block entity mixin lacks an Iris `ShadowRenderingState` check and drops shadows for occluded block entities.
  - Set `leavesCullingMode = "DEFAULT"`, `useItemFrame3FaceCulling = false`, and `paintingCulling = false` in `config/moreculling.toml` because MoreCulling lacks Iris shadow-pass awareness and culls faces from the shadow map.
