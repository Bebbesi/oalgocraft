## First-party crash prevention (`hs_err` NativeImage UAF) & memory leak fixes

- **P0 `NativeImage` use-after-free crash prevention & diagnostics (`oalgocraft-client`):**
  - Added `NativeImageClosedGuardMixin` to guard unallocated (`pixels == 0L`) native reads and writes (`getLuminanceOrAlpha`, `getPixelBytes`, `copyFromFont`, `writeToChannel`, and `resizeSubRectTo`) against `EXCEPTION_ACCESS_VIOLATION` crashes.
  - Added plugin-gated `@Pseudo` `MoreCullingSpriteGuardMixin` and `MoreCullingTextureAtlasSpriteGuardMixin` to recover closed sprites during live resource reloads via live-atlas retry -> O(1) `SpriteContents.transparency()` fallback -> conservative `true`.
  - Raised `DeferredSpriteCloseHelper` retention bounds (`MAX_PENDING_BATCHES` `32 -> 128`, `DEFAULT_GRACE_TICKS` `60 -> 120`) to prevent mid-reload eviction across back-to-back reloads without losing native RAM savings.
  - Added `BufferBuilderMissingElementsMixin` to fix the vanilla MC 26.4 `BufferBuilder.lambda$endLastVertex$0` bitmask (`elementsToFill & (1 << i)`) so missing vertex element diagnostics report `UV1`/`UV2`/`UV3`/`Normal`/`LineWidth` accurately.
- **Client disconnect & level-unload retention safety net (`oalgocraft-client`):**
  - Added `StaleClientReferences` hooked on `ClientPlayerNetworkEvent.LoggingOut` and client-side `LevelEvent.Unload` to release 15 verified mod static client/level/entity/screen/block-entity references (`Reference`/`WeakReference`-safe, pure Java with zero GL/GLFW calls, preserving Wave 6 Veil `FreeNativeResourcesEvent` handling).
- **Server, core, `latexcraft`, and `oalgomind` memory leak fixes (`oalgocraft-core`, `latexcraft`, `oalgomind`, `config/modernfix-mixins.properties`):**
  - Expanded `StaleServerReferences` with 10 verified server/level/entity retention targets (JEGN, Neruina, PneumaticCraft, Simulated, Create Diesel Generators, Iron's Spellbooks, NTGL), `Reference`/`AtomicReference`-safe clearing, and dedicated-server + singleplayer `LevelEvent.Unload` pruning.
  - Closed `EncoderCacheRegistry` lifecycle gaps via `MinecraftEncoderCacheMixin` (`clearClientLevel`/`disconnect`) and `ReloadableServerResourcesEncoderCacheMixin` (`loadResources` completion).
  - Hardened `ProtoChunkReleaseHelper` and `ChunkMapProtoReleaseMixin` with a concentric radius-8 neighbor dependency guard and 200-tick idle threshold (kept opt-in `false` by default pending soak validation).
  - Wired `latexcraft` (`FbxClientHooks`, `FbxRetargeter`, `FbxSkinsRuntime`) to clear FBX runtime caches and immediately clear + remove the thread-local `WORKSPACE` `FastPlanCache` on client disconnect and client level unload.
  - Registered `ServerStoppedEvent` cleanup in `oalgomind` (`OalgoMindMod`) to clear all server-scoped companion AI, navigation, combat, task queue, chat, TaCZ bridge, crafting lock, and POV frame bus state maps.
  - Updated stale Refined Storage and `EncoderCache` comments in `config/modernfix-mixins.properties`.
