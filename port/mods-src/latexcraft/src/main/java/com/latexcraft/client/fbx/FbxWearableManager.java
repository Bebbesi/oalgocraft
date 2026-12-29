package com.latexcraft.client.fbx;

import com.latexcraft.LatexCraft;
import com.latexcraft.ModIds;
import java.io.IOException;
import java.io.InputStream;
import java.util.EnumMap;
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

    private final EnumMap<FbxWearableSlot, FbxWearableAsset> readyAssets = new EnumMap<>(FbxWearableSlot.class);
    private final ConcurrentHashMap<FbxWearableSlot, PendingAsset> pendingAssets = new ConcurrentHashMap<>();
    private final ConcurrentHashMap<FbxWearableSlot, Integer> inFlightOrFailedGen = new ConcurrentHashMap<>();
    private final Set<FbxWearableSlot> missingSlots = ConcurrentHashMap.newKeySet();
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
     * Returns the ready GPU-registered {@link FbxWearableAsset} for {@code slot}, or {@code null}
     * while baking off-thread (or when {@code fbxskins} is not installed).
     *
     * <p>Must be called from the client render thread. Promotes any finished off-thread bake into a
     * GPU texture immediately, or schedules an async bake on first request.
     */
    public @Nullable FbxWearableAsset getOrRequest(FbxWearableSlot slot) {
        if (!FbxSkinsBridge.isAvailable()) {
            return null;
        }
        FbxWearableAsset ready = readyAssets.get(slot);
        if (ready != null) {
            return ready;
        }

        int gen = reloadGeneration.get();
        PendingAsset pending = pendingAssets.remove(slot);
        if (pending != null && pending.generation() == gen) {
            FbxWearableAsset promoted = promoteOnRenderThread(slot, pending);
            if (promoted != null) {
                readyAssets.put(slot, promoted);
                return promoted;
            }
        }

        // Schedule lazy off-thread bake once per generation
        Integer prev = inFlightOrFailedGen.putIfAbsent(slot, gen);
        if (prev == null || prev != gen) {
            if (prev != null && !inFlightOrFailedGen.replace(slot, prev, gen)) {
                return null;
            }
            scheduleBake(slot, gen);
        }
        return null;
    }

    /** Returns {@code true} iff {@code slot} already has a baked, ready asset. */
    public boolean isAssetReady(FbxWearableSlot slot) {
        return readyAssets.containsKey(slot) || pendingAssets.containsKey(slot);
    }

    /** Returns {@code true} iff {@code slot}'s FBX resource was absent or failed to bake this generation. */
    public boolean isAssetMissing(FbxWearableSlot slot) {
        return missingSlots.contains(slot);
    }

    /** Returns the currently loaded asset without triggering a bake, or {@code null}. */
    public @Nullable FbxWearableAsset peekReady(FbxWearableSlot slot) {
        return readyAssets.get(slot);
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
        for (FbxWearableSlot slot : allSlots) {
            FbxWearableAsset asset = readyAssets.get(slot);
            if (asset != null) {
                if (loaded > 0) {
                    sb.append(", ");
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
        int missing = missingSlots.size();
        String missingNote = missing > 0 ? " (" + missing + " missing/vanilla fallback)" : "";
        if (loaded == 0) {
            return "fbxskins active; 0/" + total + " wearables baked yet (lazy-loaded on equip)" + missingNote;
        }
        return "fbxskins active; " + loaded + "/" + total + " wearables baked" + missingNote + ": " + sb;
    }

    private void invalidateAndReleaseAll(String reason) {
        int newGen = reloadGeneration.incrementAndGet();
        pendingAssets.clear();
        inFlightOrFailedGen.clear();
        missingSlots.clear();
        if (!readyAssets.isEmpty()) {
            for (FbxWearableAsset asset : readyAssets.values()) {
                asset.releaseGpuResources();
            }
            readyAssets.clear();
        }
        FbxSkinsBridge.clearRuntimeCaches();
        GasMaskHudOverlay.invalidateResourceCache();
        if (FbxSkinsBridge.isAvailable()) {
            LatexCraft.LOGGER.info("LatexCraft FBX wearable cache reset ({}, gen={})", reason, newGen);
        }
    }

    private void scheduleBake(FbxWearableSlot slot, int gen) {
        ResourceManager rm = this.resourceManager;
        if (rm == null) {
            Minecraft mc = Minecraft.getInstance();
            if (mc != null) {
                rm = mc.getResourceManager();
                this.resourceManager = rm;
            }
        }
        if (rm == null) {
            return;
        }
        final ResourceManager manager = rm;
        BAKER_POOL.execute(() -> {
            if (reloadGeneration.get() != gen) {
                return;
            }
            long startNs = System.nanoTime();
            try {
                byte[] fbxBytes = readResourceBytes(manager, slot.modelPath());
                if (fbxBytes == null || fbxBytes.length == 0) {
                    missingSlots.add(slot);
                    LatexCraft.LOGGER.warn(
                            "FBX wearable resource '{}' not present (falling back cleanly to vanilla layer)",
                            slot.modelPath()
                    );
                    return;
                }
                byte[] basePng = readResourceBytes(manager, slot.baseTexturePath());
                byte[] normalPng = readResourceBytes(manager, slot.normalTexturePath());
                byte[] specularPng = readResourceBytes(manager, slot.specularTexturePath());

                FbxWearableAsset baked = FbxSkinsBridge.bakeWearable(slot, fbxBytes, basePng, normalPng, specularPng);
                if (baked == null) {
                    missingSlots.add(slot);
                    return;
                }
                if (reloadGeneration.get() != gen) {
                    return;
                }
                missingSlots.remove(slot);
                pendingAssets.put(slot, new PendingAsset(baked, basePng, normalPng, specularPng, gen));
                long elapsedMs = (System.nanoTime() - startNs) / 1_000_000L;
                LatexCraft.LOGGER.info(
                        "Baked FBX wearable '{}': verts={}, quads={}, parts={}, bones={}, roles={}, pbr={} ({} ms)",
                        slot.pieceName(),
                        baked.vertexCount(),
                        baked.quadCount(),
                        baked.partCount(),
                        baked.boneCount(),
                        baked.mappedRoleCount(),
                        baked.hasPbrMaps(),
                        elapsedMs
                );
            } catch (Throwable t) {
                missingSlots.add(slot);
                LatexCraft.LOGGER.error("Error baking FBX wearable '{}': {}", slot.pieceName(), t.toString());
            }
        });
    }

    private @Nullable FbxWearableAsset promoteOnRenderThread(FbxWearableSlot slot, PendingAsset pending) {
        FbxWearableAsset raw = pending.bakedAsset();
        Identifier activeTexId = FbxSkinsBridge.registerWearableTexture(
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
