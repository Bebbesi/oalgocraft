package com.latexcraft.client.fbx;

import com.latexcraft.LatexCraft;
import com.latexcraft.ModIds;
import java.io.IOException;
import java.io.InputStream;
import java.util.Optional;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicInteger;
import net.minecraft.client.Minecraft;
import net.minecraft.resources.Identifier;
import net.minecraft.server.packs.resources.Resource;
import net.minecraft.server.packs.resources.ResourceManager;
import net.minecraft.server.packs.resources.ResourceManagerReloadListener;
import net.neoforged.neoforge.client.event.AddClientReloadListenersEvent;
import org.jetbrains.annotations.Nullable;

/**
 * Lazy off-thread FBX wearable asset loader, baker, GPU texture registrar, and resource-reload
 * manager.
 *
 * <p>When {@code fbxskins} is absent, this manager stays completely dormant with zero errors.
 * When {@code fbxskins} is installed, each of the 7 {@link FbxWearableSlot} FBX files is loaded
 * from {@link ResourceManager} and baked lazily off-thread via {@code SkinBaker.bake(...)} on first
 * use, promoted to GPU textures (with Iris LabPBR normal &amp; specular binding) on the client
 * render thread, and cleanly released/invalidated on F3+T resource reloads.
 */
public final class FbxWearableManager implements ResourceManagerReloadListener {
    public static final Identifier RELOAD_LISTENER_ID = ModIds.id("fbx_wearables");

    private static final FbxWearableManager INSTANCE = new FbxWearableManager();

    private static final ExecutorService BAKER_POOL = Executors.newFixedThreadPool(
            2,
            runnable -> {
                Thread t = new Thread(runnable, "LatexCraft-FbxBaker");
                t.setDaemon(true);
                t.setPriority(Thread.NORM_PRIORITY - 1);
                return t;
            }
    );

    /** Composite cache key pairing an {@link FbxAvatarProfile} with an {@link FbxWearableSlot}. */
    public record AssetKey(FbxAvatarProfile profile, FbxWearableSlot slot) {}

    private final ConcurrentHashMap<AssetKey, FbxWearableAsset> readyAssets = new ConcurrentHashMap<>();
    private final ConcurrentHashMap<AssetKey, PendingAsset> pendingAssets = new ConcurrentHashMap<>();
    private final ConcurrentHashMap<AssetKey, Integer> inFlightOrFailedGen = new ConcurrentHashMap<>();
    private final Set<AssetKey> missingKeys = ConcurrentHashMap.newKeySet();
    private final AtomicInteger reloadGeneration = new AtomicInteger(1);

    private volatile @Nullable ResourceManager resourceManager;

    private record PendingAsset(
            FbxWearableAsset bakedAsset,
            @Nullable byte[] basePng,
            @Nullable byte[] normalPng,
            @Nullable byte[] specularPng,
            int generation
    ) {}

    private FbxWearableManager() {}

    public static FbxWearableManager getInstance() {
        return INSTANCE;
    }

    /** Mod-bus event hook for {@link AddClientReloadListenersEvent}. */
    public static void onAddReloadListeners(AddClientReloadListenersEvent event) {
        event.addListener(RELOAD_LISTENER_ID, INSTANCE);
    }

    @Override
    public void onResourceManagerReload(ResourceManager manager) {
        this.resourceManager = manager;
        invalidateAndReleaseAll("resource reload");
    }

    /**
     * Forces an immediate invalidation and lazy re-bake of all 13 FBX wearable assets (usable from
     * {@code /latexcraft fbx reload}).
     */
    public void reloadAssets() {
        Minecraft mc = Minecraft.getInstance();
        if (mc != null) {
            this.resourceManager = mc.getResourceManager();
        }
        invalidateAndReleaseAll("manual reload");
    }

    /**
     * Returns the ready GPU-registered {@link FbxWearableAsset} for {@code slot} using
     * {@link FbxAvatarProfile#DEFAULT}, or {@code null} while baking off-thread.
     */
    public @Nullable FbxWearableAsset getOrRequest(FbxWearableSlot slot) {
        return getOrRequest(FbxAvatarProfile.DEFAULT, slot);
    }

    /**
     * Returns the ready GPU-registered {@link FbxWearableAsset} for {@code (profile, slot)},
     * automatically falling back to {@link FbxAvatarProfile#DEFAULT} if a non-default profile's
     * FBX resource is absent or fails to bake, or {@code null} while baking off-thread (or when
     * {@code fbxskins} is not installed).
     *
     * <p>Must be called from the client render thread. Promotes any finished off-thread bake into a
     * GPU texture immediately, or schedules an async bake on first request.
     */
    public @Nullable FbxWearableAsset getOrRequest(@Nullable FbxAvatarProfile profile, FbxWearableSlot slot) {
        if (!FbxSkinsBridge.isAvailable() || slot == null) {
            return null;
        }
        FbxAvatarProfile effectiveProfile = profile != null ? profile : FbxAvatarProfile.DEFAULT;
        AssetKey key = new AssetKey(effectiveProfile, slot);
        FbxWearableAsset ready = readyAssets.get(key);
        if (ready != null) {
            return ready;
        }

        if (!effectiveProfile.isDefault() && missingKeys.contains(key)) {
            return getOrRequest(FbxAvatarProfile.DEFAULT, slot);
        }

        int gen = reloadGeneration.get();
        PendingAsset pending = pendingAssets.remove(key);
        if (pending != null && pending.generation() == gen) {
            FbxWearableAsset promoted = promoteOnRenderThread(effectiveProfile, slot, pending);
            if (promoted != null) {
                readyAssets.put(key, promoted);
                return promoted;
            }
        }

        // Schedule lazy off-thread bake once per generation
        Integer prev = inFlightOrFailedGen.putIfAbsent(key, gen);
        if (prev == null || prev != gen) {
            if (prev != null && !inFlightOrFailedGen.replace(key, prev, gen)) {
                return null;
            }
            scheduleBake(key, gen);
        }
        return null;
    }

    /** Returns {@code true} iff {@code slot} already has a GPU-promoted, ready asset (default profile). */
    public boolean isAssetReady(FbxWearableSlot slot) {
        return isAssetReady(FbxAvatarProfile.DEFAULT, slot);
    }

    /** Returns {@code true} iff {@code (profile, slot)} (or its {@code DEFAULT} fallback) is GPU-ready. */
    public boolean isAssetReady(@Nullable FbxAvatarProfile profile, FbxWearableSlot slot) {
        if (slot == null) {
            return false;
        }
        FbxAvatarProfile p = profile != null ? profile : FbxAvatarProfile.DEFAULT;
        AssetKey key = new AssetKey(p, slot);
        if (readyAssets.containsKey(key)) {
            return true;
        }
        return !p.isDefault()
                && missingKeys.contains(key)
                && readyAssets.containsKey(new AssetKey(FbxAvatarProfile.DEFAULT, slot));
    }

    /** Returns {@code true} iff {@code slot}'s FBX resource was absent or failed to bake this generation. */
    public boolean isAssetMissing(FbxWearableSlot slot) {
        return isAssetMissing(FbxAvatarProfile.DEFAULT, slot);
    }

    /**
     * Returns {@code true} iff {@code (profile, slot)} AND its {@link FbxAvatarProfile#DEFAULT}
     * fallback are both missing this generation.
     */
    public boolean isAssetMissing(@Nullable FbxAvatarProfile profile, FbxWearableSlot slot) {
        if (slot == null) {
            return true;
        }
        FbxAvatarProfile p = profile != null ? profile : FbxAvatarProfile.DEFAULT;
        AssetKey key = new AssetKey(p, slot);
        if (!missingKeys.contains(key)) {
            return false;
        }
        return p.isDefault() || missingKeys.contains(new AssetKey(FbxAvatarProfile.DEFAULT, slot));
    }

    /** Returns the currently loaded asset without triggering a bake, or {@code null}. */
    public @Nullable FbxWearableAsset peekReady(FbxWearableSlot slot) {
        return peekReady(FbxAvatarProfile.DEFAULT, slot);
    }

    /** Returns the currently loaded asset for {@code (profile, slot)} (with default fallback), or {@code null}. */
    public @Nullable FbxWearableAsset peekReady(@Nullable FbxAvatarProfile profile, FbxWearableSlot slot) {
        if (slot == null) {
            return null;
        }
        FbxAvatarProfile p = profile != null ? profile : FbxAvatarProfile.DEFAULT;
        AssetKey key = new AssetKey(p, slot);
        FbxWearableAsset asset = readyAssets.get(key);
        if (asset != null) {
            return asset;
        }
        if (!p.isDefault() && missingKeys.contains(key)) {
            return readyAssets.get(new AssetKey(FbxAvatarProfile.DEFAULT, slot));
        }
        return null;
    }

    /**
     * Pure-Java fallback lookup helper verifying profile-to-{@link FbxAvatarProfile#DEFAULT}
     * resolution over an arbitrary map (directly unit-testable without Minecraft).
     */
    public static @Nullable <T> T resolveWithDefaultFallback(
            java.util.Map<AssetKey, T> map,
            @Nullable FbxAvatarProfile profile,
            FbxWearableSlot slot
    ) {
        if (map == null || slot == null) {
            return null;
        }
        FbxAvatarProfile p = profile != null ? profile : FbxAvatarProfile.DEFAULT;
        T exact = map.get(new AssetKey(p, slot));
        if (exact != null || p.isDefault()) {
            return exact;
        }
        return map.get(new AssetKey(FbxAvatarProfile.DEFAULT, slot));
    }

    /**
     * Builds a concise multi-slot status summary string for diagnostics and {@code /latexcraft fbx info}.
     */
    public String getStatsSummary() {
        if (!FbxSkinsBridge.isAvailable()) {
            return "fbxskins not installed (using vanilla fallback overlays)";
        }
        FbxWearableSlot[] allSlots = FbxWearableSlot.values();
        int total = allSlots.length;
        StringBuilder sb = new StringBuilder();
        int loaded = 0;
        for (FbxAvatarProfile profile : FbxAvatarProfile.all()) {
            for (FbxWearableSlot slot : allSlots) {
                FbxWearableAsset asset = readyAssets.get(new AssetKey(profile, slot));
                if (asset != null) {
                    if (loaded > 0) {
                        sb.append(", ");
                    }
                    if (!profile.isDefault()) {
                        sb.append(profile.id()).append('/');
                    }
                    sb.append(slot.pieceName())
                            .append("[v=").append(asset.vertexCount())
                            .append(",q=").append(asset.quadCount())
                            .append(",p=").append(asset.partCount())
                            .append(",b=").append(asset.boneCount())
                            .append(",r=").append(asset.mappedRoleCount())
                            .append("]");
                    loaded++;
                }
            }
        }
        int missing = missingKeys.size();
        String missingNote = missing > 0 ? " (" + missing + " missing/fallback)" : "";
        if (loaded == 0) {
            return "fbxskins active; 0/" + total + " wearables baked yet (lazy-loaded on equip)" + missingNote;
        }
        return "fbxskins active; " + loaded + " baked asset(s)" + missingNote + ": " + sb;
    }

    private void invalidateAndReleaseAll(String reason) {
        int newGen = reloadGeneration.incrementAndGet();
        pendingAssets.clear();
        inFlightOrFailedGen.clear();
        missingKeys.clear();
        if (!readyAssets.isEmpty()) {
            for (FbxWearableAsset asset : readyAssets.values()) {
                asset.releaseGpuResources();
            }
            readyAssets.clear();
        }
        FbxAvatarProfileDetector.clearCache();
        FbxSkinsBridge.clearRuntimeCaches();
        GasMaskHudOverlay.invalidateResourceCache();
        if (FbxSkinsBridge.isAvailable()) {
            LatexCraft.LOGGER.info("LatexCraft FBX wearable cache reset ({}, gen={})", reason, newGen);
        }
    }

    private void scheduleBake(AssetKey key, int gen) {
        ResourceManager rm = this.resourceManager;
        if (rm == null) {
            Minecraft mc = Minecraft.getInstance();
            if (mc != null) {
                rm = mc.getResourceManager();
                this.resourceManager = rm;
            }
        }
        if (rm == null) {
            inFlightOrFailedGen.remove(key, gen);
            return;
        }
        final ResourceManager manager = rm;
        final FbxAvatarProfile profile = key.profile();
        final FbxWearableSlot slot = key.slot();
        BAKER_POOL.execute(() -> {
            if (reloadGeneration.get() != gen) {
                return;
            }
            long startNs = System.nanoTime();
            try {
                Identifier modelPath = slot.modelPath(profile);
                byte[] fbxBytes = readResourceBytes(manager, modelPath);
                if (fbxBytes == null || fbxBytes.length == 0) {
                    missingKeys.add(key);
                    LatexCraft.LOGGER.warn(
                            "FBX wearable resource '{}' (profile={}) not present (falling back cleanly to {})",
                            modelPath,
                            profile.id(),
                            profile.isDefault() ? "vanilla layer" : "default profile"
                    );
                    return;
                }
                byte[] basePng = readResourceBytes(manager, slot.baseTexturePath(profile));
                byte[] normalPng = readResourceBytes(manager, slot.normalTexturePath(profile));
                byte[] specularPng = readResourceBytes(manager, slot.specularTexturePath(profile));

                FbxWearableAsset baked = FbxSkinsBridge.bakeWearable(
                        profile, slot, fbxBytes, basePng, normalPng, specularPng
                );
                if (baked == null) {
                    missingKeys.add(key);
                    return;
                }
                if (reloadGeneration.get() != gen) {
                    return;
                }
                missingKeys.remove(key);
                pendingAssets.put(key, new PendingAsset(baked, basePng, normalPng, specularPng, gen));
                long elapsedMs = (System.nanoTime() - startNs) / 1_000_000L;
                LatexCraft.LOGGER.info(
                        "Baked FBX wearable '{}' (profile={}): verts={}, quads={}, parts={}, bones={}, roles={}, pbr={} ({} ms)",
                        slot.pieceName(),
                        profile.id(),
                        baked.vertexCount(),
                        baked.quadCount(),
                        baked.partCount(),
                        baked.boneCount(),
                        baked.mappedRoleCount(),
                        baked.hasPbrMaps(),
                        elapsedMs
                );
            } catch (Throwable t) {
                missingKeys.add(key);
                LatexCraft.LOGGER.error(
                        "Error baking FBX wearable '{}' (profile={}): {}",
                        slot.pieceName(),
                        profile.id(),
                        t.toString()
                );
            }
        });
    }

    private @Nullable FbxWearableAsset promoteOnRenderThread(
            FbxAvatarProfile profile,
            FbxWearableSlot slot,
            PendingAsset pending
    ) {
        FbxWearableAsset raw = pending.bakedAsset();
        Identifier activeTexId = FbxSkinsBridge.registerWearableTexture(
                profile,
                slot,
                pending.basePng(),
                pending.normalPng(),
                pending.specularPng()
        );
        return raw.withActiveTextureId(activeTexId);
    }

    private static @Nullable byte[] readResourceBytes(ResourceManager manager, Identifier id) {
        Optional<Resource> opt = manager.getResource(id);
        if (opt.isEmpty()) {
            return null;
        }
        try (InputStream in = opt.get().open()) {
            return in.readAllBytes();
        } catch (IOException e) {
            LatexCraft.LOGGER.warn("Failed to read resource '{}': {}", id, e.getMessage());
            return null;
        }
    }
}
