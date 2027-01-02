package ca.spottedleaf.starlight.mixin.common.chunk;

import ca.spottedleaf.starlight.common.chunk.ExtendedChunk;
import ca.spottedleaf.starlight.common.light.SWMRNibbleArray;
import ca.spottedleaf.starlight.common.light.StarLightEngine;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.chunk.EmptyLevelChunk;
import net.minecraft.world.level.chunk.LevelChunk;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Unique;

@Mixin(EmptyLevelChunk.class)
public abstract class EmptyLevelChunkMixin extends LevelChunk implements ExtendedChunk {

    @Unique
    private volatile SWMRNibbleArray[] scalablelux$emptyNibbles;

    public EmptyLevelChunkMixin(final Level level, final ChunkPos pos) {
        super(level, pos);
    }

    @Unique
    private SWMRNibbleArray[] scalablelux$getEmptyNibbles() {
        SWMRNibbleArray[] cached = this.scalablelux$emptyNibbles;
        if (cached == null) {
            cached = StarLightEngine.getFilledEmptyLight(this.getLevel());
            this.scalablelux$emptyNibbles = cached;
        }
        return cached;
    }

    @Override
    public SWMRNibbleArray[] scalablelux$getBlockNibbles() {
        return this.scalablelux$getEmptyNibbles();
    }

    @Override
    public void scalablelux$setBlockNibbles(final SWMRNibbleArray[] nibbles) {}

    @Override
    public SWMRNibbleArray[] scalablelux$getSkyNibbles() {
        return this.scalablelux$getEmptyNibbles();
    }

    @Override
    public void scalablelux$setSkyNibbles(final SWMRNibbleArray[] nibbles) {}

    @Override
    public int scalablelux$getHighestNonEmptySkySection() {
        return this.getLevel().getMinSectionY() - 1;
    }

    @Override
    public void scalablelux$setHighestNonEmptySkySection(final int sectionY) {}

    @Override
    public boolean[] scalablelux$getSkyEmptinessMap() {
        return null;
    }

    @Override
    public void scalablelux$setSkyEmptinessMap(final boolean[] emptinessMap) {}

    @Override
    public boolean[] scalablelux$getBlockEmptinessMap() {
        return null;
    }

    @Override
    public void scalablelux$setBlockEmptinessMap(final boolean[] emptinessMap) {}

    @Override
    public boolean scalablelux$usingStarlight() {
        return false;
    }
}
