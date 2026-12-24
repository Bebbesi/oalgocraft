# Optional RTX Addon: Radiante (Hardware Path Tracing for MC 26.4 Vulkan)

> **Strictly OPTIONAL client-side addon** — NOT included in the mandatory OalgoCraft base pack or R2 sync.
> **Mutually exclusive with Iris Shaders.** Requires a hardware Ray Tracing GPU (**NVIDIA RTX 20+ / AMD RX 6000+ / Intel Arc**). Do **not** install on non-RT GPUs (e.g. GTX 1060).

---

## Italiano (Guida Rapida)

**Radiante** (`Gabrieli2806/Radiante`, licenza `GPL-3.0`) abilita il **Path Tracing hardware** direttamente sul backend **Vulkan nativo di Minecraft 26.4**, con supporto per:
- **Distant Horizons 3.4.1** (ray tracing dei LOD!)
- **NVIDIA DLSS + Ray Reconstruction + Frame Generation + Reflex**, **AMD FSR**, **Intel XeSS**, HDR e resource pack **LabPBR / Bedrock RTX `.mcpack`**.

### Requisiti
- GPU con Ray Tracing hardware (`VK_KHR_ray_tracing_pipeline` + `acceleration_structure`): **RTX 20/30/40/50**, **RX 6000/7000/9000**, o **Intel Arc**.
- **Incompatibile con Iris** (`iris-neoforge-*.jar`): usare lo script qui sotto per passare in sicurezza tra **Iris** (profilo base) e **Radiante** (profilo RTX opzionale).

### Come Attivare / Disattivare (1 Comando)
Dalla root del repository, passa il percorso della cartella `mods` del client:

```powershell
# Attiva Radiante RTX (sposta Iris in mods\_disabled_shaders\ e copia Radiante)
powershell -ExecutionPolicy Bypass -File .\scripts\toggle_radiante_rtx.ps1 -Mode radiante -ModsDir "<percorso-istanza>\mods" -RadianteJar "<percorso>\Radiante-NeoForge-26.4.jar"

# Ripristina Iris (sposta Radiante in mods\_disabled_shaders\ e ripristina Iris)
powershell -ExecutionPolicy Bypass -File .\scripts\toggle_radiante_rtx.ps1 -Mode iris -ModsDir "<percorso-istanza>\mods"
```

---

## English (Overview & Provenance)

### Upstream Source & License
- **Upstream repository:** `https://github.com/Gabrieli2806/Radiante`
- **Upstream release:** `v1.2.3+26.4.1` (`radiante-neoforge-1.2.3+26.4.1.jar`)
- **License:** `GPL-3.0` (with upstream vendor DLSS/Reflex/XeSS & shader-pack exceptions preserved untouched).

### MC 26.4 / NeoForge `26.4.0.32-beta` Compatibility Notes
1. **Verified Mixin Targets:**
   - **55 / 55** Minecraft client `@Mixin` targets exist in MC `26.4` (`neoforge-26.4.0.32-beta`).
   - **4 / 4** Distant Horizons compat `@Mixin` targets (`MinecraftClientWrapper`, `LodRenderSection`, `ClientApi`, `PriorityTaskPicker`) exist in our staged `DistantHorizons-3.4.1-26.4-fabric-neoforge.jar`.
   - **1 / 1** optional Vivecraft mixin (`VRArmHelper`) is safely gated.
   - **Bytecode verification:** `425` classes / `4,311` methods verified (`FAIL=0`), `testzip=None`.
2. **Metadata & Safe-Model Adaptation (`patch_optional_radiante_mc26_4_compat.py`):**
   - Upstream `META-INF/neoforge.mods.toml` pins `minecraft = "[26.4.1]"` and `neoforge = "[26.4.1.3-beta,)"`.
   - On large NeoForge modpacks, modded `DynamicBlockStateModel`s (such as RFToolsBuilder `ShieldBakedModel`) throw `IllegalArgumentException` when probed via 2-arg `BlockStateModel.collectParts(RandomSource, List)` (which NeoForge defaults to `Blocks.AIR.defaultBlockState()`).
   - Run the idempotent OW2 ASM 9.x patcher to widen metadata ranges (`minecraft = "[26.4,26.5)"`, `neoforge = "[26.4.0.32-beta,)"`), store Jar-in-Jar entries (`META-INF/jarjar/*.jar`) as `ZIP_STORED`, and guard all 3 `collectParts` callsites (`EmissionTiles`, `BlockLooks`, `EntityManager`) via `OalgoSafeModelHelper.safeCollectParts`:

```powershell
# Download official upstream release JAR
Invoke-WebRequest -Uri "https://github.com/Gabrieli2806/Radiante/releases/download/v1.2.3%2B26.4.1/radiante-neoforge-1.2.3%2B26.4.1.jar" -OutFile "Radiante-NeoForge-26.4.jar" -UseBasicParsing

# Apply idempotent MC 26.4 metadata + JIJ ZIP_STORED patch
python port/tools/patch_optional_radiante_mc26_4_compat.py --apply Radiante-NeoForge-26.4.jar
python port/tools/patch_optional_radiante_mc26_4_compat.py --check Radiante-NeoForge-26.4.jar
```

### Switching Between Iris and Radiante
Use `scripts/toggle_radiante_rtx.ps1`:
- `-Mode radiante`: backs up any `iris-*.jar` from `mods/` into `mods/_disabled_shaders/` and installs `Radiante-NeoForge-26.4.jar`.
- `-Mode iris`: moves any `radiante-*.jar` from `mods/` into `mods/_disabled_shaders/` and restores `iris-*.jar`.
- `-Mode status`: prints which shader/RT engine is currently active in `mods/`.
