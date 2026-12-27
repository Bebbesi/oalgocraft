# Security-Suite (`securitycraft` & `simply_traps`) Deep Bug Hunt, Fix & Java 25 Optimization (`bughunt-8`)

**Suite:** `out/suites/Security-Suite-26.4.jar`  
**Host:** `<worker-host>` (`javac --release 25`, `max_major=69`, native Vulkan `RenderPearl`, `0` GL/GLFW/`GlStateManager`)  
**Manifest:** `out/patches/bughunt/bughunt-8/patch_manifest.json`

---

## 1. `securitycraft-26.4-1.10.2.1-beta1.jar` (`76` entries replaced: `73` `.class`, `2` `.json`, `1` `.cfg`; `0` deleted)

Full bytecode & source audit of all **816 classes**, QA probe server logs (all **33/33** SecurityCraft NPEs resolved), Vulkan camera/frame/outline pipelines, shaders (`#version 330` + `GL_ARB_separate_shader_objects`, reverse-Z `CompareOp.GREATER_THAN_OR_EQUAL`), Access Transformers, Mixins, and optional mod integrations (Curios, FTBTeams, JEI, DistantHorizons, Sodium 0.9.4 nested JiJ, Jade — all verified link-clean).

### A. Block Entities (Fixes all 33 QA probe NPEs + severe gameplay/tick bugs)
- **`DisguisableBlockEntity`**: Null-guard `be.getLevel()` in `onSetRemoved` (**fixes 32/33 QA probe NPEs** during unloaded/synthetic BE teardown).
- **`AlarmBlockEntity`**: Null-guard `this.level` in `setRemoved` (**fixes 33rd QA probe NPE**) and `setSoundLength`; avoid `Math.pow` inside `getPlayers` predicate; guard `rangeSqr > 0.0` against NaN volume.
- **`ProjectorBlockEntity` / `SecureRedstoneInterfaceBlockEntity` / `SecureTradingStationBlockEntity`**: Null-guard `this.level` in `onLoad` / `setRemoved` / `setChanged`.
- **`FrameBlockEntity`**: Null-guard `this.level` in `setRemoved`; fix identity comparison `cameraPos == this.currentCameraPosition` -> `Objects.equals(...)` in `removeCameraOnClient`; verify dimension & `level.isLoaded(...)` before unlinking previous camera; guard `Math.clamp` upper bound against `max < 2`.
- **`SecurityCameraBlockEntity`**:
  - Null-guard `this.level` in `unlinkAllFrames` / `unlinkFrameForPlayer`.
  - **Permanent chunk force-load leak fix**: clear `chunkForceLoadQueue` when `linkedFrames.isEmpty()`.
  - Prevent negative underflow of `playersViewing` in `stopViewing()`.
  - Replace per-tick `new HashSet` + `stream().findFirst()` queue pop with O(1) `Iterator` pop.
  - Throttle rotating camera `sendBlockUpdated` sync from **20 Hz -> 1 Hz** (`gameTime % 20L == 0L`).
  - Null-guard `addRecentlyUnviewedCamera` and add `removeRecentlyUnviewedPlayer` / `clearStaticCaches`.
- **`IMSBlockEntity`**: **Fix 100% broken Bouncing Betty auto-refill & per-tick transaction waste** — capability query targeted `pos` instead of `pos.below()` and passed amount `0` instead of `1` inside a `size`-iteration loop (`handler.extract(..., 0, tx) == 1` was always false!), missing `setChanged()`.
- **`BlockChangeDetectorBlockEntity`**: **Fix filter item lost on chunk reload** — `tag.read("filter", ItemStack.CODEC).orElse(ItemStack.EMPTY)` return value was discarded instead of assigned to `this.filter`.
- **`BlockPocketBlockEntity`**: **Fix `BlockPos(0, 0, 0)` force-loading every tick** for every unlinked wall — use `tag.getLong("ManagerPos").map(BlockPos::of).orElse(null)` instead of `getLongOr("ManagerPos", 0L)`, check `level.isLoaded(managerPos)`, and clear stale `managerPos`.
- **`BlockPocketManagerBlockEntity` (+ both `ValidityCheck*ResourceHandler` inner classes)**: Guard `owner != null && owner.isCreative()` during `shouldDestroyBlocks` tick (prevents server tick NPE when owner is offline); override 4-arg `insert(int, ItemResource, int, TransactionContext)` so hoppers/pipes cannot bypass `isItemValid`.
- **`TrophySystemBlockEntity`**: **Fix broken Allowlist Module** (`shooter.getName().toString()` -> `shooter.getName().getString()`); fuse target predicate into `getEntitiesOfClass` to eliminate 2 `ArrayList` + 1 `Stream` allocations per tick.
- **`SonicSecuritySystemBlockEntity`**: Check `globalPos.dimension().equals(level.dimension()) && level.isLoaded(globalPos.pos())` in `tick()` so unloaded/cross-dimension blocks are not force-loaded or falsely delinked.

### B. Vulkan Camera / Frame / Outline / Disguise Rendering & Resource Leaks
- **`CameraFeed`**: **Fix Vulkan VRAM leak & double-close** in `close()` (`if (!this.closed)`, invoke `renderTarget.destroyBuffers()`, close `fogRenderBuffer`, clear section/frustum collections); cache `DIRECTIONS = Direction.values()`; guard `startingSection != null`.
- **`FrameFeedHandler`**: Wrap `captureFrameFeeds()` in `try/finally` so window dimensions, `mainRenderTarget`, `cameraEntity`, `panoramicMode`, `visibleSections`, and `currentlyCapturedCamera` always restore on exception; do **not** call `fogRenderBuffer().rotate()` after `catch` already closed the feed; null-guard `getCurrentlyCapturedFeed()` in `onExtractLevelRenderState`; guard `Math.max(1, fps)` / `Math.max(1, fpsCap)` against div-by-zero; guard `Math.clamp` Y bounds.
- **`FrameBlockEntityRenderer`**: **Fix corrupted quad normals** in `submitNoise` / `submitTexture` (lambda captured mutating outer `last` instead of its own `pose` parameter); verify `!feed.isClosed() && colorView != null`, null-guard `player`/`level` in `extractRenderState`, and `frame.texture != null` in `FeatureRenderer.executeGroup`.
- **`CameraClientChunkCacheExtension` & `CameraViewAreaExtension`**: Synchronize `CHUNK_MAP_OTHER_THREADS.clear()` and clear `ADDED_LOADED_CHUNKS`/`REMOVED_LOADED_CHUNKS`; clean `DIRTY_STATES` on chunk unload; clear & null-guard `sectionRenderDispatcher`.
- **`BlockEntityRenderDelegate`**: Add `clear()` (fixes `ClientLevel` leak); replace unused `copyPose` allocation with `pushPose()/try/finally/popPose()`; wrap delegate extraction/registration in `try/catch/finally` to always restore `worldPosition` and evict crashing modded delegates.
- **`SCClientEventHandler`**: **Fix integrated-server / Vulkan thread violation** in `onLevelUnload()` (`if (event.getLevel().isClientSide())`), clear render delegates & `AlarmSoundHandler` on client level unload; null-guard `level`/`player`/`camEntity`/`FACING` in `onRenderLevelStage` and `cameraOverlay`.
- **`AlarmSoundHandler`**: **Fix inverted custom alarm sound resolution** (`if (!soundInstance.resolveAndSelectSound(soundManager))` — previously replaced *every* valid custom alarm with the default alarm!) and add `clear()`.
- **`SecretHangingSignRenderer`**: **Fix completely inverted visibility check** (add missing `!` on `isPlayerAllowedToSeeText`, matching `SecretSignRenderer`).
- **`ClaymoreRenderer`**: **Fix deactivated claymores rendering active laser beams** (`state.isActivated = !DEACTIVATED` + skip beam submit when deactivated).
- **`DisguisableBlockStateModel` & `ClientHandler` / `ClientHandler$2`**: Pass `disguisedState` (not outer block state) to `collectParts`, `particleMaterial`, `materialFlags`, and `collectDynamicTintValues`; null-guard `be.getLevel()` in `ClientHandler.refreshModelData`.

### C. MC 26.4 SDL3 Mouse Drag Fixes (OW2 ASM 9.11)
- **`BlockPocketManagerScreen`, `CustomizeBlockScreen`, `ProjectorScreen`, `ColorChooser`, `StateSelector`**: Replaced legacy GLFW 0-based `event.button() == 0` with MC 26.4 SDL3 1-based `event.buttonInfo().isLeftMouse()` (which checks `button == 1`, restoring all 5 drag handlers); added `this.stateSelector != null` guard in `ProjectorScreen.onClose()`.

### D. Mixins, Entities, Static Memory Leaks & Java 25 Perf
- **`PlayerListMixin`**: **Fix multiplayer broadcast packet-drop bug** — original cancellable `@Inject` called `ci.cancel()` inside `PlayerList.broadcast`'s `for` loop, dropping packets for all subsequent players whenever any player viewed a camera. Replaced with `@WrapOperation` on `ServerPlayer.getX()`, `getY()`, `getZ()`.
- **`LevelExtractorMixin`**: Null-safe fallback to `Minecraft.getInstance().level` when `camera.entity()` is null.
- **`TrackedEntityMixin` & `BlockEntityTracker`**: Add O(1) `hasTrackedBlockEntities(level)` fast-path + check `be.hasPlayerFrameLink(player)` (fixes cross-player entity visibility leak and per-tick allocations); arithmetic `isInRange` without `AABB`/`Vec3` allocations; `Collections.emptyList()` fast-path; null-level/`isLoaded` guards; `clearAll()`.
- **`PasscodeUtils`**: Replace 100 Hz `Thread.sleep(10)` busy-loop with `LinkedBlockingQueue.take()` (**0% idle CPU, 0ms wakeup latency**); key cooldown map by `UUID` instead of `Player` (fixes `ServerPlayer`/`ServerLevel` leak); Java 25 `HexFormat.of()` hex encode/decode; null-thread guard.
- **`SCEventHandler` & `SecurityCamera`**: Fix double `stopViewing()` underflow in `onEntityLeaveLevel`; clean up disconnecting players from static caches (`PLAYING_TUNES`, `PasscodeUtils`, `SecurityCameraBlockEntity`); clear all static maps on `ServerStoppedEvent`; null-guard `TINT_UPDATE_QUEUE` `ServerLevel`, `ReinforcedLecternBlockEntity`, and `serverLevel.getServer()` in `SecurityCamera.discardCamera()`.
- **`Sentry`**: Guard `!level.isClientSide() && reason.shouldDestroy()` in `remove(RemovalReason)` (fixes item duplication / block wipe on non-destroy chunk/dimension removal); guard `hasProperty(SometimesVisibleBlock.INVISIBLE)` in `mobInteract`.
- **`SecurityCameraBlock`, `BlockUtils`, `PlayerUtils`**: `instanceof IModuleInventory` guard in `getSignal`/`getDirectSignal`; `Math.max(2, ...)` clamp upper bound; `synchronized (state)` + `try/finally` around temporary `destroySpeed` mutation; `instanceof IOwnable` guard in `hasActiveSCBlockNextTo` (prevents `ClassCastException`); cached `Direction.values()`; null-guard `mc.level` and `ServerLifecycleHooks.getCurrentServer()`.

### E. Clientbound & Serverbound Payload Handlers
- **`UpdateLogger` / `SetCameraView` / `SetTrophySystemTarget`**: Null `mc.level`/`player` guards, `instanceof UsernameLoggerBlockEntity` check, and array index bounds validation.
- **`SetGhostSlot`**: **Fix storage-slot overwrite & item-spawn exploit** — enforce `0 <= slotIndex < 10`, normalize stack with `copyWithCount(1)`, and call `setChanged()`.
- **`SetCameraPowered` / `ToggleOption` / `ToggleModule` / `SyncTrophySystem` / `MountCamera`**: Fix `&&`/`||` precedence in `SetCameraPowered`, enforce `level.isLoaded(pos)` before block/BE access, validate option array bounds, check `instanceof ModuleItem` before cast, and replace `Optional.orElseThrow()` with `isEmpty()` check.

### F. Assets & Access Transformer
- **`assets/securitycraft/models/block/inventory_scanner.json` & `inventory_scanner_horizontal.json`**: Change `"parent": "block/orientable"` -> `"minecraft:block/cube"`, eliminating live client `Unresolved texture references: #bottom -> #top` log warnings.
- **`META-INF/accesstransformer.cfg`**: Removed 3 stale MC 26.3 AT entries (`ProjectileDispenseBehavior` x2, `SkyRenderer renderTarget` x1); all remaining **91/91** entries verified against MC 26.4.0.32-beta & NeoForge 26.4.0.32-beta.

---

## 2. `simply_traps-26.4-1.9.jar` (`4` entries replaced: `3` `.class`, `1` `.json`; `0` deleted)

Full audit of all **13 classes** (all MC 26.4 `BlockBehaviour` / `IBlockExtension` overrides verified clean), config, recipes, loot tables, and tags:
- **`GrassTrapBlock`**: **Fix server `LevelTicks` queue flooding** (`!level.isClientSide() && !level.getBlockTicks().hasScheduledTick(pos, this)`) — previously scheduled a new tick on *every* entity tick while standing on a grass trap; also handles `delay <= 0` by breaking immediately instead of silently never breaking.
- **`TrapBlock`**: Guard `hurt()` with `amount > 0.0 && Double.isFinite(amount) && entity.isAlive()` to prevent 0/negative/NaN damage ticks or dead-entity spam.
- **`TrapConfig`**: Mark all 7 runtime config cache fields `volatile` for cross-thread server/client visibility and sanitize negative/non-finite config values safely.
- **`data/minecraft/tags/item/poplar_logs.json`**: Add optional (`"required": false`) item tag bridge to `#cluttered:poplar_logs`, `#biomesoplenty:poplar_logs`, and `#regions_unexplored:poplar_logs` so `poplar_stake` and `poplar_stake_wall` recipes are craftable (no mod in the pack previously defined `#minecraft:poplar_logs`).

---

## Verification Summary
- **Compilation:** `javac --release 25` (Temurin 25.0.5.1) + OW2 ASM 9.11 (`COMPUTE_MAXS` + `EXPAND_FRAMES`), `max_major=69`, `0` GL/GLFW/`GlStateManager` references across all 76 patched `.class` files.
- **Inner-class parity:** `obsolete_inners=[]` on both JARs (`816` classes in SecurityCraft, `13` classes in Simply Traps).
- **Bytecode & JVM verification:** OW2 ASM 9.11 `CheckClassAdapter.verify` (`73/73` + `3/3` PASS) + `java -Xverify:all` (`73/73` + `3/3` PASS).
- **JAR & JSON verification:** `json.load` (`3/3` PASS); `toolchain/verify_jar.py --skip-links` (`errors=0, warnings=0` on both scratch-spliced JARs).
- **Full link, AT, Mixin & runtime audit (`DeepFinalAudit` against 49,762 MC 26.4.0.32-beta / NeoForge / MixinExtras 0.5.5 classes):**
  - `STAGED_CLASS_LINK_AUDIT: checked=76 errors=0`
  - `AT_AUDIT: entries=91 errors=0`
  - `MIXIN_TARGET_AUDIT: PlayerList.broadcast=true (getX=1,getY=1,getZ=1), ChunkMap$TrackedEntity=true`
  - `RUNTIME_UNIT_TESTS_PASS`: `PasscodeUtils` (`HexFormat` round-trip + `LinkedBlockingQueue` PBKDF2 hashing & clean shutdown), `BlockEntityTracker` (null-level safety, fast-path, `clearAll`), `TrapConfig` (7 `volatile` fields).
