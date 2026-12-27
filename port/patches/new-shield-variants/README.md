# `new_shield_variants-neoforge-26.4-2.2.0` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `new_shield_variants-neoforge-26.4-2.2.0`
- **Version**: `26.4`
- **JAR**: `new_shield_variants-neoforge-26.4-2.2.0.jar` (`206180` B, SHA-256 `9F4CDAC80BBC72A37DBE307C36BCC2354A81F63A158553418956AF8F480285A5`)
- **Owning Suite**: `standalone`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# New Shield Variants: MC 26.4 port

- **Slug:** `new-shield-variants`
- **Upstream repository:** `https://github.com/Mods-For-Lupin/New-Shield-Variants-Mod`
- **Branch / commit:** `26.1.2` @ `312be292ccb522a6db13e45382c50b6ba5a8fedc`
- **Licence (`LICENSE` at that commit):** Unlicense (public domain dedication; note: Modrinth lists the older `Cursee-Development/New-Shield-Variants` project as `LicenseRef-All-Rights-Reserved`, while this active upstream repo and `gradle.properties` declare `Unlicense`).
- **Mod id / version:** `new_shield_variants` / `2.2.0`
- **Dependencies:** `minecraft` `[26.4,26.5)`, `neoforge` `[26.4,)`
- **Target:** Minecraft `26.4`, NeoForge `26.4.0.32-beta`, ModDevGradle `2.0.150`, Gradle `9.4.1`, Java 25
- **Built jar:** `new_shield_variants-neoforge-26.4-2.2.0.jar` (`206180` bytes, SHA-256 `9f4cdac80bbc72a37dbe307c36bcc2354a81f63a158553418956af8f480285a5`)

## Changes

- Build / metadata: bumped `net.neoforged.moddev` `2.0.141` -> `2.0.150`, Gradle `9.2.0` -> `9.4.1`, `minecraft_version=26.4`, `neo_form_version=26.4-1`, `neoforge_version=26.4.0.32-beta`, `neoforge_minecraft_version_range=[26.4,26.5)`, and `neoforge.mods.toml` NeoForge `versionRange` to `[26.4,)`; NeoForge-only build (removed `fabric-loom` plugin and `fabric` include); updated `pack.mcmeta` to `min_format: 104`, `max_format: 129`; set `compatibilityLevel: "JAVA_25"` in both mixin configs.
- Removed stale `"refmap": "${mod_id}.refmap.json"` entry from `common/src/main/resources/new_shield_variants.mixins.json` (unobfuscated Mojmap MC 26.4 has no refmap; fixes `verify_jar.py` error).
- `ShieldTickInteractions.java`: replaced removed `Mth.clamp(...)` with `Math.clamp(...)` and updated `LivingEntity.randomTeleport(double, double, double, boolean)` to pass `BlockTags.CONSUMABLE_DOES_NOT_TELEPORT_TO` (matching vanilla `TeleportRandomlyConsumeEffect` in MC 26.4).
- `NewShieldVariantsClientNeoForge.java`: migrated `EntityRenderersEvent.RegisterRenderers` to `RegisterEvent` over `ClientRegistries.ENTITY_RENDERER` with explicit `EntityRendererProvider<ThrownTNT>` / `EntityRendererProvider<ThrownFireCharge>` casts on `ThrownItemRenderer::new`.
- Data migration: renamed `common/src/main/resources/data/c/tags/items/shields.json` -> `data/c/tags/item/shields.json` (MC 1.21+/26.4 singular `tags/item/` path). Existing 12 recipes (string ingredients, `result.id`) and 12 `assets/new_shield_variants/items/*.json` item definitions already follow 26.4 format.

## Removed or degraded

- None (all shield variants, interactions, projectiles, and blocking item models preserved). Upstream note: `data/c/tags/item/shields.json` still preserves upstream entries verbatim (duplicates `netherite_shield` and omits `redstone_shield` / `tnt_shield`).

## Build and checks

- `:neoforge:jar`: `BUILD SUCCESSFUL` (no tests in project).
- `verify_jar.py --skip-links`: `[PASS] new_shield_variants-neoforge-26.4-2.2.0.jar: 28 classes, max_major=69, errors=0, warnings=0`.
- Static check: `classes=28 max_major=69 bad_png=0 non_mod4=0 oob_uv=0 gl_hits=0 bad_json=0`.
- Mixin targets verified statically via `javap` against MC 26.4 bytecode: `BlockBehaviour.BlockStateBase.getSignal(BlockGetter, BlockPos, Direction)`, `TitleScreen.init()`, `Minecraft.<init>()`.
- Not tested in game.
