package com.oalgocraft.core.compat;

import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import net.minecraft.world.level.block.ShelfMushroomBlock;
import org.junit.jupiter.api.Test;

class LegacyLandingTest {
    @Test
    void createAndItsAddonsReactToLanding() {
        assertTrue(LegacyLanding.isPorted("com.simibubi.create.content.processing.basin.BasinBlock"));
        assertTrue(LegacyLanding.isPorted("com.mrh0.createaddition.blocks.rolling_mill.RollingMillBlock"));
    }

    @Test
    void blocksWrittenForBouncingAreLeftAlone() {
        assertFalse(LegacyLanding.reactsToLanding(ShelfMushroomBlock.class));
        assertFalse(LegacyLanding.isPorted("com.latexcraft.v2.arch.RubberBumperBlock"));
    }
}
