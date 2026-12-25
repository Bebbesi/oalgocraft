package com.oalgocraft.core.mixin;

import net.minecraft.world.level.chunk.PalettedContainer;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.ModifyArg;

import java.util.concurrent.atomic.AtomicBoolean;

/**
 * Saving a chunk section packs its block states into a fresh, compact palette. Both Lithium's {@code @Overwrite} of
 * {@code PalettedContainer.pack} (lithium 0.15.4, {@code mixin.chunk.serialization}) and vanilla's own {@code pack}
 * size that temporary palette from the live storage's bit width: {@code new LithiumHashPalette(registry,
 * storage.getBits(), ...)} / {@code new HashMapPalette(registry, storage.getBits(), ...)}, and both constructors
 * allocate {@code 1 << bits} slots up front. With ~1.93M block states in the pack a section that uses the global
 * palette has 21 bits, so every such save allocated ~42 MB of humongous arrays; flying over the block test grid
 * ran an 8 GB server out of memory during chunk unload/save.
 * <p>
 * A section has 16x16x16 = 4096 slots, so the packed palette can never hold more than 4096 = 2^12 distinct values.
 * Capping the constructor's bits at 12 keeps every id below {@code 1 << 12}, so the resize callback is never reached,
 * and ids are still assigned 0, 1, 2... in first-seen order: the palette list and the packed data written to disk are
 * exactly the same as before. Only the constructor argument changes; {@code storage.getBits()} itself is untouched
 * (Lithium compares it later to decide whether it can copy the raw array). Biome containers (64 slots) never reach
 * 12 bits and are unaffected.
 * <p>
 * Priority 1500 so this is applied after Lithium's overwrite (default 1000); merged methods without {@code @Final}
 * are valid injection targets. {@code require = 0} on both handlers: only one of the two constructor calls exists,
 * depending on whether Lithium's serialization mixin is active. Logs once at INFO the first time it caps a value.
 */
@Mixin(value = PalettedContainer.class, priority = 1500)
public abstract class PalettedContainerPackCapMixin {
    @Unique
    private static final int OALGOCRAFT$MAX_PACK_BITS = 12;
    @Unique
    private static final Logger OALGOCRAFT$LOG = LoggerFactory.getLogger("oalgocraft-core");
    @Unique
    private static final AtomicBoolean OALGOCRAFT$LOGGED = new AtomicBoolean();

    @ModifyArg(method = "pack(Lnet/minecraft/world/level/chunk/Strategy;)Lnet/minecraft/world/level/chunk/PalettedContainerRO$PackedData;",
            at = @At(value = "INVOKE",
                    target = "Lnet/caffeinemc/mods/lithium/common/world/chunk/LithiumHashPalette;<init>(I)V"),
            index = 0, require = 0)
    private int oalgocraft$capLithiumPackBits(int bits) {
        return oalgocraft$cap(bits, "Lithium");
    }

    @ModifyArg(method = "pack(Lnet/minecraft/world/level/chunk/Strategy;)Lnet/minecraft/world/level/chunk/PalettedContainerRO$PackedData;",
            at = @At(value = "INVOKE",
                    target = "Lnet/minecraft/world/level/chunk/HashMapPalette;<init>(I)V"),
            index = 0, require = 0)
    private int oalgocraft$capVanillaPackBits(int bits) {
        return oalgocraft$cap(bits, "vanilla");
    }

    @Unique
    private static int oalgocraft$cap(int bits, String path) {
        if (bits <= OALGOCRAFT$MAX_PACK_BITS) return bits;
        if (OALGOCRAFT$LOGGED.compareAndSet(false, true)) {
            OALGOCRAFT$LOG.info("Palette pack cap active ({} PalettedContainer.pack): temporary palette bits {} -> {}"
                    + " (logged once)", path, bits, OALGOCRAFT$MAX_PACK_BITS);
        }
        return OALGOCRAFT$MAX_PACK_BITS;
    }
}
