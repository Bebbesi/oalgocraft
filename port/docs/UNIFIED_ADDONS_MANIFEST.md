> **Production Fusion Update (`v1.0.40`):** Instead of shipping separate `create-aeronautics-bundled-26.4-1.3.3.jar` + `create-addons-unified-26.4.jar`, OalgoCraft `v1.0.40` fuses **`88` mods** into a single **`Create-Suite-26.4.jar`** (`169,236,578` B, SHA-256 `36A6E7A05B77E69A5376EEE21C6A6C9CDCB68B43E4B3E63D449E66904AA21F03`): `46` base Create-Suite mods (dual-API bridged via `port/tools/patch_create_addons_abi_26_4.py`) + rebuilt `aeronautics`/`offroad`/`simulated` `1.3.3` + `39` net-new deduplicated addons (dropping the `4` duplicates already in base Create-Suite: `copycats`, `create_new_age`, `createaddition`, `createdeco`). Companion physics JAR: `sable-neoforge-26.4-2.0.7.jar` (`12,994,566` B, SHA-256 `E62FFC5BFD47654D15A51974A2C4067177BA2EEC9C8507F4E1403A941AE0A8AE`, with `#1154` `patch_sable_veil_glsl_writer_26_4.py` applied). Built with `port/tools/fuse_create_aeronautics_addons_26_4.py`. Credits to **NevilKcrtl** (PR #1150) for the addon catalog, triage, and porting docs.

# Create & Aeronautics Unified Addons Manifest (MC 26.4 / NeoForge 26.4 / Java 25)

- **Bundle File**: `create-addons-unified-26.4.jar`
- **Container Mod ID**: `create_addons_unified` (`1.0.0`)
- **Target**: Minecraft `26.4` / NeoForge `26.4.0.32-beta` / Java 25 (RenderPearl / Vulkan)
- **Included Addon JARs**: `43`
- **Included `[[mods]]` Count**: `43`
- **Hoisted Shared Libraries**: `0`
- **Bundle Size**: `34,059,451` bytes (32.48 MiB)
- **Bundle SHA-256**: `e2751b7d9d4a72f49e2f31d427472f6447476a5ba2332c158700a725404526af`
- **Built At**: 2026-12-27 20:33:45 UTC

## Core Baseline JARs

| Core JAR | Mod ID(s) | Size (bytes) | SHA-256 |
| --- | --- | ---: | --- |
| `create-26.4-6.0.11.jar` | `create@6.0.11`, `flywheel@1.0.6`, `catnip@1.0.99999+mc26.4`, `ponder@1.0.99999+mc26.4` | `19,144,608` | `2f473a4f292d7e2f8be44025ba43271194957e20e3f3ff52f992284f524ae8f9` |
| `create-aeronautics-bundled-26.4-1.3.3.jar` | `aeronautics_bundled@1.3.3`, `aeronautics@1.3.3`, `offroad@1.3.3`, `simulated@1.3.3` | `33,181,543` | `06fa541baa79edd8e42a9788b2ed08a41b7c2077f72afbc76a6f4505551f866d` |
| `imguimc-neoforge-26.4-2.0.5.jar` | `imguimc@2.0.5` | `10,674,972` | `97b6898b6120e9ba53bcdab0559f7c5894f71e771d78411c5423725378073789` |
| `sable-neoforge-26.4-2.0.7.jar` | `sable@2.0.7`, `sablecompanion@1.6.0`, `veil@4.4.1` | `13,018,743` | `893dafcb4785ba307fa087e2fe4d3540763cab77b4db9f563a8f1db01dbbd17c` |

## Included Addons

| # | Slug / File | Mod ID(s) | Display Name | Version | Upstream Release | Size (KB) | SHA-256 (16) | Nested Lib Notes |
| --- | --- | --- | --- | --- | --- | ---: | --- | --- |
| 1 | `aeronautics_joystick.jar` | `aeronautics_joystick` | Aeronautics Joystick | `3.0.0` | 3.0-1.21.1 (CurseForge; internal 1.0.0) | 71.3 | `2a656c376c261cdc` | — |
| 2 | `aeroworks.jar` | `aeroworks` | Create: Aeroworks | `1.5.0` | 1.5.0+mc1.21.1 | 710.3 | `ca7ed081e1017a6b` | — |
| 3 | `azimuth.jar` | `azimuth` | Azimuth | `1.4.10` | [1.4.10](https://github.com/Aztech-Modding/Azimuth) | 144.9 | `1d6990308d36263a` | — |
| 4 | `bits-n-bobs.jar` | `bits_n_bobs` | Create Bits 'n' Bobs | `2.3.5` | [2.3.5](https://github.com/Industrialists-Of-Create/Create-Bits-n-Bobs) | 2130.1 | `6274bdd104ae5606` | — |
| 5 | `camw.jar` | `camw` | Create Aeronautics: Mekanism Weight | `1.0.1` | 1.0.1+neoforge-1.21.1 (Modrinth/CurseForge) | 7.6 | `41fd36eaf0cc7711` | — |
| 6 | `cms.jar` | `cms` | Create More Seats | `1.2.0` | [1.2.0](https://github.com/ProgrammerLP/create_more_seats) | 585.5 | `e302fd8abfc3829a` | — |
| 7 | `copycats.jar` | `copycats` | Create: Copycats+ | `3.0.11+mc.26.4-neoforge` | [3.0.11+mc.1.21.1-neoforge](https://github.com/copycats-plus/copycats) | 1425.7 | `83b752e96e89b6ab` | — |
| 8 | `cr-aero-structures.jar` | `cr_aero_structures` | Create Aeronautics Structures | `1.1.0` | [1.1.0](https://github.com/Kriksmerti08/Create-Aeronautics-Structures) | 464.2 | `1fa425715936e92a` | — |
| 9 | `create-ae2recipes.jar` | `create_ae2recipes` | Create: AE2 recipes | `0.2.1+26.4` | [0.2.1+1.21.1](https://github.com/kousuke1902/Create_AE2recipes) | 103.3 | `d89c5e25caf82418` | — |
| 10 | `create-aeronautics-copycat-wing.jar` | `copycat_wing` | Create Aeronautics: Copycat Wing | `1.0.4` | [1.0.4](https://github.com/mumu17-git/CreateAeronauticsCopycatWing) | 105.5 | `074ebd4c6ef2d1a2` | — |
| 11 | `create-chocolate.jar` | `create_chocolate` | Create More Chocolate | `3.6.0-26.4` | 3.6.0-1.21.1 (CurseForge 1006891) | 537.7 | `bab3ac7d5511a7eb` | — |
| 12 | `create-chocolate-fountain.jar` | `create_chocolate_fountain` | Create Chocolate Fountain | `1.1.0` | [1.21.1-1.1.0](https://github.com/flaulox/CreateChocolateFountain) | 64.7 | `8fcdd0a5fd5419e0` | — |
| 13 | `create-easy-structures.jar` | `create_easy_structures` | Create: Easy Structures | `0.2a` | 0.2a | 441.1 | `5c22249c60bfe17b` | — |
| 14 | `create-energy-meter.jar` | `industrial_motor_meter` | Create: Energy Meter | `0.1.0` | 0.1.0 (CurseForge) | 31.5 | `d548489bfe40e8f5` | — |
| 15 | `create-ice-creams.jar` | `create_ice_creams` | Create: Ice & Creams | `0.11` | [0.11](https://github.com/HarlowWorks/Create-Ice-Creams) (WIP remake; list had CF 1.51) | 197.9 | `2c1c13f4462c42fa` | — |
| 16 | `create-new-age.jar` | `create_new_age` | Create: New Age | `1.2.1+mc26.4` | [1.2.0+mc1.21.1](https://gitlab.com/antarcticgardens/create-new-age) | 928.7 | `b63dd2578c290278` | — |
| 17 | `create-new-age-accumulators.jar` | `create_new_age_accumulators` | Create: Accumulators | `1.7.0` | [1.7.0](https://github.com/Robo-dude999999/Create-New-Age-Accumulators) | 1139.0 | `3d046625476c5c98` | — |
| 18 | `create-new-beginnings.jar` | `createnewbeg` | Create: New Beginnings | `0.1.1` | [0.1.1](https://github.com/Kessatsu/Create-New-Beginnings) | 861.8 | `df0ef746732d5178` | — |
| 19 | `create-o-plenty.jar` | `createoplenty` | Create O' Plenty | `3.0.0` | [3.0](https://github.com/MehdiNoui/CreateOPlenty) | 26.8 | `256d079e70487301` | — |
| 20 | `create-oritech-compat.jar` | `createoritechcompat` | Create Oritech Compat | `1.0.0` | 1.0 (CurseForge 1211589) | 10.3 | `a310884d9193a6c9` | — |
| 21 | `create-otbwg-compat.jar` | `create_otbwg_compat` | Create: Oh The Biomes We've Gone Compat | `1.0.0` | 1.0 (CurseForge 1285600) | 502.7 | `c9a5743ad1898f09` | — |
| 22 | `create-pillagers-arise.jar` | `create_pillagers_arise` | Create: Pillagers Arise | `132.36` | 132.36 (CurseForge) | 1881.9 | `a2ebefee77732504` | — |
| 23 | `create-polymer.jar` | `createpolymer` | Create: Polymer | `1.0.3` | 1.0.3 | 467.0 | `a5b9a850c6fdade9` | — |
| 24 | `create-quarry.jar` | `create_quarry` | Create: Quarry | `1.1.0` | 1.1.0 | 97.0 | `9938f00d0c7dc300` | — |
| 25 | `create-real-water-wheel.jar` | `create_real_water_wheel` | Create: Real Water Wheel | `1.3.0` | 1.3 (CurseForge) | 106.5 | `0cc7401db7ff5d34` | — |
| 26 | `create-rustic-structures.jar` | `create_rustic_structures` | Create: Rustic Structures | `1.0.1` | 1.0.1 | 736.0 | `876c0f266836a23f` | — |
| 27 | `create-sophback-compat.jar` | `create_sophback_compat` | Create: Sophisticated Backpacks Compat | `1.0.0` | 1.0 | 662.3 | `bd3e0d97073f7c1d` | — |
| 28 | `create-structures-arise.jar` | `create_structures_arise` | Create: Structures Arise | `176.49.49` | [176.49.49](https://github.com/SmartStreamLabs/Create--Structures-Arise) | 1119.4 | `c5fe4d376fb4eb4a` | — |
| 29 | `create-structures-overhaul.jar` | `create_structures_overhaul` | Create: Structures Overhaul | `1.4.0` | 1.4.0 (CurseForge 7198199, Nether Update) | 534.5 | `8d2dc695dce6ab9a` | — |
| 30 | `create_simulated_thrusters.jar` | `create_simulated_thrusters` | Create Simulated Thrusters | `1.1.1` | [1.1.1](https://github.com/Leclowndu93150/Create-Simulated-Thrusters) (CF/GH master; MR lags at 1.0.1) | 292.8 | `4fd2ddb7a8007e2a` | — |
| 31 | `createaddition.jar` | `createaddition` | Create Crafts & Additions | `1.7.3` | [neoforge-1.21.1-1.7.2](https://github.com/mrh0/createaddition) | 1673.4 | `d0bf470550daea24` | — |
| 32 | `createatomic.jar` | `createatomic` | Create: Atomic | `1.3.2` | [1.3.2](https://github.com/mrh0/createatomic) | 994.1 | `3384463650605a72` | — |
| 33 | `createdeco.jar` | `createdeco` | Create Deco | `2.2.0` | [2.2.0](https://github.com/talrey/CreateDeco) | 3175.5 | `98cbf60cbe0b36f8` | — |
| 34 | `createmechanicalcompanion.jar` | `createmechanicalcompanion` | Create Mechanical Companion | `1.10-neoforge-26.4` | [1.9-neoforge-1.21.1](https://github.com/marc0sj0estar/Create-Mechanical-Companion) | 357.7 | `a5f31d82ad31579e` | — |
| 35 | `creatingspace.jar` | `creatingspace` | Creating Space | `1.7.23` | [1.7.23](https://github.com/RealAntEngineer/creating_space) | 2367.8 | `5eef9e7bc553f1e6` | — |
| 36 | `electroenergetics.jar` | `electroenergetics` | Create Electro Energetics | `26.4-1.1.5` | [1.21.1-1.1.5](https://github.com/george8188625/Create-Electro-Energetics) | 4655.5 | `932ffd585e74dab4` | — |
| 37 | `fluidic-tanks.jar` | `fluidic_tanks` | Fluidic Tanks | `1.1.1` | 1.1.1 | 1012.0 | `2f5ff423a45f666b` | — |
| 38 | `lever-drugster.jar` | `analogleverdrag` | lever drugster | `1.8.9` | 1.8.9 | 477.0 | `d919ad33205b6de0` | — |
| 39 | `linearbearing.jar` | `linearbearing` | Create: Linear Bearing | `1.3.5` | 1.3.5 | 172.4 | `ddcde148aa82ca0e` | — |
| 40 | `linktablet.jar` | `linktablet` | Create: Redstone Link Tablet | `1.14.0` | [1.14.0](https://github.com/FryD420/redstone-link-tablet) | 674.3 | `c1921c6248cd2386` | — |
| 41 | `morepropulsion.jar` | `morepropulsion` | More Propulsion | `1.8.3` | 1.4.0 (CurseForge 1603705; internal 1.8.3) | 954.7 | `85e4f667a2bfa688` | — |
| 42 | `shield_generators.jar` | `shield_generators` | Shield Generators | `1.4.0` | 1.4.0 (CurseForge 1559550) | 153.1 | `50cd63ccc046fa7e` | — |
| 43 | `struts.jar` | `struts` | Strut Your Stuff | `1.3.1` | [1.3.1](https://github.com/cakeGit/StrutYourStuff) | 182.9 | `7f72a7859f7d0aec` | — |

## Full Addon SHA-256 Checksums

- `aeronautics_joystick.jar`: `2a656c376c261cdc02759287f00798356a260e974500ef8a8169c6c070d2c49e`
- `aeroworks.jar`: `ca7ed081e1017a6bccff880af5af144da386bc81088e8b98e6e559241a10639d`
- `azimuth.jar`: `1d6990308d36263a674df08f3f79f383712a9489de26e0b29cc82f1c94fc651e`
- `bits-n-bobs.jar`: `6274bdd104ae5606bb4901819784ec99f8fef3108e1161ec564ebbe0eb8b83b8`
- `camw.jar`: `41fd36eaf0cc771171929eebd6f7fb8bbc44e0f71954ae61d7ba60098f85630f`
- `cms.jar`: `e302fd8abfc3829aeb81177ab70a68b9ef07b3ba7c9687b6799363d6bdcb1b75`
- `copycats.jar`: `83b752e96e89b6ab421006954f457dd33628cc767b1da26584606bf3580b5169`
- `cr-aero-structures.jar`: `1fa425715936e92a8bf183c11748a1d3f78ca7ce11fb9956e75834a1cdd914a2`
- `create-ae2recipes.jar`: `d89c5e25caf8241860abfba50e233c29ec59fc11ab81aafb31d6970b5efc5341`
- `create-aeronautics-copycat-wing.jar`: `074ebd4c6ef2d1a225e536e9a87bf35bfc26e6c7c3a1b06d8cb2b984e6ebded5`
- `create-chocolate.jar`: `bab3ac7d5511a7ebe14434613fee01dc4f838d92631c29c6541370f21ba178ce`
- `create-chocolate-fountain.jar`: `8fcdd0a5fd5419e0df99755b4898506c897c9ee163ae7cd027a8c64ec7cd1ccc`
- `create-easy-structures.jar`: `5c22249c60bfe17b9b0c83eadd95c11e3b63e4b7d65df6c05524addd3e27edcd`
- `create-energy-meter.jar`: `d548489bfe40e8f5e14aa470cc6c0e2fc10d5454f0699fd52600b54c664c1130`
- `create-ice-creams.jar`: `2c1c13f4462c42fa89f7f6a31ee3503f504659e58f41135610bef46077797d46`
- `create-new-age.jar`: `b63dd2578c2902786b1cc016f5f69928cc793574d7a64418bd9baffc170dd260`
- `create-new-age-accumulators.jar`: `3d046625476c5c9814be224b444b02339c6599050ee3876a838bb647b1375024`
- `create-new-beginnings.jar`: `df0ef746732d5178deae6597f21d61d00ec0ee802ecea0c5f8a5e3ffc7f16b28`
- `create-o-plenty.jar`: `256d079e704873011254003cc9c653d448d95cc23b0cab3878c4e1ec53d151ee`
- `create-oritech-compat.jar`: `a310884d9193a6c9c0b72756db70ce9065da8c427b627f3169bc906ccfb4e8a5`
- `create-otbwg-compat.jar`: `c9a5743ad1898f09153b42f9ea93b0b51e4adc56ef4028b38ae5c7a92fb083c9`
- `create-pillagers-arise.jar`: `a2ebefee77732504327bfab5ea327c4a7e5c89285d9ec217e0502fa3db63b3c1`
- `create-polymer.jar`: `a5b9a850c6fdade9f1e242ce1abc3ccea683bed21975f57db7bf5c8b0afb9b9a`
- `create-quarry.jar`: `9938f00d0c7dc3003d14d2a6c1bcff1982058899186e53782f918dafd307b556`
- `create-real-water-wheel.jar`: `0cc7401db7ff5d346218273a3437ad4316fbfc029654d6e4b4a33e979581a052`
- `create-rustic-structures.jar`: `876c0f266836a23f3ccaad928319bd2883a980756b07e0f15235806167331c9d`
- `create-sophback-compat.jar`: `bd3e0d97073f7c1dffc15bf2b1f1b0c3cf801da64f1b24f979a67a404be0f315`
- `create-structures-arise.jar`: `c5fe4d376fb4eb4a0cb5f5af352323505b8c05600086c47c57521a1fc24a6fc8`
- `create-structures-overhaul.jar`: `8d2dc695dce6ab9ac779915bfa3736742368c9cb67e61c5a46577e68c8632da7`
- `create_simulated_thrusters.jar`: `4fd2ddb7a8007e2a9ccfc381fc44929722981e349ef27334a457036c5cbf927f`
- `createaddition.jar`: `d0bf470550daea24a0f8cc0a6a41d7c7e9d6dbf0ef7169a9dbdb16a80e39031a`
- `createatomic.jar`: `3384463650605a722450ba51b7e94501c29feae4dd1b644dce481cdb727de91b`
- `createdeco.jar`: `98cbf60cbe0b36f8c2cf3d1df00fb33c98c128ed7a96a80221ddfc6015e94e5a`
- `createmechanicalcompanion.jar`: `a5f31d82ad31579ecb36af823812eea4df1119b095af677bc4fa6a38a76d740f`
- `creatingspace.jar`: `5eef9e7bc553f1e6ecaf98c2e99796c6f5e94359f8c8ecb35dd59d9dd3c043c3`
- `electroenergetics.jar`: `932ffd585e74dab4fe0cd621d01edad968722ffb737058b04c2db749a1b27668`
- `fluidic-tanks.jar`: `2f5ff423a45f666b6db2b255b01c5d37dd5f1ecf23c041f8f49f87ec2e0aad79`
- `lever-drugster.jar`: `d919ad33205b6de0c8a899f151b3856abc392cfb781160cd6558baf626e13739`
- `linearbearing.jar`: `ddcde148aa82ca0ecefd6eecda881cb33a984ff4008b872a271e52b99e6f3ed6`
- `linktablet.jar`: `c1921c6248cd2386f40db333150f088df1a85cfe6f932d7c3204d8e4b7881c62`
- `morepropulsion.jar`: `85e4f667a2bfa688849d5c9ac8c0ece16f62844563309c52d1e8bf9eee386127`
- `shield_generators.jar`: `50cd63ccc046fa7ef995303bdd8d40ead34779565b69e9a3c5a74ca11e93a510`
- `struts.jar`: `7f72a7859f7d0aec28057b2dee3f8b22bcc1769e53153ba5abf129224f109576`

## Pre-Flight Validation Warnings

- `aeronautics_joystick.jar`: aeronautics_joystick.jar: modId 'aeronautics_joystick' missing 'iconFile'
- `azimuth.jar`: azimuth.jar: modId 'azimuth' missing 'iconFile'
- `lever-drugster.jar`: lever-drugster.jar: modId 'analogleverdrag' missing 'iconFile'
- `linearbearing.jar`: linearbearing.jar: modId 'linearbearing' missing 'iconFile'
- `morepropulsion.jar`: morepropulsion.jar: modId 'morepropulsion' missing 'iconFile'
- `shield_generators.jar`: shield_generators.jar: modId 'shield_generators' missing 'iconFile'
- `struts.jar`: struts.jar: modId 'struts' missing 'iconFile'

## Excluded Addons

| Addon | Reason |
| --- | --- |
| `createpackage (v1.0.0, lhy512103/Create-Package)` | Hard dependency on Applied Energistics 2 (ae2; not in unified pack): 40/90 Java files (242 imports) use appeng.* APIs; all 5 blocks bridge AE2 autocrafting to Create. See addons/createpackage/BLOCKED_26_4.md. |
| `appliedcreate (v1.1.8 latest, appliedcreate-1.21.1-1.1.8.jar; GitHub MOAKIEE/AppliedCreate branch 1.21.1-neoforge lags at tag 1.1.7, fdf6fb959e)` | `license="ARR"`, requires `kotlinforforge` (`[5,)`) (90/91 classes are Kotlin; no MC 26.4 NeoForge release of Kotlin for Forge exists — max CF is `6.7.0` for `1.21.9`), hard Java/Mixin dependency on `ae2` (43/91 classes import `appeng.*` APIs; `ae2` not in unified core pack). All 43 recipes output/require `appliedcreate:*` or `ae2:*`/`extendedae:*` (zero standalone subset). |
| `create-mekanism-compat (v0.1.21 latest, 2b2m-org/CreateAeronauticsMekanismCompat)` | 100% hard Java/Mixin dependency on Mekanism — 68/68 classes reference `mekanism.*`, 21/68 reference `dev.ryanhcode.sable`, 0 data files, 0 assets, `modId="mekanism" type="required"`. Cannot load inside the unified bundle when Mekanism is absent. *(Note: Mekanism `26.4.1` NeoForge does exist on Modrinth, so this mod could be ported later as a separate standalone optional JAR for packs that install Mekanism `26.4.1`.)* |
| `extremereactors2-createcompat (v1.0.4 latest, ZeroNoRyouki/ExtremeReactors2-CreateCompat, modId = "er2create")` | 43+ classes reference `it.zerono.mods.zerocore` (`zerocore`) and `bigreactors` (`ExtremeReactors2`). Neither `ZeroCore2` nor `ExtremeReactors2` has any MC 26.x release (both max at `1.21.1`). All 14 recipes/advancements reference `er2create:*` or `bigreactors:*`. |
| `autochefs-delight (v2.1.1+neoforge latest, Snownee/AutochefsDelight)` | Not a Create addon (0 refs to `simibubi/create`, 0 data, 0 assets). 8/14 classes and `autochefsdelight.mixins.json` directly target `farmersdelight` (`CookingPotBlockEntity`, etc.). Farmer's Delight NeoForge has no MC 26.x release (max `1.21.1`). Upstream `26.1-fabric` branch is Fabric-only (excluded per zero-Fabric policy). |
| `immersive-mechanical (v2101.0.0-pre6-fix3 latest, ch1335/immersiveMechanical)` | Not a Create addon (0 refs to `simibubi/create`); it is an Immersive Engineering multiblock machinery addon. 160/264 classes directly reference `blusunrize.immersiveengineering` plus mixins and access transformer. Immersive Engineering has no MC 26.x release (max `1.21.1`). |
| `unify (v1.0a latest, unify-1.0a.jar, LopyLuna)` | Closed-source (`ARR`) (`LopyLuna/Create-Unify` is the older 1.20.1 Create-Unify repo), 0 references to `simibubi/create`, 0 references to `dev/ryanhcode/sable`, and uses 9 invasive global mixins (`BlockMixin`, `BlockStateBaseMixin`, `BuildCreativeModeTabContentsEventMixin`, `CreativeModeTabMixin`, `ItemMixin`, `ItemStackMixin`, `LevelChunkSectionMixin`, `LevelMixin`, `RecipeManagerMixin`) to rewrite ores/ingots/tags across unrelated third-party mods not present in this pack. |
