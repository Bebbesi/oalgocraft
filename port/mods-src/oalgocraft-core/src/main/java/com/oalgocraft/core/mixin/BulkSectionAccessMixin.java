package com.oalgocraft.core.mixin;

import net.minecraft.world.level.LevelAccessor;
import net.minecraft.world.level.chunk.BulkSectionAccess;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.Redirect;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Caches {@code minSectionY} and {@code sectionsCount} per {@link BulkSectionAccess} instance
 * so {@code getSection(BlockPos)} avoids repeated virtual {@code LevelAccessor.getSectionIndex}
 * and {@code getSectionsCount} calls on every block of ore veins and carvers.
 */
@Mixin(BulkSectionAccess.class)
public abstract class BulkSectionAccessMixin {
    @Unique
    private int oalgo$minSectionY;

    @Unique
    private int oalgo$sectionsCount;

    @Inject(method = "<init>", at = @At("RETURN"))
    private void oalgo$cacheHeightBounds(LevelAccessor level, CallbackInfo ci) {
        this.oalgo$minSectionY = level.getMinSectionY();
        this.oalgo$sectionsCount = level.getSectionsCount();
    }

    @Redirect(
            method = "getSection",
            at = @At(value = "INVOKE", target = "Lnet/minecraft/world/level/LevelAccessor;getSectionIndex(I)I"),
            require = 0
    )
    private int oalgo$fastSectionIndex(LevelAccessor level, int y) {
        return (y >> 4) - this.oalgo$minSectionY;
    }

    @Redirect(
            method = "getSection",
            at = @At(value = "INVOKE", target = "Lnet/minecraft/world/level/LevelAccessor;getSectionsCount()I"),
            require = 0
    )
    private int oalgo$fastSectionsCount(LevelAccessor level) {
        return this.oalgo$sectionsCount;
    }
}
