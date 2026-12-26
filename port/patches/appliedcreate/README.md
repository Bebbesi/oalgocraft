# appliedcreate (MC 26.4 / NeoForge 26.4.0.32-beta / Kotlin 2.4.21 Port)

- **Mod ID**: `appliedcreate`
- **Source JAR**: `sources/appliedcreate/jars/appliedcreate-1.21.1-1.1.8.jar` (decompiled with Vineflower to `work/create-kotlin-appliedcreate/decompiled/`)
- **Output JAR**: `out/jars/appliedcreate-1.1.8-mc26.4.jar` (463,361 bytes, 102 classes, bytecode major 69)
- **SHA-256**: `3B5283D5B6BB9FB230FFD00F3074718F41136DF3AF9CE944B546B0F15D627F5F`
- **Stack**: Minecraft 26.4, NeoForge 26.4.0.32-beta, Kotlin 2.4.21 (`JvmTarget.JVM_25`), KotlinForForge 6.6.0, Create 6.0.11, AE2 26.4.0-homebaked, JEI 32.4.0.8, Registrate MC26.4-1.6.0

## Verification Summary
```
[PASS] appliedcreate-1.1.8-mc26.4.jar: 102 classes, max_major=69, errors=0, warnings=0
[LINK] check_jar_links.py rc=0:
  102 changed classes, 0 new problems
SUMMARY: jars=1 errors=0 warnings=0
```
- All 3 `RotationPropagatorMixin` targets verified against live `Create-Suite-26.4.jar`:
  - `getPotentialNeighbourLocations(Lcom/simibubi/create/content/kinetics/base/KineticBlockEntity;)Ljava/util/List;`
  - `isConnected(Lcom/simibubi/create/content/kinetics/base/KineticBlockEntity;Lcom/simibubi/create/content/kinetics/base/KineticBlockEntity;)Z`
  - `getRotationSpeedModifier(Lcom/simibubi/create/content/kinetics/base/KineticBlockEntity;Lcom/simibubi/create/content/kinetics/base/KineticBlockEntity;)F`
- Zero OpenGL/GLFW/GlStateManager calls.
- All common classes clean of client-only imports (only `createOnClient` in `MEBlueprintCannonMenu` and `SpatialAssemblerMenu`, matching upstream).

## Caveats / Gate 3 & 4 Watchpoints
- `assets/appliedcreate/ae2/parts/{andesite_pattern_provider_part,brass_pattern_provider_part,stress_p2p_tunnel}.json` added for AE2 26.4's JSON part model system (replacing removed `PartModels`/`P2PModels` registration).
- `stress_storage_cell_*.json` item definitions use AE2 26.4's built-in `"ae2:storage_cell_state"` tint source.
- `assets/minecraft/atlases/blocks.json` preserved from upstream referencing `appliedcreate:item/stress_key` (verify no atlas warning in Gate 4).
- `MEBlueprintCannonBlockEntity` and `SpatialAssemblerBlockEntity` persist `SmartInventory` via `CompoundTag.CODEC` inside `ValueInput`/`ValueOutput`; `MEBlueprintCannonBlockEntity` reflection targets (`mainNode`, `sendList`, `onPushPatternSuccess`) verified against AE2 26.4 `PatternProviderLogic`.
