# Create & Create: Aeronautics 26.4 Addon Catalog

- **Source list**: `d:\Downloads\message.txt` (**463** total entries)
- **Target**: Minecraft `26.4` / NeoForge `26.4.0.32-beta` / Java `25` / native Vulkan `RenderPearl` (zero Fabric)
- **Accounting**: `3` core + `48` confirmed addons/libs/compat + `2` superseded duplicates + `410` excluded non-Create = **`463` / `463`**

## Core Mods

| Slug | List JAR | Upstream Repo | Upstream Latest | Ported 26.4 | Notes |
|---|---|---|---|---|---|
| `create` | `create-1.21.1-6.0.10.jar` | https://github.com/Creators-of-Create/Create | mc1.21.1-6.0.10 (2026-04-21; dev HEAD c09e7a396d 2026-12-18) | 6.0.11 (vibeported-mc/Create) | Already ported & ahead of upstream 6.0.10. Local Maven: com.simibubi.create:create-26.4:6.0.11 |
| `create-aeronautics` | `create-aeronautics-bundled-1.21.1-1.3.0.jar` | https://github.com/Creators-of-Aeronautics/Simulated-Project | 1.3.3+mc1.21.1 (2026-11-20; main HEAD 1080f2a986) | 1.3.2 (core-sync inspecting 1.3.2..1.3.3 diff) | Upstream 1.3.3 is newer than ported 1.3.2; core-sync handling audit/backport (#27). |
| `sable` | `sable-neoforge-1.21.1-2.0.3.jar` | https://github.com/ryanhcode/sable | mc1.21.1-2.0.7-neoforge (2026-12-20; main HEAD 1e729df7a9 2026-12-27) | 2.0.7 (up to date) | Already ported & up to date. Local Maven: dev.ryanhcode.sable:sable-neoforge-26.4:2.0.7 |

## Confirmed Addons, Libraries & Compat Mods

| Worker | Slug | Name | List JAR | Latest Version | Source / Distribution | Required / Key Deps | Unported 3rd-Party Deps | Notes |
|---|---|---|---|---|---|---|---|---|
| `port-aero-core` | `aeroworks` | Create: Aeroworks | `aeroworks-1.4.2.jar` | 1.5.0+mc1.21.1 (Modrinth) | [Modrinth (binary)](https://modrinth.com/mod/create-aeroworks) · [JAR](https://cdn.modrinth.com/data/P26k79kP/versions/6kk7ruR3/aeroworks-1.5.0.jar) | create (required), sable (required), aeronautics (likely runtime) | None | Update from 1.4.2 to 1.5.0. Does NOT depend on neurolib. |
| `port-aero-core` | `aeronautics_joystick` | Create Aeronautics: Joystick | Control Stick | `aeronautics_joystick3.0-1.21.1.jar` | 3.0-1.21.1 (CurseForge; author: fluffy_squishy) | [CurseForge (binary)](https://www.curseforge.com/minecraft/mc-mods/create-aeronautics-joystick) | create (required), create-aeronautics (required) | None | CurseForge API returns HTTP 403 unauthenticated; worker may fetch via sanctioned download/user or reconstruct cleanly if MCreator/Java. |
| `port-aero-core` | `create_simulated_thrusters` | Create: Simulated Thrusters | `create_simulated_thrusters-1.21.1-NeoForge-1.1.1.jar` | 1.1.1 (CurseForge / GH master HEAD 4b0b9c2bd7, 2026-06-09; Modrinth lags at 1.0.1) | [Repo](https://github.com/Leclowndu93150/Create-Simulated-Thrusters) | create (required), create-aeronautics (required) | None | Use GitHub master HEAD (2026-06-09, matches CF 1.1.1), NOT stale Modrinth 1.0.1. |
| `port-aero-extra` | `morepropulsion` | Simulated Jet Engines | Aero Propulsion | Create Aeronautics | `morepropulsion-1.3.0.jar` | 1.4.0 (CurseForge: morepropulsion-1.4.0.jar; author: fluffy_squishy) | [CurseForge (binary)](https://www.curseforge.com/minecraft/mc-mods/simulated-jet-engines) | create (required), create-aeronautics (required), sable (required) | None | Author fluffy_squishy. Update from 1.3.0 to 1.4.0. Optional diesel fuel compat with modded fluids. |
| `port-aero-extra` | `linearbearing` | Create: Linear Bearing | `linearbearing-1.2.6.jar` | 1.3.5 (Modrinth, archived) | [Modrinth (binary)](https://modrinth.com/mod/linear-bearing) · [JAR](https://cdn.modrinth.com/data/ZTwCjE7O/versions/8SJdnoXS/linearbearing-1.3.5.jar) | create (required), create-aeronautics (required), sable (required), linear-bearings-fix (recommended/listed required) | None | Companion fix repo exists: https://github.com/Mr-Zombii/linearbearingsfix (HEAD 86ef252cb8, 2026-08-15) — incorporate server-crash & bubble-gum drop fixes directly while porting 1.3.5! |
| `port-aero-extra` | `struts` | Strut Your Stuff (Struts) | `struts-1.3.0.jar` | 1.3.1 (Modrinth) / main HEAD 06f022607c (2026-10-24) | [Repo](https://github.com/cakeGit/StrutYourStuff) | flywheel (optional) | None | PRIORITY: publish com.cake.struts:struts (>=1.0.0) to D:\Anti\tmp\local-maven for @port-bitsnbobs! |
| `port-aero-extra` | `create-aeronautics-copycat-wing` | Create Aeronautics: Copycat Wing | `CreateAeronauticsCopycatWing-1.21.1-1.0.2.jar` | 1.0.4 (GitHub HEAD 4d930c2d4b, 2026-09-08) | [Repo](https://github.com/mumu17-git/CreateAeronauticsCopycatWing) | copycats (required — from @port-copycats), create-aeronautics (required) | None | Wait for @port-copycats to publish Copycats+ to local-maven before final compile. |
| `port-aero-misc` | `azimuth` | Azimuth API | `azimuth-1.4.5.jar` | 1.4.10 (Modrinth) / main HEAD 7609839dab (2026-10-04) | [Repo](https://github.com/Aztech-Modding/Azimuth) | create (required) | None | PRIORITY: publish com.cake.azimuth:azimuth (>=1.4.6) to D:\Anti\tmp\local-maven for @port-bitsnbobs! |
| `port-aero-misc` | `lever-drugster` | Lever drugster | `lever-drugster-1.8.8.jar` | 1.8.9 (Modrinth, 1.20.1 Forge — list jar is lever-drugster-1.8.8.jar) | [Modrinth (binary)](https://modrinth.com/mod/lever-drugster) · [JAR](https://cdn.modrinth.com/data/GQNtImhh/versions/5Qhy5XyB/lever-drugster-forge-1.20.1-1.8.9.jar) | create (optional), aeronautics (optional/thematic), supplementaries (optional), create-connected (optional), valkyrien-skies (optional) | supplementaries (optional), create-connected (optional), valkyrien-skies (optional) | Reworks Create/Design n Decor/Supplementaries stepped lever into an Aeronautics throttle lever. Make optional deps cleanly guarded. |
| `port-aero-misc` | `shield_generators` | Create Aeronautics: Shield Generators | `shield_generators-1.4.0.jar` | 1.4.0 (CurseForge; author: fluffy_squishy) | [CurseForge (binary)](https://www.curseforge.com/minecraft/mc-mods/create-aeronautics-shield-generators-create-big-cannons-compat-force-field) | create-aeronautics (compat/core), sable (sub-level shields), create-big-cannons (optional compat) | create-big-cannons (optional) | NEWLY DISCOVERED CREATE AERONAUTICS ADDON! Dune-style force-field shields for Sable/Aeronautics airships & bases (amethyst/quartz/lapis/copper fuel). |
| `port-copycats` | `copycats` | Create: Copycats+ | `copycats-3.0.4+mc.1.21.1-neoforge.jar` | 3.0.11+mc.1.21.1-neoforge (tag v3.0.11+mc1.21.1, HEAD 787135d1ae 2026-11-08) | [Repo](https://github.com/copycats-plus/copycats) | create (required), jei (optional) | jei (optional) | PRIORITY: publish to local-maven for @port-aero-extra (CreateAeronauticsCopycatWing). Exclude Fabric subproject. |
| `port-createaddition` | `createaddition` | Create Crafts & Additions | `createaddition-1.6.0.jar` | 1.7.2 (Modrinth) / branch 1.21.1 HEAD 5be271b847 (2026-12-15) | [Repo](https://github.com/mrh0/createaddition) | create (required) | cc-tweaked (optional), jei (optional), curios (optional) | Use branch 1.21.1 HEAD (includes post-1.7.2 accumulator energy-loss PR #1204!). |
| `port-newage` | `create-new-age` | Create: New Age | `create-new-age-1.2.0+neoforge-mc1.21.1.jar` | 1.2.0+mc1.21.1 (Modrinth) / GitLab branch 1.21.1 HEAD 57f66ebd (2026-08-26) | [Repo](https://gitlab.com/antarcticgardens/create-new-age) | create (required) | botarium (replace with native NF 26.4 energy/fluid/item transfer API) | Publish to local-maven first for create-new-age-accumulators. |
| `port-newage` | `create-new-age-accumulators` | Create: Accumulators and Batteries (Create: New Age Accumulators) | `create_new_age_accumulators-1.7.0-neoforge-1.21.1.jar` | 1.7.0 (CurseForge) / master HEAD 369d2495a0 (2025-11-26) | [Repo](https://github.com/Robo-dude999999/Create-New-Age-Accumulators) | create (required), create-new-age (required) | None | Repo found on GitHub! Port against local create-new-age 26.4. |
| `port-electroenergetics` | `electroenergetics` | Create: Electro Energetics | `electroenergetics-1.21.1-1.1.1.jar` | 1.21.1-1.1.5 (Modrinth) / branch 1.21.1 HEAD 4828c3487a (autobuild-132, 2026-09-20) | [Repo](https://github.com/george8188625/Create-Electro-Energetics) | create (required) | None | Note author handle is george8188625 (not george8188262!). |
| `port-createdeco` | `createdeco` | Create Deco | `createdeco-2.1.3.jar` | 2.2.0 (Modrinth) / branch 1.21-neo HEAD 0863b77b3c (2026-12-03) | [Repo](https://github.com/talrey/CreateDeco) | create (required) | None | Branch 1.21-neo, exclude Fabric module. |
| `port-creatingspace` | `creatingspace` | Creating Space | `creatingspace-1.21.1-1.7.20.jar` | 1.7.23 (tag v1.21.1-1.7.23, HEAD 3712c9359c 2026-11-21) | [Repo](https://github.com/RealAntEngineer/creating_space) | create (required) | None | Custom dimensions (Moon/Mars/Orbit) require MC 26.4 environment attributes + RenderPearl sky rendering (0 OpenGL). |
| `port-bitsnbobs` | `bits-n-bobs` | Create: Bits 'n' Bobs | `bits_n_bobs-0.0.44.jar` | 2.3.5 (HEAD 3794a382b1, 2026-09-15; huge jump from 0.0.44!) | [Repo](https://github.com/Industrialists-Of-Create/Create-Bits-n-Bobs) | create (required), azimuth-api (>=1.4.6, from @port-aero-misc), strut-your-stuff (>=1.0.0, from @port-aero-extra) | None | Major version jump from 0.0.44 to 2.3.5! Requires Azimuth & Struts published to local-maven. |
| `port-tech-addons` | `createatomic` | Create: Atomic | `createatomic-1.1.0.jar` | 1.3.2 (Modrinth) / branch neoforge-1.21.1 HEAD 325ea88b39 (2026-10-04) | [Repo](https://github.com/mrh0/createatomic) | create (required) | None |  |
| `port-tech-addons` | `create-energy-meter` | Create: Energy Meter | `Create_Energy_Meter_0.1.0.jar` | 0.1.0 (CurseForge; author: IDust_) | [CurseForge (binary)](https://www.curseforge.com/minecraft/mc-mods/create-energy-meter) | create (required) | None | CurseForge-only mod by IDust_ (HTTP 403 on unauth CF API). |
| `port-tech-addons` | `create-polymer` | Create: Polymer | `create_polymer-1.0.3-neoforge-1.21.1.jar` | 1.0.3 (Modrinth) | [Modrinth (binary)](https://modrinth.com/mod/create-polymer) · [JAR](https://cdn.modrinth.com/data/lRH7QVdC/versions/wEyQRv6D/create_polymer-1.0.3-neoforge-1.21.1.jar) | create (required) | None | Integrates rubber tree & rubber components into Create progression. |
| `port-tech-addons` | `create-quarry` | Create: Quarry | `create_quarry-1.0.1.jar` | 1.1.0 (Modrinth/CurseForge — 1.0.1 -> 1.1.0 NeoForge 1.21.1) | [Modrinth (binary)](https://modrinth.com/mod/create-quarry) · [JAR](https://cdn.modrinth.com/data/gLTAirKi/versions/SzxnltyQ/create_quarry-1.20.1-1.1.0.jar) | create (required), geckolib (listed required on 1.1.0 — verify/adapt to vanilla/Create rendering!) | geckolib | Modrinth latest lists 1.20.1 Forge; CF lists 1.1.0 NeoForge 1.21.1 (with GeckoLib dep). Verify whether GeckoLib can be cleanly replaced with vanilla/Create 26.4 block entity rendering. |
| `port-tech-addons` | `create-real-water-wheel` | Create Real Water Wheel | `create_real_water_wheel-1.1-neoforge-1.21.1.jar` | 1.3.0 (CurseForge; author: zorax4295) | [CurseForge (binary)](https://www.curseforge.com/minecraft/mc-mods/create-real-water-wheel) | create (required) | None | ALREADY PORTED, OPTIMIZED, AND VERIFIED (#26, #30, #31)! |
| `port-tech-addons` | `fluidic_tanks` | Fluidic Tanks | `fluidic_tanks-1.1.1.jar` | 1.1.1 (Modrinth lists 1.20.1 Forge; list has fluidic_tanks-1.1.1.jar for 1.21.1 likely on CurseForge) | [Modrinth (binary)](https://modrinth.com/mod/fluidic-tanks) · [JAR](https://cdn.modrinth.com/data/yAyrQXJ6/versions/oe4UocsP/fluidic_tanks-1.20.1-forge-1.1.1.jar) | create (supported/optional), aeronautics (supported/optional), mekanism (optional), industrialforegoing (optional) | None | Multi-mod fluid tank mod supporting Create, Aeronautics, Mekanism, IF, MI. Verify whether 1.21.1 NF jar has hard deps before porting. |
| `port-food-addons` | `create-chocolate` | Create: More Chocolate | `create_chocolate-3.6.0-1.21.1.jar` | 3.6.0-1.21.1 (CurseForge, 2026-04-12; GitHub only has 2.5.0-1.20.1!) | [Repo](https://github.com/drenough/Create-More-Chocolate) | create (required) | None | Author drenough455, CF project ID 1006891. GitHub lags way behind CF 3.6.0! |
| `port-food-addons` | `create-chocolate-fountain` | Create: Chocolate Fountain | `create_chocolate_fountain-1.21.1-1.1.0.jar` | 1.21.1-1.1.0 (tag 1.21.1-1.1.0, HEAD 17437c4c7b 2026-02-22) | [Repo](https://github.com/flaulox/CreateChocolateFountain) | create (required), create-confectionery (optional), thirst-was-taken (optional) | None | Up to date with list jar. |
| `port-food-addons` | `create-ice-creams` | Create: Ice & Creams | `create_ice_creams-1.51.jar` | 1.51 (list jar; author: sootwit — verify on CF) | [CurseForge (binary)](https://www.curseforge.com/minecraft/mc-mods/create-ice-creams) | create (required) | None | sootwit/Create-Ice-Creams 404s on GitHub; check CurseForge page. |
| `port-food-addons` | `create-new-beginnings` | Create: New Beginnings | `createnewbeg-0.1.0-1.21.1.jar` | 0.1.1 (Modrinth; Create 6.0.x + loot table fixes) | [Repo](https://github.com/Kessatsu/Create-New-Beginnings) | create (required) | None | Actually a village/world structure mod (not food), kept with @port-food-addons per coordinator brief. Note Modrinth 0.1.1 filename is createnewbeg-0.1.0-1.21.1.jar; check version inside. |
| `port-util-addons` | `createpackage` | Create Package | `createpackage-0.0.2.jar` | 20.1.2 (1.20.1 Forge on Modrinth/GH; main HEAD afcbe15021 2026-11-10) | [Repo](https://github.com/lhy512103/Create-Package) | create (required), ae2 (required — UNPORTED!) | appliedenergistics2 | Sequenced-assembly packaging support for AE2 autocrafting. Hard AE2 dep — flag blocker cleanly if no standalone features exist! |
| `port-util-addons` | `linktablet` | Create: Redstone Link Tablet | `linktablet-1.12.0.jar` | 1.14.0 (tag v1.14.0, HEAD 8be7579e21 2026-11-03) | [Repo](https://github.com/FryD420/redstone-link-tablet) | create (required) | None | List also contained duplicate older linktablet-1.11.1.jar (excluded as duplicate). Update to 1.14.0! |
| `port-util-addons` | `createmechanicalcompanion` | Create: Mechanical Companion | `createmechanicalcompanion-1.9-neoforge-1.21.1.jar` | 1.9-neoforge-1.21.1 (Modrinth) / main HEAD 0c1aa63c03 (2026-01-20; worker saw 1.10 branch/commit) | [Repo](https://github.com/marc0sj0estar/Create-Mechanical-Companion) | create (required), curios (upstream required — being replaced with inventory scan by @port-cmc!) | None | Currently being ported by @port-cmc (#33) with zero Curios runtime dep. |
| `port-util-addons` | `cms` | Create More Seats | `cms-neoforge-1.1.0.jar` | 1.2.0 (main HEAD 69ea34a638, 2026-08-15) | [Repo](https://github.com/ProgrammerLP/create_more_seats) | create (required), architectury (removed in 26.4 port!) | None | NOT Create Mechanical Spawner! ALREADY PORTED & STAGED (#32) at v1.2.0! |
| `port-structures` | `cr-aero-structures` | Create Aeronautics Structures | `cr_aero_structures.jar` | 1.1.0 (Modrinth file cr_aero_structures.jar) | [Repo](https://github.com/Kriksmerti08/Create-Aeronautics-Structures) | create (required), create-aeronautics (required), geckolib (listed required on Modrinth — verify if actually used!) | geckolib (verify if actually used in jar) | Distinct from Crazy10061's aeronautics-structures (structures-1.5.jar). |
| `port-structures` | `create-easy-structures` | Create: Easy Structures | `create_easy_structures-0.2a-neoforge-1.21.1.jar` | 0.2a (Modrinth) | [Modrinth (binary)](https://modrinth.com/mod/create-easy-structures) · [JAR](https://cdn.modrinth.com/data/z69Pxatv/versions/ECkmsrG4/create_easy_structures-0.2a-neoforge-1.21.1.jar) | create (required) | None | Community fix repo exists: https://github.com/sangeeeee/CreateEasyStructuresFix (HEAD ca8f8e8234, 2026-09-20) — check for fixes! |
| `port-structures` | `create-pillagers-arise` | Create: Pillager Arise | `create_pillagers_arise NeoForge 1.21.1-132.36.jar` | 132.36 (CurseForge NeoForge 1.21.1) | [CurseForge (binary)](https://www.curseforge.com/minecraft/mc-mods/create-pillager-arise) | create (required) | None | Structure mod (pillager outposts/blimps/fortresses w/ Create blocks). |
| `port-structures` | `create-rustic-structures` | Create: Rustic Structures | `create_rustic_structures-1.0.1-neoforge-1.21.1.jar` | 1.0.1 (Modrinth) | [Modrinth (binary)](https://modrinth.com/mod/create-rustic-structures) · [JAR](https://cdn.modrinth.com/data/lmbZMkEZ/versions/d0sTQvqS/create_rustic_structures-1.0.1-neoforge-1.21.1.jar) | create (required) | None |  |
| `port-structures` | `create-structures-arise` | Create: Structures Arise | `create_structures_arise-176.49.48 NeoForge 1.21.1.jar` | 176.49.49 (Modrinth 1.20.1; GH main HEAD 59fa1eb18a 2026-05-13) | [Repo](https://github.com/SmartStreamLabs/Create--Structures-Arise) | create (required) | None | Datapack-backed NeoForge structure mod (28 Create structures). |
| `port-structures` | `create-structures-overhaul` | Create: Structures Overhaul | `create_structures_overhaul-1.4.0-neoforge-1.21.1.jar` | 2.0.0 (Modrinth 1.20.1 Forge; list jar is 1.4.0-neoforge-1.21.1) | [Repo](https://github.com/denmoth/create_structures_overhaul) | create (required) | None | Check GH main HEAD (0e6ab4abef, multiloader 1.20.1) for structures/assets vs Modrinth 1.4.0 NF 1.21.1. |
| `port-compat` | `appliedcreate` | Applied Create | `appliedcreate-1.21.1-1.1.7.jar` | 1.1.8 (Modrinth) / branch 1.21.1-neoforge HEAD fdf6fb959e (2026-10-03, tag 1.21.1-1.1.7) | [Repo](https://github.com/MOAKIEE/AppliedCreate) | create (required), ae2 (required — UNPORTED!), kotlinforforge (required — UNPORTED!) | appliedenergistics2, kotlinforforge | Likely hard-Java AE2 + Kotlin dep. Document in COMPAT_REPORT.md if unviable standalone. |
| `port-compat` | `create-ae2recipes` | Create: AE2 recipes | `create_ae2recipes-0.2.0+1.21.1.jar` | 0.2.0+1.21.1 (branch mc1.21.1 HEAD bb3003b194, 2026-09-21) | [Repo](https://github.com/kousuke1902/Create_AE2recipes) | create (required), ae2 (optional/mod_loaded guard for recipes) | appliedenergistics2 (optional via neoforge:mod_loaded) | Check if pure recipes! Very strong candidate for safe 26.4 port with neoforge:mod_loaded guards. |
| `port-compat` | `create-otbwg-compat` | Create: Oh The Biomes We've Gone Compat | `create-otbwg-compat-1.0.jar` | 1.0 (CurseForge; author: Blizzor) | [CurseForge (binary)](https://www.curseforge.com/minecraft/mc-mods/create-oh-the-biomes-weve-gone-compat) | create (required), biomeswevegone (optional via neoforge:mod_loaded) | biomeswevegone (optional via mod_loaded) | Recipe compat mod — strong candidate for neoforge:mod_loaded-guarded 26.4 port. |
| `port-compat` | `create-o-plenty` | Create: Create O' Plenty | `CreateOPlenty-NeoForge-Create+6.0.7-3.0.jar` | 3.0 (master HEAD 5b381c3439, 2026-01-04) | [Repo](https://github.com/MehdiNoui/CreateOPlenty) | create (required), biomesoplenty (optional via neoforge:mod_loaded) | biomesoplenty (optional via mod_loaded) | Recipe/datapack compat — ideal for neoforge:mod_loaded-guarded 26.4 port. |
| `port-compat` | `create-oritech-compat` | Create Oritech Compat | `createoritechcompat-1.20.1-1.0.jar` | 1.0 (CurseForge; author: fixdol; list jar is 1.20.1-1.0) | [CurseForge (binary)](https://www.curseforge.com/minecraft/mc-mods/create-oritech-compat) | create (required), oritech (optional via neoforge:mod_loaded) | oritech (optional via mod_loaded) | Crushing/washing recipe compat between Create & Oritech. |
| `port-compat` | `create-mekanism-compat` | Create Aeronautics: Mekanism Compatibility | `create_mekanism_compat-0.1.21.jar` | 0.1.21 (tag v0.1.21, HEAD 4dcad99b77 2026-06-30) | [Repo](https://github.com/2b2m-org/CreateAeronauticsMekanismCompat) | sable (required), mekanism (required — UNPORTED!) | mekanism | Compatibility fixes for Mekanism blocks on Sable/Aeronautics contraptions — likely hard-Java Mekanism mixins/APIs. |
| `port-compat` | `camw` | Create Aeronautics: Mekanism Weight | `camw-NEOFORGE-1.0.0-1.21.1.jar` | 1.0.1 (CurseForge; author: Thanatoros) | [CurseForge (binary)](https://www.curseforge.com/minecraft/mc-mods/create-aeronautics-mekanism-weight) | create-aeronautics (required), mekanism (block weight data/compat) | mekanism (if data-only tags/JSON, can port safely!) | Reassigned from mystery list to @port-compat (pure Mekanism block weight compat for Aeronautics — if JSON/data-only, easily portable with zero Mekanism crash!). |
| `port-compat` | `create-sophback-compat` | Create: Sophisticated Backpacks Compat | `create_sophback_compat-1.0.jar` | 1.0 (Modrinth) | [Modrinth (binary)](https://modrinth.com/mod/create-sophisticated-backpacks-compat) · [JAR](https://cdn.modrinth.com/data/BAEkFrvn/versions/MGpIgh9e/create_sophback_compat-1.0.jar) | create (required), sophisticatedbackpacks (required — UNPORTED!) | sophisticatedbackpacks | Distinct from P3pp3rF1y's SophisticatedBackpacksCreateIntegration (which actually has 26.3!). Check if pure recipes/data or Java. |
| `port-compat` | `extremereactors2-createcompat` | Extreme Reactors Create Compat | `ExtremeReactors2-CreateCompat-1.21.1-1.0.4.jar` | 1.0.4 (CurseForge; list jar) | [Repo](https://github.com/ZeroNoRyouki/ExtremeReactors2) | create (required), bigreactors / ExtremeReactors2 (required — UNPORTED!) | bigreactors (ExtremeReactors2), zerocore2 | Hard compat module for Extreme Reactors 2 + Create (check if pure recipes vs Java API). |
| `port-compat` | `unify` | Uniful (Create: Unify lineage) | `unify-1.0a.jar` | 1.0a (CurseForge file ID 6771148; author: LopyLuna) | [Repo](https://github.com/LopyLuna/Create-Unify) | create (optional/likely for Create addon unification) | None | Flagged as Create-Unify successor by LopyLuna (material/ore/ingot unification library for Create addons). Inspect whether needed/wanted alongside standalone addons. |

## Newly Discovered & Reclassified Entries

- **`shield_generators-1.4.0.jar`** -> **CONFIRMED** Create Aeronautics / Sable shield addon by `fluffy_squishy` (`port-aero-misc`).
- **`azimuth-1.4.5.jar`** -> **CONFIRMED** Create addon API (`Aztech-Modding/Azimuth`, latest `1.4.10`, required `>=1.4.6` by `bits-n-bobs`, `port-aero-misc`).
- **`struts-1.3.0.jar`** -> **CONFIRMED** Strut Your Stuff library (`cakeGit/StrutYourStuff`, latest `1.3.1`, required by `bits-n-bobs`, `port-aero-extra`).
- **`lever-drugster-1.8.8.jar`** -> **CONFIRMED** Create/Aeronautics throttle lever rework (`port-aero-misc`).
- **`camw-NEOFORGE-1.0.0-1.21.1.jar`** -> **CONFIRMED** Create Aeronautics: Mekanism Weight (routed to `port-compat`).
- **`cms-neoforge-1.1.0.jar`** -> **Create More Seats** (`ProgrammerLP/create_more_seats`, v1.2.0, NOT Create Mechanical Spawner! Already ported by `port-util-addons`).
- **`unify-1.0a.jar`** -> **Uniful** (`Create-Unify` successor by LopyLuna, routed to `port-compat` for audit).
- **`fluidic_tanks-1.1.1.jar`** -> **Fluidic Tanks** (supports Create/Aeronautics/Mekanism/etc., `port-tech-addons`).
- **`createnewbeg-0.1.0-1.21.1.jar`** -> Actually a **structure** mod (kept under `port-food-addons` owner to match brief).

## Superseded Duplicates

- `linktablet-1.11.1.jar` → superseded by `linktablet-1.12.0.jar` (Duplicate older version of Create: Redstone Link Tablet (latest is 1.14.0).)
- `ConstructionSticks-1.21.1-1.4.1.jar` → superseded by `ConstructionSticks-1.21.1-1.4.2.jar` (Duplicate older version of non-Create mod Construction Sticks.)

## Explicitly Verified Non-Create Exclusions (Mystery & False-Positive Mods)

| Entry | Reason |
|---|---|
| `addonslib-neoforge-1.21.1-1.14.jar` | AddonsLib (Samlegamer) — registration library for Macaw's mods, NOT Create. |
| `ae2lt-2.0.9.jar` | AE2 Lightning Tech — AE2 addon, NOT Create. |
| `AGA Neo1.21.1 1.1.0.jar` | AE2 Growth Accelerators (AGA) — Applied Energistics 2 addon, NOT Create. |
| `aipatternforge-1.3.3.jar` | AE2 pattern utility mod (not Create). |
| `anvilcore-10.1 Release-neoforge-1.21.1.jar` | AnvilCore (SmartStreamLabs, discontinued) — general library, NOT Create. |
| `applied-experienced-1.21.1-1.3.2.jar` | Applied Experienced — AE2 + ExperienceLib addon, NOT Create. |
| `applied-generators-0.2.5+1.21.1.jar` | Applied Generators — AE2 generator addon, NOT Create. |
| `appliedsoul-1.21.1-2.0.3.jar` | Applied Soul — AE2 addon, NOT Create. |
| `appliedsticks-1.21.1-1.2.1.jar` | Applied Sticks — AE2 addon, NOT Create. |
| `aquariuslibs-1.2.0-neoforge-1.21.1-21.1.217.jar` | Aquarius Libs — library for aquariusplayz mods, NOT Create. |
| `atmosphericwatergenerator-1.0.15-neoforge-1.21.1.jar` | Mekanism Atmospheric Water Generator (MamaeMDL) — Mekanism addon, NOT Create. |
| `attributification-neoforge-2.0.5+1.21.1.jar` | Attributification — entity attribute unification mod, NOT Create. |
| `AutochefsDelight-1.21.1-NeoForge-2.0.3.jar` | Autochef's Delight (Snownee) — Farmer's Delight stacked cooking & recipe optimizer, NOT a Create addon (deps: farmers-delight only). |
| `berezka_api-1.2.9.5-fix-neoforge-1.21.1.jar` | Berezka API — library for Berezka structure mods, NOT Create. |
| `bloodbits-2.1.6-neoforge-1.21.1.jar` | Blood Bits — cosmetic blood particle mod, NOT Create. |
| `cc-dyson-cube-programm-1.2.0.jar` | CC: Dyson Cube Project (schinki) — CC:Tweaked addon for Dyson Cube Project, NOT Create. |
| `configurable-3.5.2+1.21.1-neoforge.jar` | Configurable (Bawnorton) — decentralized config library, NOT Create. |
| `delightlib-26.05.18-1.21-neoforge.jar` | DelightLib (Axperty) — Farmer's Delight addon library, NOT Create. |
| `dysoncubeproject-1.0.5.jar` | Dyson Cube Project (Buuz135) — standalone Dyson sphere megastructure mod, NOT Create. |
| `engineers_delight-neoforge-1.21.1-2.0.1.jar` | Engineers Delight — Farmer's Delight + Immersive Engineering compat, NOT Create. |
| `experiencelib-1.21.1-1.2.1.jar` | ExperienceLib (alec016) — standalone XP handling library, NOT Create. |
| `fism+1.21.1-neoforge-1.0.5.jar` | Faster Iris Shadow Mapper (maDU59) — Iris shader optimization mod, NOT Create. |
| `gundb-2.2.1-1.21.1.jar` | TACZ: Durability — TaCZ gun durability addon, NOT Create. |
| `hydrol-1.21.1-1.3.2.jar` | Hydrological (ConsumerOfCows/Apothicon) — Overworld terrain & biome worldgen mod, NOT Create. |
| `hzlib-neoforge-1.21.1-1.0.0.jar` | HZLib (Heria Zone) — entity/animation library, NOT Create. |
| `iaie-1.2-1.21.1.jar` | Immersive Aircraft x Immersive Engineering compat — NOT Create. |
| `immersive_aircraft-1.4.6+1.21.1-neoforge.jar` | Immersive Aircraft — standalone aircraft mod, NOT Create. |
| `immersive_machinery-0.2.0+1.21.1-neoforge.jar` | Immersive Machinery — standalone machinery mod (Luke100000), NOT Create. |
| `immersive_mechanical-2101.0.0-pre5-fix3.jar` | Immersive Mechanical (ch1335/immersiveMechanical) — Immersive Engineering multiblock addon, NOT Create. |
| `immersive_optimization-neoforge-1.21.1-0.2.0.jar` | Immersive Optimization — general tick optimization mod, NOT Create. |
| `jdte-0.5.7.jar` | Just Dire Things Extra — Just Dire Things addon, NOT Create. |
| `jegn-1.8.0+neoforge1.21.1.jar` | Just Enough Guns NeoForge — gun mod, NOT Create. |
| `lava_generator-1.0.0-neoforge-1.21.1.jar` | Mekanism Cobblestone to Lava Generator (MamaeMDL) — Mekanism addon, NOT Create. |
| `lmft-1.1.1+1.21.9-neoforge.jar` | Load My F***ing Tags — general tag loader utility, NOT Create. |
| `mifa-neoforge-1.21.x-2.1.0.jar` | More Industrial Foregoing Addons — Industrial Foregoing addon, NOT Create. |
| `Myotus-1.21.1-19.1.0-hotfix1.jar` | Myotus Lib (myogoo) — AE2 terminal customization library, NOT Create. |
| `mysterious_mountain_lib-1.2.15-1.21.1.jar` | Mysterious Mountain Lib — Farmer's Delight addon library, NOT Create. |
| `mysticalengineering-21.1.1-1.0.1-neoforge.jar` | Mystical Engineering / Garden Cloches — Mystical Agriculture + IE compat, NOT Create. |
| `neruina-3.3.3+1.21.1-neoforge.jar` | Neruina — ticking entity crash fixer, NOT Create. |
| `neurolib-0.3.3-1.21.1.jar` | NeuroLib (vomiter-scp-zh) — mob AI adjustment library, NOT required by AeroWorks/Aeronautics. |
| `observable-5.4.4.jar` | Observable — TPS profiler mod, NOT Create. |
| `polyeng-0.4.1.jar` | Polymorphic Energistics — AE2 + Polymorph compat, NOT Create. |
| `rechiseledae-1.0.1-neoforge-mc1.21.1.jar` | Rechiseled: AE2 — Rechiseled + AE2 compat, NOT Create. |
| `satako-neoforge-1.21.1-8.0.169.jar` | Satako (AlexiyOrlov) — general modding library, NOT Create. |
| `servant-0.2.0-release.1.jar` | Servant: Sealbound Companions — companion/prisoner mod, NOT Create. |
| `snassets-1.0.2.jar` | SnAssets Library - General (Mr_Mulle) — shared sound/texture asset library (Immersive Aircraft etc.), NOT Create. |
| `soulplied_energistics-1.0.3.jar` | Soulplied Energistics — AE2 + Industrial Foregoing Souls compat, NOT Create. |
| `tf_dnv-2.0.3.jar` | Twilight Forest - Dungeons & Villages — Twilight Forest addon, NOT Create. |
| `thunderbolt-1.0.6.jar` | Thunderbolt Core (ae2lt/Thunderbolt-Core) — core library for AE2 Lightning Tech, NOT Create. |
| `ZoNiEx-1.2.1-neoforge-1.21.1.jar` | Zombie Nightmare Expansions — horror zombie mob mod, NOT Create. |

## Other Excluded Non-Create Entries (360 mods)

Full machine-readable list of all 463 entries with individual reasons is stored in `ADDON_CATALOG.json` under `excluded_non_create`. Summary by reason:

- **71**: General utility / QoL / RPG / deco mod — NOT Create.
- **46**: Farmer's Delight / food & farming ecosystem — NOT Create.
- **46**: Shared modding library / dependency (non-Create) — NOT Create.
- **43**: Standalone tech/automation mod (non-Create) — NOT Create.
- **33**: Worldgen / dimension / structure mod (non-Create) — NOT Create.
- **23**: Applied Energistics 2 (AE2) ecosystem — NOT Create.
- **21**: Mobs / horror / biome content mod — NOT Create.
- **18**: Disabled client/perf/shader mod (.disabled) — NOT Create.
- **17**: Mekanism ecosystem — NOT Create.
- **12**: Weapons / armor / tactical mod — NOT Create.
- **12**: Macaw's decorative building mods — NOT Create.
- **10**: YUNG's Better Structures worldgen mods — NOT Create.
- **8**: Standalone non-Create mod — NOT Create.
