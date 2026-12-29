package com.oalgocraft.client.mixin;

import dev.ryanhcode.sable.Sable;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.renderer.extract.LevelExtractor;
import net.minecraft.core.BlockPos;
import net.minecraft.core.SectionPos;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Redraws changed blocks on Sable contraptions (Create Aeronautics ships and planes) when Sodium is installed.
 *
 * <p>Sable learns about changed blocks in {@code setSectionDirty(int, int, int, boolean)}. In the vanilla game the
 * three methods below end there, but Sodium overwrites them and tells its own renderer directly. Placed blocks stayed
 * invisible and changed blocks kept their old look until something else, like a light update, redrew the section.
 */
@Mixin(LevelExtractor.class)
public abstract class SableBlockUpdatesMixin {
    @Shadow
    private ClientLevel level;

    @Shadow
    private void setSectionDirty(int sectionX, int sectionY, int sectionZ, boolean playerChanged) {}

    @Inject(method = "setBlockDirty(Lnet/minecraft/core/BlockPos;Z)V", at = @At("HEAD"))
    private void oalgocraft$blockOnContraption(BlockPos pos, boolean playerChanged, CallbackInfo ci) {
        int x = pos.getX();
        int y = pos.getY();
        int z = pos.getZ();
        this.oalgocraft$blocksOnContraption(x, y, z, x, y, z, playerChanged);
    }

    @Inject(method = "setBlocksDirty(IIIIII)V", at = @At("HEAD"))
    private void oalgocraft$blocksOnContraption(int x0, int y0, int z0, int x1, int y1, int z1, CallbackInfo ci) {
        this.oalgocraft$blocksOnContraption(x0, y0, z0, x1, y1, z1, false);
    }

    @Inject(method = "setSectionDirtyWithNeighbors(III)V", at = @At("HEAD"))
    private void oalgocraft$sectionOnContraption(int x, int y, int z, CallbackInfo ci) {
        this.oalgocraft$sectionsOnContraption(x - 1, y - 1, z - 1, x + 1, y + 1, z + 1, false);
    }

    /** Includes the neighbours of the blocks, whose faces and shading can change too. */
    @Unique
    private void oalgocraft$blocksOnContraption(
            int x0, int y0, int z0, int x1, int y1, int z1, boolean playerChanged) {
        this.oalgocraft$sectionsOnContraption(
                SectionPos.blockToSectionCoord(x0 - 1),
                SectionPos.blockToSectionCoord(y0 - 1),
                SectionPos.blockToSectionCoord(z0 - 1),
                SectionPos.blockToSectionCoord(x1 + 1),
                SectionPos.blockToSectionCoord(y1 + 1),
                SectionPos.blockToSectionCoord(z1 + 1),
                playerChanged);
    }

    @Unique
    private void oalgocraft$sectionsOnContraption(
            int x0, int y0, int z0, int x1, int y1, int z1, boolean playerChanged) {
        // Each contraption has its own far away area of chunks, so the world never shares a range with one.
        if (this.level == null
                || (Sable.HELPER.getContaining(this.level, x0, z0) == null
                        && Sable.HELPER.getContaining(this.level, x1, z1) == null)) {
            return;
        }
        for (int z = z0; z <= z1; z++) {
            for (int x = x0; x <= x1; x++) {
                for (int y = y0; y <= y1; y++) {
                    this.setSectionDirty(x, y, z, playerChanged);
                }
            }
        }
    }
}
