package com.oalgocraft.core.mixin;

import it.unimi.dsi.fastutil.longs.LongOpenHashSet;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.chunk.storage.RegionFile;
import net.minecraft.world.level.chunk.storage.RegionFileStorage;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Bounded negative-existence cache for missing {@code .mca} region files in {@link RegionFileStorage}.
 *
 * <p>Vanilla {@code regionCache} evicts {@code Optional.empty()} entries after 256 entries, causing
 * {@code Files.isRegularFile} to repeatedly throw internal {@code WindowsException} (~192/s in IO-Worker)
 * when scanning unexplored regions across 36 dimensions. Caching missing region keys up to 16,384
 * entries (and invalidating on any {@code createIfMissing == true} write or {@code close()}) eliminates
 * redundant NTFS stat syscalls with zero correctness risk.
 *
 * <p>Kill-switch: {@code -Doalgocraft.io.missingRegionCache=false}
 */
@Mixin(RegionFileStorage.class)
public abstract class RegionFileStorageMixin {
    @Unique
    private static final boolean OALGO_ENABLED =
            !"false".equalsIgnoreCase(System.getProperty("oalgocraft.io.missingRegionCache", "true"));

    @Unique
    private static final int OALGO_MAX_MISSING = 16_384;

    @Unique
    private final LongOpenHashSet oalgo$missingRegions = new LongOpenHashSet();

    @Unique
    private volatile boolean oalgo$hasMissing;

    @Inject(method = "getRegionFile", at = @At("HEAD"), cancellable = true)
    private void oalgo$checkMissingRegion(ChunkPos pos, boolean createIfMissing, CallbackInfoReturnable<RegionFile> cir) {
        if (!OALGO_ENABLED || (!createIfMissing && !this.oalgo$hasMissing)) {
            return;
        }
        long key = ChunkPos.pack(pos.getRegionX(), pos.getRegionZ());
        synchronized (this.oalgo$missingRegions) {
            if (!createIfMissing) {
                if (this.oalgo$missingRegions.contains(key)) {
                    cir.setReturnValue(null);
                }
            } else if (this.oalgo$missingRegions.remove(key) && this.oalgo$missingRegions.isEmpty()) {
                this.oalgo$hasMissing = false;
            }
        }
    }

    @Inject(method = "getRegionFile", at = @At("RETURN"))
    private void oalgo$recordMissingRegion(ChunkPos pos, boolean createIfMissing, CallbackInfoReturnable<RegionFile> cir) {
        if (!OALGO_ENABLED || createIfMissing || cir.getReturnValue() != null) {
            return;
        }
        long key = ChunkPos.pack(pos.getRegionX(), pos.getRegionZ());
        synchronized (this.oalgo$missingRegions) {
            if (this.oalgo$missingRegions.size() < OALGO_MAX_MISSING) {
                this.oalgo$missingRegions.add(key);
                this.oalgo$hasMissing = true;
            }
        }
    }

    @Inject(method = "close", at = @At("HEAD"))
    private void oalgo$clearMissingRegions(CallbackInfo ci) {
        synchronized (this.oalgo$missingRegions) {
            this.oalgo$missingRegions.clear();
            this.oalgo$hasMissing = false;
        }
    }
}
