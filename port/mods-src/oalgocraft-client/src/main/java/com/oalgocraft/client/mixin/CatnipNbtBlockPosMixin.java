package com.oalgocraft.client.mixin;

import com.oalgocraft.client.render.CatnipBlockPosHelper;
import net.minecraft.core.BlockPos;
import net.minecraft.nbt.CompoundTag;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Avoids spurious {@code Failed to read field (Pos={X:...,Y:...,Z:...}): Not a list} error log
 * spam when Create's Ponder schematics store legacy compound {@code BlockPos} tags.
 *
 * <p>{@code NBTHelper.readBlockPos} already falls back to reading {@code X/Y/Z} from a compound
 * tag when {@code tag.read(key, BlockPos.CODEC)} returns empty, but calling {@code CompoundTag.read}
 * first unconditionally emits a vanilla {@code LOGGER.error}. Handling legacy {@link CompoundTag}
 * values at method head preserves identical {@link BlockPos} results for both modern int-array
 * tags and legacy compound tags with zero error spam.
 */
@Pseudo
@Mixin(targets = "net.createmod.catnip.api.nbt.NBTHelper", remap = false)
public abstract class CatnipNbtBlockPosMixin {
    @Inject(
            method = "readBlockPos(Lnet/minecraft/nbt/CompoundTag;Ljava/lang/String;)Lnet/minecraft/core/BlockPos;",
            at = @At("HEAD"),
            cancellable = true,
            remap = false,
            require = 0)
    private static void oalgocraft$readLegacyCompoundBlockPos(
            CompoundTag tag, String key, CallbackInfoReturnable<BlockPos> cir) {
        BlockPos legacy = CatnipBlockPosHelper.tryReadLegacyCompoundPos(tag, key);
        if (legacy != null) {
            cir.setReturnValue(legacy);
        }
    }
}
