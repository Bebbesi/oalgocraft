# LatexCraft — 3D FBX Wearables & `fbxskins` Integration Guide

Technical documentation for LatexCraft's soft-integrated **13-Slot 3D FBX Wearable Layer Engine** (`com.latexcraft.client.fbx.*` and `com.latexcraft.client.fbx.polish.*`), targeting **`fbxskins` 1.3.0+** on **Minecraft 26.4 / NeoForge 26.4**.

> **Zero Hard Dependency:** `dev.fbxskins.*` types are strictly isolated inside `FbxSkinsRuntime` and loaded only after `ModList.get().isLoaded("fbxskins")` succeeds. When `fbxskins` is absent (or on vanilla non-FBX players, or if any single FBX slot is unbaked/disabled), `FbxWearableLayer` stays dormant per slot and `LatexArmorLayer` renders sculpted two-pass glossy vanilla overlays automatically across all 13 slots.

---

## 1. All 13/13 Callie-Rigged 3D FBX Wearables

All **13/13** meshes (covering **100%** of all 14 wearable items — `CATSUIT` renders both `latex_catsuit_chest` and `latex_catsuit_leggings`) are authored in Blender (`-Z` forward, `+Y` up, `embed_textures=False`, `path_mode='STRIP'`) fitted millimeter-exact to the Callie reference rig (`GROUND = 1.501`) with strictly layered outward clearances so multi-piece outfits stack without z-fighting or skin bleed. Each slot in `FbxWearableSlot` maps to one `.fbx` mesh and three **1024×1024 LabPBR 1.3** PNG textures (**39/39** PNGs total):

- Mesh: `assets/latexcraft/models/fbx/<piece>.fbx`
- Base albedo: `assets/latexcraft/textures/fbx/<piece>_base.png`
- Normal + AO (`LabPBR`): `assets/latexcraft/textures/fbx/<piece>_n.png`
- Smoothness / Metallic / Emissive (`LabPBR`): `assets/latexcraft/textures/fbx/<piece>_s.png`

| `FbxWearableSlot` | Render Order | Resource Stem (`<piece>`) | Mapped Item ID(s) | Primary `BoneRole` | `SkinModel.Part`s (Dyeable vs Untinted) | Special Runtime Behavior |
|---|---:|---|---|---|---|---|
| `CATSUIT` | `0` | `latex_catsuit` | `latexcraft:latex_catsuit_chest`, `latexcraft:latex_catsuit_leggings` | `CHEST` | `Latex_Catsuit` *(dyeable)*, `Latex_Catsuit_Hardware` *(untinted)* | Splits quads into `catsuitUpperQuads` & `catsuitLowerQuads` so wearing only bodice/leggings—or dyeing top and bottom different colors/gloss tiers—renders seamlessly without duplicate draw calls when matching. |
| `RUBBER_STEEL_CHESTPLATE` | `1` | `rubber_steel_chestplate` | `latexcraft:rubber_steel_chestplate` | `CHEST` | `RSChest_Rubber` *(dyeable)*, `RSChest_Steel` *(untinted)* | Rigid single-bone weighted steel cuirass, shoulder pauldrons, abdominal lames, and dorsal spine clearing tail and helmet in combat lunge. |
| `RUBBER_STEEL_LEGGINGS` | `1` | `rubber_steel_leggings` | `latexcraft:rubber_steel_leggings` | `HIPS` | `RSLegs_Rubber` *(dyeable)*, `RSLegs_Steel` *(untinted)* | Rigid single-bone weighted Cobra hip buckle, side tassets, outer thigh carapaces, and articulated knee guards; ankle hem clears `rubber_steel_boots`. |
| `BOOTS` | `2` | `latex_boots` | `latexcraft:latex_boots` | `LEFT_FOOT` | `LatexBoots_Latex` *(dyeable)*, `LatexBoots_Sole` *(untinted)*, `LatexBoots_Hardware` *(untinted)* | Knee-high shaft layered over catsuit calves; dead-flat coplanar floor contact (`z = -0.00735 m`). |
| `HEELS` | `2` | `latex_heels` | `latexcraft:latex_heels` | `LEFT_FOOT` | `LatexHeels_Latex` *(dyeable)*, `LatexHeels_Sole` *(untinted)*, `LatexHeels_CrimsonSole` *(untinted)*, `LatexHeels_Hardware` *(untinted)* | Rigid foot/stiletto lock + lathe-turned chrome ferrule + preserved crimson outsole lacquer seam; dead-flat floor contact (`z = -0.00753 m`). |
| `RUBBER_STEEL_BOOTS` | `2` | `rubber_steel_boots` | `latexcraft:rubber_steel_boots` | `LEFT_FOOT` | `RSBoots_Rubber` *(dyeable)*, `RSBoots_Steel` *(untinted)*, `RSBoots_Sole` *(untinted)* | Rigid steel shin greaves, armored toe-caps, heel counters, and matte lugged commando sole layered over `latex_catsuit` & `rubber_steel_leggings` (`z = -0.00735 m`). |
| `HARNESS` | `3` | `latex_harness` | `latexcraft:latex_harness` | `CHEST` | `LatexHarness_Latex` *(dyeable)*, `LatexHarness_Steel` *(untinted)* | Layered outside catsuit torso/hips/thighs; rigid single-bone O-ring/D-ring/buckle weights prevent hardware warping. |
| `GLOVES` | `4` | `latex_gloves` | `latexcraft:latex_gloves` | `LEFT_HAND` | `LatexGloves_Latex` *(dyeable)*, `LatexGloves_Metal` *(untinted)* | Articulated finger & forearm rigging with zero-clip claw sheaths layered over bare hands and catsuit wrists. |
| `COLLAR` | `5` | `latex_collar` | `latexcraft:latex_collar` | `NECK` | `Latex_Collar_Band` *(dyeable)*, `Latex_Collar_Chrome` *(untinted)* | Publishes calibrated live world-space front chrome D-ring anchor (`(0.00000, -0.00994, -0.06005)`) to `FbxBoneAccessor` for `LatexLeashRenderer`. |
| `REINFORCED_COLLAR` | `5` | `reinforced_collar` | `latexcraft:reinforced_collar` | `NECK` | `ReinfCollar_Latex` *(dyeable)*, `ReinfCollar_Steel` *(untinted)* | Armored posture collar with brushed-steel side plates, rear padlock latch, and calibrated front shackle D-ring anchor (`(0.00000, -0.01117, -0.05945)`). |
| `GAS_MASK` | `6` | `gas_mask` | `latexcraft:gas_mask` | `HEAD` | `GasMask_Latex` *(dyeable)*, `GasMask_Metal` *(untinted)*, `GasMask_Visor` *(untinted)* | Panoramic smoked-visor respirator clearing fox ears & collars; **hidden in local 1st-person view** (`hideInLocalFirstPerson = true`). |
| `TACTICAL_GAS_MASK` | `6` | `tactical_gas_mask` | `latexcraft:tactical_gas_mask` | `HEAD` | `TactMask_Latex` *(dyeable)*, `TactMask_Steel` *(untinted)*, `TactMask_Visor` *(untinted)*, `TactMask_Emissive` *(untinted, full-bright NV)* | Stealth panoramic tactical mask with asymmetric side filter canister and **glowing cyan NV optics** when Night Vision is enabled; **hidden in local 1st-person view** (`hideInLocalFirstPerson = true`). |
| `RUBBER_STEEL_HELMET` | `6` | `rubber_steel_helmet` | `latexcraft:rubber_steel_helmet` | `HEAD` | `RSHelm_Rubber` *(dyeable)*, `RSHelm_Steel` *(untinted)*, `RSHelm_Visor` *(untinted)* | Exosuit combat helmet with contoured fox-ear cutouts, shoulder-relief arch, and curved smoked half-visor; **hidden in local 1st-person view** (`hideInLocalFirstPerson = true`). |

### Lazy Off-Thread Baking & Graceful Missing-Asset Handling (`FbxWearableManager`)
- Assets are **not** baked at startup; each slot is loaded from `ResourceManager` and baked lazily on first equip on the 2-thread daemon `LatexCraft-FbxBaker` pool via `SkinBaker.bake(fbxBytes, settings, images, 1024)`.
- At bake time, `FbxSkinsRuntime.bakeWearable` extracts exact material names from `SkinBaker.Result.looks()` and caches zero-alloc per-part dyeable/emissive flags on `FbxWearableAsset`.
- Once baked, `FbxWearableManager` promotes the asset on the render thread, registers the GPU texture under `latexcraft:fbx_wearable/<piece>` (binding `_n.png` and `_s.png` via `IrisPbr.track(...)`), and logs vertex/quad/bone/role counts. Missing or unbaked individual assets are tracked gracefully (`isAssetMissing(slot)`) without crashes, letting `LatexArmorLayer` render the vanilla fallback for that slot.
- Pressing `F3+T` or running `/latexcraft fbx reload` cleanly releases dynamic GPU textures, clears `FbxRetargeter`'s plan cache and `FbxSkinsRuntime`'s rig cache, and invalidates `GasMaskHudOverlay`.

---

## 2. `Role`-Based Auto-Retargeting onto Arbitrary Custom Avatars

`FbxRetargeter` is a 100% pure-Java + JOML retargeting engine (zero `dev.fbxskins.*` or Minecraft imports) operating on `fbxskins`'s native packed **3×4 column-major affine delta matrices** (`SkinPose.matrices`, `12` floats per bone).

### 2.1 Bone Role Mapping (`FbxRetargeter.BoneRole`)
All **29** ordinals mirror `dev.fbxskins.model.Role` 1:1 (`HIPS`, `SPINE`, `NECK`, `HEAD`, `LEFT/RIGHT_UPPER_ARM`, `LEFT/RIGHT_LOWER_ARM`, `LEFT/RIGHT_HAND`, `LEFT/RIGHT_UPPER_LEG`, `LEFT/RIGHT_LOWER_LEG`, `LEFT/RIGHT_FOOT`, `CHEST`, `LEFT/RIGHT_SHOULDER`, `LEFT/RIGHT_EYE`, and `EXTRA` arm/shoulder roles), plus `BoneKind` (`KIND_NONE`, `KIND_FINGER`, `KIND_THUMB`) for finger articulation.

### 2.2 Three Retargeting Regimes
1. **Identical / Callie-Proportional Avatar:** When source and target rest pivots and proportions match within `PROPORTIONAL_TOLERANCE` (`1.5e-3`), `FbxRetargeter` performs a **1:1 millimeter-exact matrix copy** (or exact uniform scale recovery `M_out = D_target * T(p_target) * S(globalScale) * T(-p_source)` for `SkinBaker` `onHead=true` accessories like `gas_mask`, `tactical_gas_mask`, `rubber_steel_helmet`, `latex_collar`, and `reinforced_collar`).
2. **Arbitrary Custom Player Avatar (Taller, Shorter, Petite/Chibi, or Different Limb Ratios):**
   - Computes global scale and per-role limb-length scale ratios (clamped safely to `MIN_SCALE_RATIO = 0.05f` .. `MAX_SCALE_RATIO = 20.0f` so even petite avatars work with `onHead=true` meshes).
   - Computes rest-pose swing alignment quaternions when an avatar's bind pose differs (e.g. A-pose vs T-pose).
   - Resolves missing optional bones cleanly along the fallback chain (`HIPS → SPINE → CHEST → NECK → HEAD`) and sanitizes any non-finite (`NaN`/`Inf`) matrix entries back to identity.
3. **Vanilla Non-FBX Player:** `FbxSkinsBridge.extractPlayerPose(...)` returns `null` (and `FbxRetargeter.retarget(...)` returns `false`), allowing `LatexArmorLayer` to render vanilla fallback overlays instead.

### 2.3 Zero-GC Hot-Path Caching
- `FbxRetargeter` caches an immutable `RetargetPlan` inside a weak two-level `WeakHashMap<RigDescriptor, Map<RigDescriptor, RetargetPlan>>` (`PLAN_CACHE`). Steady-state per-frame retargeting runs in a single flat `O(srcBoneCount)` loop with **zero allocations and zero square roots**, and automatically evicts when a player swaps skins or logs out.
- `FbxSkinsBridge.borrowFrameMatrices(...)` supplies isolated per-draw `float[]` slices for MC 26.4's deferred `SubmitNodeCollector`, reset once per frame on `RenderFrameEvent.Pre`.

---

## 3. Hardware-Preserving Selective Dyeing, Emissive Cyan NV Optics & Gloss Pipeline

Equipped wearables are aggregated without per-frame heap churn in `FbxWearableRenderData` across:
1. Vanilla armor slots (`HEAD`, `CHEST`, `LEGS`, `FEET`)
2. Optional Curios slots (`head`, `necklace`, `body`, `hands`, `feet`) via zero-alloc `CuriosWearableReader`
3. Offhand fallback (`latex_gloves`, `latex_collar`, `reinforced_collar`)

### 3.1 Hardware-Preserving Selective Dyeing (`FbxMaterialPolisher`)
- **Tint priority:** Custom non-default `latexcraft:latex_color` → non-default `minecraft:dyed_color` → `UNTINTED_WHITE` (`0xFFFFFFFF`). Undyed default obsidian jet-black (`#14161A`) maps to `0xFFFFFFFF` so handcrafted obsidian latex and bright brushed-chrome textures are never double-darkened.
- **Per-Part Selective Tinting:** Each `SkinModel.Part` name (extracted at bake time from `SkinBaker.Result.looks()`) is classified by pure-Java `FbxMaterialPolisher.shouldTintPart(partName, partTranslucent)`:
  - **ALWAYS Un-Tinted (`0xFFFFFFFF`):** Parts flagged `part.translucent()`, parts whose lowercase name contains any preserved hardware token (`metal`, `steel`, `chrome`, `hardware`, `buckle`, `ring`, `zipper`, `sole`, `visor`, `glass`, `lens`, `emissive`), or crimson outsole parts (`*_crimson` / `crimson`). Chrome buckles, steel armor plates, D-rings, zippers, dark smoked visors, vulcanized commando soles, and crimson stiletto outsoles stay razor-sharp at every dye color!
  - **Dyeable Latex/Rubber Body Parts:** Parts matching `latex`, `rubber`, `band`, `catsuit`, `harness`, `collar`, `gloves`, `boots`, `heels`, `straps`, or `filter` (when not excluded by a preserved hardware token) receive the polished per-draw dye+gloss tint.
- **Zero shared-buffer mutation:** `FbxMaterialPolisher` computes packed ARGB colors purely in CPU registers per draw call (`computePolishedTintArgb` / `computePerPartDrawColor`) and never mutates shared `SkinModel` buffers across players.
- **Inventory Icon Parity (`LatexItemTints`):** All 10 dyeable wearables also preserve untinted hardware in inventory/hotbar/GUI via the custom MC 26.4 `ItemTintSource` `latexcraft:latex_color` (`layer0` `*_tint_base.png` tinted live; `layer1` `*_hardware_overlay.png` untinted).

### 3.2 Emissive Cyan Night-Vision Glow (`TACTICAL_GAS_MASK`)
- `FbxWearableRenderData.isTacticalNightVisionActive()` inspects `WearableRegistry.TACTICAL_NIGHT_VISION` across both vanilla `HEAD` and Curios `head` slots.
- When `TACTICAL_GAS_MASK` has Night Vision toggled **ON** (Sneak + Right-Click), parts matching `isEmissivePartName(partName)` (`TactMask_Emissive`) submit with **`FULL_BRIGHT_LIGHT` (`0x00F000F0`)** and `UNTINTED_WHITE` (`0xFFFFFFFF`), lighting up the cyan perimeter HUD rim, brow status bar, side telemetry pods, and canister LED ring (paired with LabPBR `_s.png` alpha=`244` emissive cue for Iris/Oculus shaders).
- When Night Vision is toggled **OFF**, `TactMask_Emissive` renders at normal `packedLight` with `EMISSIVE_NV_OFF_TINT` (`0xFF708890`) so toggling NV produces a crisp luminous jump.
- When `fbxskins` is absent, `LatexArmorLayer` mirrors this behavior using `RenderTypes.entityTranslucentEmissive(...)` at `FULL_BRIGHT` (`0xFF28F4FF` ON vs `0xFF1A4B58` OFF).

### 3.3 Vanilla vs Iris / Oculus Shader Rendering Paths
- **Vanilla (no shaders):** `FbxSkinsRuntime.drawVanillaGlossy(...)` computes real-time view-space **Blinn-Phong (`pow 16`) + Fresnel edge sheen** scaled by `LATEX_GLOSS * glossSpecularBoost`, plus subtle matte attenuation when `effectiveGloss < 0.35`.
- **Iris / Oculus Shaders Active:** Uses `IrisPbr.irisCutout` / `IrisPbr.irisTranslucent` triangle pipelines with LabPBR `_n.png` + `_s.png` bound through `IrisPbr.track(...)`. `FbxMaterialPolisher` strictly preserves PBR albedo energy conservation (applying at most a tiny `<= 0.04` lift when `effectiveGloss > 1.25`) so shader specular reflections look crisp and physically grounded.

---

## 4. Iris / Oculus Shadow-Pass Safety

Rendering dense skinned meshes with specular overlays during shadow map passes wastes GPU time and can trigger shader artifacts. LatexCraft guards both `FbxWearableLayer` and `LatexArmorLayer`:

- `FbxSkinsBridge.isIrisShadowPass()` queries `fbxskins`'s `IrisPbr.isShadowPass()`.
- `FbxMaterialPolisher.shouldSkipShadowPass()` performs a live, zero-allocation `MethodHandle` check across **both Iris (`net.irisshaders.iris.*`) and Oculus (`net.coderbot.iris.*`)**:
  1. `IrisApi.getInstance().isRenderingShadowPass()`
  2. `ShadowRenderingState.areShadowsCurrentlyBeingRendered()`
  3. `ShadowRenderer.ACTIVE`
- Controlled by `irisSafeShadowPass = true` (default) in `config/latexcraft-fbx-client.toml` (toggleable live with `/latexcraft fbx toggle iris_shadow`). When active, 3D wearable draw submission and specular math are skipped cleanly during shadow passes.

---

## 5. First-Person Head Hiding (`better-camera` Compatibility) & Visor HUD

When playing in first person—including with third-party first-person camera mods such as `better-camera` or `fbxskins`'s animated first-person mode—head-mounted 3D meshes sit directly in front of the near clip plane.

- `FbxWearableLayer.isLocalPlayerFirstPerson(...)` checks both `mc.options.getCameraType().isFirstPerson()` AND `fbxskins`'s `dev.fbxskins.client.Animated.firstPerson(AvatarRenderState)`.
- When `firstPersonHideHeadWearables = true` (default in `config/latexcraft-fbx-client.toml`, toggled via `/latexcraft fbx toggle first_person_head`), all **3 head-mounted slots** with `hideInLocalFirstPerson() == true` (**`GAS_MASK`**, **`TACTICAL_GAS_MASK`**, and **`RUBBER_STEEL_HELMET`**) are skipped on the local player in first-person view (in both `FbxWearableLayer` and `LatexArmorLayer`) while remaining **100% visible**:
  - on other players in multiplayer,
  - in third-person camera (`F5`),
  - in the inventory GUI paperdoll (detected via orthographic projection / zero camera distance).
- Instead of obstructive 3D geometry inside the camera, `GasMaskHudOverlay` renders a subtle translucent visor frame (`assets/latexcraft/textures/misc/gas_mask_overlay.png`, with an `alpha=0` clear center and subtle cyan tint for `tactical_gas_mask`), toggleable via `enableGasMaskHudOverlay` in `config/latexcraft-client.toml`.

---

## 6. Live 3D Dual Collar D-Ring & Hand Anchors (`FbxBoneAccessor`)

On every non-shadow, non-GUI render pass, `FbxWearableLayer` transforms and publishes live world-space anchor coordinates per player `entityId` into the thread-safe `FbxBoneAccessor`:

- **Dual Calibrated Collar Front D-Ring Anchors (`getCollarAnchor(entityId)`):** Taken directly from the retargeted collar mesh front D-ring wire (with `REINFORCED_COLLAR` taking priority if both collar variants are worn) or calibrated `NECK`-relative defaults in `SkinModel` space (`-Z` forward, `+Y` down):
  - `COLLAR` (`latex_collar.fbx`): `(0.00000f, -0.00994f, -0.06005f)` (`DEFAULT_NECK_DRING_OFFSET_{X,Y,Z}`)
  - `REINFORCED_COLLAR` (`reinforced_collar.fbx`): `(0.00000f, -0.01117f, -0.05945f)` (`DEFAULT_REINFORCED_NECK_DRING_OFFSET_{X,Y,Z}`)
  - Runtime overrides available via `FbxWearableLayer.setCollarDRingOffsetOverride(...)` and `setReinforcedCollarDRingOffsetOverride(...)`.
- **Left / Right Hand Grip Anchors (`getHandAnchor(entityId, arm)`):** Taken directly from `SkinPose.leftHand` / `SkinPose.rightHand` (falling back to `LEFT_HAND` / `RIGHT_HAND` bones).
- **Stale Expiry:** Entries automatically expire after `fbxBoneCacheTimeoutMs` (default **500 ms**, configurable `100..5000` ms in `config/latexcraft-client.toml`) and are evicted on `EntityLeaveLevelEvent`, `LevelEvent.Unload`, and `LoggingOut`, so `LatexLeashRenderer` smoothly falls back to vanilla entity coordinates if an avatar leaves view or disables FBX rendering.

---

## 7. Live 13-Slot `/latexcraft fbx` Tuning & `latexcraft-fbx-client.toml`

Every setting in `config/latexcraft-fbx-client.toml` is mirrored into volatile primitive arrays on `LatexClientConfig` (zero render-thread allocation) and can be adjusted live in-game without restarting:

```text
/latexcraft fbx                              # Same as 'info'
/latexcraft fbx info                         # Global flags, Iris/shader status, baked N/13 stats, all 13 pieces
/latexcraft fbx reload                       # Reload TOML + invalidate & rebake 3D FBX assets
/latexcraft fbx offset <piece> <x> <y> <z>   # Fine translation offset in meters (-0.5 .. +0.5)
/latexcraft fbx scale <piece> <s>            # Uniform fine scale multiplier (0.75 .. 1.25)
/latexcraft fbx toggle <target>              # Piece, boots_heels, rubber_steel, all, first_person_head, iris_shadow
/latexcraft fbx gloss <boost>                # Specular gloss multiplier (0.0 .. 2.0, default 1.0)
/latexcraft fbx reset [piece]                # Reset one piece/group or all tuning settings to defaults
```

- **All 13 canonical `<piece>` tokens:** `gas_mask`, `tactical_gas_mask`, `catsuit`, `harness`, `gloves`, `boots`, `heels`, `collar`, `reinforced_collar`, `rubber_steel_helmet`, `rubber_steel_chestplate`, `rubber_steel_leggings`, `rubber_steel_boots`.
- **Group shortcuts & aliases:** `boots_heels` (`bootsheels`, `footwear`) targets `boots` + `heels`; `rubber_steel` (`rubbersteel`, `rs`) targets all 4 `rubber_steel_*` slots simultaneously; `LatexClientConfig.PieceKey.parse` also accepts shorthand aliases such as `gasmask`, `tactical_mask`, `tact_mask`, `latex_catsuit`, `reinf_collar`, `rs_helmet`, `rs_chest`, `rs_legs`, and `rs_boots`.
- **Command coexistence:** `FbxTuningCommand` registers no root `/latexcraft` `.executes(...)` handler, so server commands under `/latexcraft leash ...` pass cleanly through NeoForge's client command dispatcher.

### Example `config/latexcraft-fbx-client.toml`

```toml
[general]
enableFbxWearables = true
glossSpecularBoost = 1.0
firstPersonHideHeadWearables = true
irisSafeShadowPass = true

[visibility]
showGasMask = true
showTacticalGasMask = true
showCatsuit = true
showHarness = true
showGloves = true
showBootsHeels = true
showBoots = true
showHeels = true
showCollar = true
showReinforcedCollar = true
showRubberSteelHelmet = true
showRubberSteelChestplate = true
showRubberSteelLeggings = true
showRubberSteelBoots = true

[pieces.tactical_gas_mask]
offsetX = 0.0
offsetY = 0.0
offsetZ = 0.0
scale = 1.0
```

---

## 8. Adding or Replacing Custom 3D FBX Meshes

### 8.1 Replacing Any Built-In Wearable via Resource Pack (No Code Required)
Because `FbxWearableManager` reads meshes and textures through Minecraft's standard `ResourceManager`, any resource pack can override one or more of the **13** wearables directly:

```text
<your_resource_pack>/
└── assets/latexcraft/
    ├── models/fbx/
    │   └── tactical_gas_mask.fbx          # Replaces built-in wearable mesh
    └── textures/fbx/
        ├── tactical_gas_mask_base.png     # Albedo (up to 1024x1024 RGBA)
        ├── tactical_gas_mask_n.png        # LabPBR 1.3 normal map (RG=normal, B=AO)
        └── tactical_gas_mask_s.png        # LabPBR 1.3 specular (R=smoothness, G=F0/metallic, A=emissive)
```

#### Blender Export Checklist for `SkinBaker` & Selective-Dye Compatibility
1. **Armature & Rig:** Export **only** the wearable mesh(es) and the humanoid `Armature` (never bundle a reference body mesh). Name bones using standard humanoid names recognized by `fbxskins` (`Hips`, `Spine`, `Chest`, `Neck`, `Head`, `Shoulder.L/R`, `Arm.L/R`, `Elbow.L/R`, `Hand.L/R`, `Leg.L/R`, `Knee.L/R`, `Foot.L/R`, plus optional finger bones).
2. **Weights:** Limit to **max 4 bone influences per vertex**, prune tiny weights (`< 0.005`), and normalize every vertex total strictly to `1.0`. Lock rigid metal hardware (armor plates, buckles, D-rings, bezels) 100% to a single parent bone so hard surfaces never warp.
3. **Orientation & Export Settings:** `-Z` forward, `+Y` up, `apply_scale_options='FBX_SCALE_ALL'`, `add_leaf_bones=False`, `bake_anim=False`, `embed_textures=False`, `path_mode='STRIP'`.
4. **UVs & Separate Selective-Dye Materials:** Keep UVs strictly inside `[0.02..0.98]`. Assign separate materials so `FbxMaterialPolisher` preserves untinted hardware cleanly:
   - Dyeable body material names should include `Latex`, `Rubber`, or `Band` (e.g. `TactMask_Latex`, `RSChest_Rubber`).
   - Un-tinted hardware/visor/sole materials should include `Metal`, `Steel`, `Chrome`, `Hardware`, `Sole`, or `Visor` (e.g. `TactMask_Steel`, `TactMask_Visor`, `LatexHeels_CrimsonSole`).
   - Emissive NV optics materials should include `Emissive` (e.g. `TactMask_Emissive`) to receive automatic `FULL_BRIGHT` rendering when Night Vision is toggled on.
   - Keep triangle counts sensible (recommended `<= 15k` tris per piece).
5. **LabPBR 1.3 Textures:**
   - `_base.png`: Strictly opaque (`A=255`) obsidian latex + metallic steel + emissive cyan accents (dyes multiply against dyeable parts of `_base.png`).
   - `_n.png`: OpenGL tangent-space normal (`R`, `G`) + ambient occlusion (`B`).
   - `_s.png`: Perceptual smoothness in `R` (`230..251` for wet gloss latex, `32..110` for matte rubber soles), dielectric F0 (`10..20`) vs metallic (`230..254` for chrome/steel) in `G`, and LabPBR emissive intensity in `A` (`244` on emissive optics, `255` elsewhere).
6. **Hot-Reload in Game:** Apply the resource pack and press **`F3+T`** or run **`/latexcraft fbx reload`**, then verify vertex/quad/bone/role/part counts via **`/latexcraft fbx info`** and fine-tune fit with `/latexcraft fbx offset` / `scale`.

### 8.2 Adding a Brand-New Wearable Slot in Code
To add a 14th wearable piece in a mod fork or addon:
1. Add the enum entry to `com.latexcraft.client.fbx.FbxWearableSlot` (declaring `<piece>`, primary `BoneRole`, `hideInLocalFirstPerson`, `renderOrder`, and mapped item IDs) and handle its `Identifier` in `FbxWearableSlot.fromItemId(Identifier)`.
2. Add the matching `PieceKey`, visibility toggle, and `PieceTuning` entry in `com.latexcraft.config.LatexClientConfig`, and wire it in `FbxPolishHooks.buildSlotToPieceTable()` and `FbxTuningCommand`.
3. Place `assets/latexcraft/models/fbx/<piece>.fbx` and `assets/latexcraft/textures/fbx/<piece>_{base,n,s}.png` in resources.
4. Add a matching vanilla fallback entry in `LatexArmorLayer` so players without `fbxskins` still see the wearable.

See also [GUIDE_EN.md](GUIDE_EN.md) and [GUIDE_IT.md](GUIDE_IT.md) for the complete player and server administration guides.
