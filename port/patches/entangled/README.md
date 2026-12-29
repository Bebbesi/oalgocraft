# Entangled (`entangled`) — MC 26.4 Port & Suite Fusion Notes

- **Target:** Minecraft 26.4 / NeoForge `26.4.0.32-beta` / Temurin JDK 25 / native Vulkan
- **Parent Suite:** `SuperMartijn642-Suite-26.4.jar` (`supermartijn642corelib` `1.1.28.1`, `supermartijn642configlib` `1.1.8`)
- **Upstream Source:** Modrinth official MC 26.4 NeoForge release `entangled-1.4.1-neoforge-mc26.4.jar` (`versionId=PlkYewBh`, GitHub `SuperMartijn642/Entangled` branch `neoforge-26.4` @ `8aa6161d92`, upstream SHA-256 `4baf4a8eb8384dd9d214aa5fa4a434e290c7da0d11bcc9f6ca5eecfb7475f279`). Replaces KTA 1.21.1 `entangled-1.3.21` while preserving 100% of registry IDs (`entangled:block`, `entangled:item`, `entangled:tile`, `entangled:binder_target`, tags, and recipes) and including upstream 1.3.22–1.4.1 fixes (chunk unload loop fix, unloaded target chunk-load fix, redstone forwarding, render crash isolation, Jade 26.4.1 plugin).

## Surgical Patches Applied

1. **`com/supermartijn642/entangled/EntangledClient.class` (ASM `ClassWriter(cr, COMPUTE_MAXS)`, `flags=0`):**
   - Added `modid = "entangled"` to class-level `@EventBusSubscriber(Dist.CLIENT)`.
   - Required for multi-mod fusion into `SuperMartijn642-Suite-26.4.jar`: without an explicit `modid`, FML 13 `AutomaticEventSubscriber` falls back to `mod.getModId()` for every mod container in the fused JAR, registering `EntangledClient`'s client event listeners 11 times.
2. **`META-INF/neoforge.mods.toml` & `banner_entangled.png`:**
   - Relaxed `neoforge` `versionRange` from `[26.4.0.34-beta,)` to `[26.4.0.32-beta,)` (verified zero references to 26.4.0.34-beta-only APIs; Entangled has no menus/containers).
   - Relaxed `supermartijn642corelib` `versionRange` from `[1.1.29.1,1.2.0)` to `[1.1.28.1,1.2.0)` (verified zero references to 1.1.29+ `CustomBlockEntityRenderer` or `openMenu` additions; 100% CoreLib 1.1.28.1 bytecode link parity).
   - Renamed `banner.png` -> `banner_entangled.png` and updated `bannerFile = "banner_entangled.png"` to match `SuperMartijn642-Suite-26.4.jar` naming and avoid colliding with `durabilitytooltip`'s `banner.png`.
3. **`entangled.mixins.json`:**
   - Bumped `compatibilityLevel` from `JAVA_17` to `JAVA_25` (matching classfile major 69 and all 9 existing suite mixin configs). `BlockStateBaseMixin` uses MixinExtras `@ModifyReturnValue` + `@Inject` only (zero `@Overwrite`, zero `@Redirect`, zero inline fields, zero `IMixinConfigPlugin`).
4. **Packaging Hygiene:**
   - Stripped 9 unused `.cache/*` datagen cache files; zero JAR signatures; zero duplicate ZIP entries.

## Verification Summary

- `verify_patched_jar.py`: PASS (`154,427` B, `27` classes, `max_major=69`, `dup_e=0`, `sigs=0`, `bad_jij=0`, `dup_members=0`, `GL=0/0/0/0/0`).
- `javap -v -p`: `rc=0` across all 27/27 classes; `@EventBusSubscriber(value=[Dist.CLIENT], modid="entangled")` verified.
- Temurin 25 `java -Xverify:all` against MC 26.4 + NeoForge `26.4.0.32-beta` + `SuperMartijn642-Suite-26.4.jar` + `Jade-mc26.4-NeoForge-26.4.1.jar` + live pack suites: `27/27` classes explicitly verified by HotSpot verifier (`148` methods/ctors, `72` fields, `0` errors).
- Dry-run `merge_mod_jars.py --strict-collisions` atop `SuperMartijn642-Suite-26.4.jar`: PASS (`11` mods, `0` split packages, `0` resource collisions, `0` warnings, `2` JSONs merged: `assets/minecraft/atlases/blocks.json` & `data/minecraft/tags/block/mineable/pickaxe.json`, `172` AT rules including both Entangled ATs, fused suite PASS on `verify_patched_jar.py`).
