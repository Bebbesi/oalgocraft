# LatexCraft

Standalone liquid latex extraction, vulcanization, glossy latex & rubber-steel wearables, 3D held weapons & architectural blocks, traps, consent-first collar & elastic leash physics, and optional soft integrations for **Minecraft 26.4** (**NeoForge 26.4** / **Java 25**).

- **Mod ID:** `latexcraft`
- **Version:** `1.0.0`
- **Artifact:** `build/libs/latexcraft-1.0.0.jar`

---

## Requirements

| Component | Requirement | Notes |
|---|---|---|
| **Minecraft** | `26.4` (`[26.4,26.5)`) | Required (`META-INF/neoforge.mods.toml`) |
| **NeoForge** | `26.4.0.32-beta` (`[26.4.0-beta,)`) | Required (`loaderVersion = "[13,)"`) |
| **Java** | **Java 25** | Required for compilation and runtime |
| **Gradle** | `9.4.1` (`net.neoforged.moddev` `2.0.150`) | Development & testing toolchain |

---

## Standalone & Optional Mod Compatibility Matrix

LatexCraft runs **100% standalone** with zero optional mods installed. Every fluid, ingredient, workstation, wearable, 3D held weapon/leash, trap, dyeing/polishing mechanic, live tinted inventory icon, advancement, collar/leash system, and vanilla visual overlay works out of the box. Optional companion mods are strictly declared `type = "optional"` in `META-INF/neoforge.mods.toml` and isolated behind runtime `ModList.get().isLoaded(...)` / `@JeiPlugin` / soft-reflection guards.

| Companion Mod | Mod ID | Version Range | Side | What It Adds When Installed | Behavior When Absent |
|---|---|---|---|---|---|
| **Industrial Foregoing** | `industrialforegoing` | `[0,)` | Both | Shared `#c:latex` fluid interop (`industrialforegoing:latex` feeds `latex_vat` & `vulcanizer`), plus 7 conditional recipes converting `industrialforegoing:dryrubber`, `industrialforegoing:plastic`, and `industrialforegoing:latex_bucket`. | Standalone tree-tapping (`latex_tap` → `latex_vat` → `vulcanizer`) provides 100% survival reachability. |
| **Curios API** | `curios` | `[18.0.0-beta,)` | Both | Equips LatexCraft wearables in Curios `head`, `necklace`, `body`, `hands`, and `feet` slots alongside vanilla armor without stacking raw armor defense over armor slots. | All wearables equip via vanilla armor slots (`HEAD`, `CHEST`, `LEGS`, `FEET`) or offhand fallback (`latex_gloves`, `latex_collar`, `reinforced_collar`). |
| **FBX Skins** | `fbxskins` | `[1.3.0,)` | Both | Real-time skinned 3D FBX rendering for all **13/13** sculpted Callie-rigged wearables (100% of all 14 wearable items) with `1024×1024` LabPBR 1.3 textures, hardware-preserving selective dyeing, emissive cyan NV optics on `tactical_gas_mask`, `Role`-based auto-retargeting onto custom avatars, live 13-slot `/latexcraft fbx` tuning, and live 3D collar D-ring (`latex_collar` & `reinforced_collar`) + hand leash anchors. | `LatexArmorLayer` automatically renders distinct two-pass glossy vanilla overlays for all 13 wearable slots (including glowing cyan NV visor rings on `tactical_gas_mask`) and vanilla leash anchors. |
| **Just Enough Items (JEI)** | `jei` | `[32.0,)` | Client | Adds `Tree Latex Tapping` (`latexcraft:latex_tap`) and `Latex Vulcanizer` (`latexcraft:vulcanizing`) recipe categories, Vulcanizer GUI click-area handler, and localized ingredient info pages. | No impact; plugin class is discovered only by JEI. |
| **Iris / Oculus Shaders** | *(soft reflection)* | Any | Client | LabPBR normal (`_n`) + specular (`_s`) PBR binding via `IrisPbr.track(...)` and automatic shadow-pass safety guard (`irisSafeShadowPass`). | Vanilla view-space Blinn-Phong + Fresnel glossy latex sheen renders automatically. |

---

## Feature Highlights

- **Standalone Fluid & Processing Chain:** Mount sculpted 3D `latex_tap` on any `#minecraft:logs`, drip `liquid_latex` into `latex_vat` (4,000 mB) or collect `raw_latex_bottle`, and cure sheets, vulcanized rubber, goo balls, and `rubber_steel_ingot` in the `vulcanizer` (furnace fuel or optional FE), featuring a textured `256×256` studio GUI (`textures/gui/vulcanizer.png`) with animated liquid-latex meniscus, cyan FE bar, curing tooltips, and ambient curing steam puffs.
- **15 Wearables, 13/13 Callie-Rigged 3D FBX Models & 2 Material Tiers (`LATEX` & `RUBBER_STEEL`):** `gas_mask`, `tactical_gas_mask` (filter-powered toxin immunity, Water Breathing, toggleable Night Vision with full-bright glowing cyan NV optics), `latex_catsuit_chest` + `latex_catsuit_leggings`, `latex_harness`, `latex_gloves`, `latex_boots`, `latex_heels`, `latex_collar`, `reinforced_collar`, full `rubber_steel_{helmet,chestplate,leggings,boots}` exosuit armor, and `latex_leash`.
- **Hardware-Preserving Selective Dyeing, Live Tinted Icons & 4-Tier Gloss Polishing:** Blend all 16 Minecraft dyes onto 11 dyeable latex items (`latexcraft:special_latex_dye`) while keeping metal/chrome buckles, D-rings, zippers, visors, cyan NV optics, and crimson/rubber soles untinted across both 3D FBX models and all 10 live dye-tinted inventory icons (`latexcraft:latex_color` `ItemTintSource` + `*_hardware_overlay.png`). Cycle 4 gloss finishes (`Matte` 25% → `Glossy` 60% → `High-Gloss` 85% → `Mirror Wet` 100% with ambient glint sparkles) using `minecraft:honeycomb` or `latexcraft:raw_latex_bottle`, and wash back to jet-black glossy in a water cauldron.
- **5 Weapons + Leash with Sculpted 3D Held Models & Combat Synergies:** `rubber_steel_baton`, `rubber_steel_maul`, `latex_whip` (5.5-block reach + Whip & Goo synergy), `rubber_steel_blade` (elastic parry/rebound), `goo_sprayer` (`latex_goo_projectile`), and `latex_leash` render crisp 2D icons in inventories and sculpted multi-element 3D models (`models/item/*_3d.json`, `textures/item/weapon_3d_atlas.png`) when held or dropped, paired with **Rubber Insulation** (3+ pieces), **Boots Shock-Absorb**, and **Heels Precision Crit** (+ metallic stone/metal heel sparks) synergies.
- **20 Blocks, 12 Upgraded 3D Models & Functional Traps:** 9 glossy architectural blocks, `padded_latex_block` (-80% fall damage), `rubber_block` (elastic bounce, sneak cancels), `rubber_steel_block`, `rubber_steel_grate`, `latex_goo_trap` (anti-dupe loot table ensuring temporary sprayed/mine puddles `temporary=true` drop nothing), `pressure_goo_mine` (3×3 splat), `solid_goo_block`, and `tether_post`.
- **Consent-First Multiplayer Collar & Elastic Leash:** Strictly opt-in for players (`/latexcraft leash allow | deny | trust <player> | untrust <player> | release | status`), instant `Shift+K` escape keybind, Hooke's-law spring physics, and automatic snap/cleanup across dimensions, logout, death, or distance (`> 24` blocks).
- **9 Survival Advancements, Curated Creative Tab & Bilingual Localization:** 9-milestone acyclic advancement tree (`root`, `tapping`, `vulcanizing`, `rubber_steel`, `full_latex_set`, `tactical_ops`, `armored_rubber_steel`, `mirror_finish`, `collar_and_leash`), 7-row curated creative tab (50/50 items), 100% English (`en_us`) and Italian (`it_it`) localization parity (217 keys), and 8 synthesized 44.1 kHz OGG Vorbis sound effects.

---

## Documentation

- **Player & Server Guide (English):** [docs/GUIDE_EN.md](docs/GUIDE_EN.md)
- **Guida Giocatore e Server (Italiano):** [docs/GUIDE_IT.md](docs/GUIDE_IT.md)
- **3D FBX Wearables & `fbxskins` Technical Guide:** [docs/FBXCRAFT_INTEGRATION.md](docs/FBXCRAFT_INTEGRATION.md)
- **Architecture & Contracts:** [docs/DESIGN_AND_PLAN.md](docs/DESIGN_AND_PLAN.md)
- **Combat & Progression Balance Audit:** [docs/BALANCE_AUDIT.md](docs/BALANCE_AUDIT.md)

---

## Configuration Files

LatexCraft registers three cleanly separated NeoForge TOML configuration files under `config/`:

| File | Spec / Type | Scope |
|---|---|---|
| `config/latexcraft-local.toml` | `ModConfig.COMMON_SPEC` (`Type.LOCAL`) | Tap drip interval/amount, vat capacity, vulcanizer ticks/FE, gas mask filter ticks, leash lengths & snap distance, temporary goo decay, IF & Curios compat toggles. |
| `config/latexcraft-client.toml` | `ModConfig.CLIENT_SPEC` (`Type.CLIENT`) | Master FBX wearables toggle, first-person gas mask HUD visor overlay, ambient latex sounds & heel sparks, FBX bone anchor cache timeout (ms). |
| `config/latexcraft-fbx-client.toml` | `LatexClientConfig.SPEC` (`Type.CLIENT`) | All 13 per-piece FBX visibility toggles (plus `showBootsHeels`), XYZ offsets (`-0.5..+0.5` m), scale (`0.75..1.25`), `glossSpecularBoost` (`0.0..2.0`), `firstPersonHideHeadWearables` (all 3 head slots), and `irisSafeShadowPass`. |

---

## Building & Testing

Ensure **Java 25** is active (`JAVA_HOME` pointing to JDK 25) and optional compile-only integration JARs are placed in `libs/` (`fbxskins-1.3.0.jar`, `Curios-Suite-26.4.jar`, `Titanium-Suite-26.4.jar`, `JEI-Suite-26.4.jar`).

### Compile & Package JAR

```powershell
# Compile main sources and process resources
gradle :compileJava :processResources --no-daemon --console=plain

# Build production JAR -> build/libs/latexcraft-1.0.0.jar
gradle :jar --no-daemon --console=plain
```

### Run JUnit 5 Test Suites

```powershell
# Run all unit, compatibility-matrix, asset/rendering, and multiplayer safety tests
gradle :test --no-daemon --console=plain

# Run individual test suites
gradle :test --tests "com.latexcraft.compat.*" --no-daemon --console=plain
gradle :test --tests "com.latexcraft.multiplayer.*" --no-daemon --console=plain
gradle :test --tests "com.latexcraft.Wave3PerfectionTest" --no-daemon --console=plain
```

### Launch Dev Runs (NeoForge ModDev)

```powershell
# Development client (gameDirectory: run/client)
gradle :runClient --no-daemon --console=plain

# Dedicated server (gameDirectory: run/server, --nogui)
gradle :runServer --no-daemon --console=plain
```
