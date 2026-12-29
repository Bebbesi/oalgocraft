package com.latexcraft.block;

import net.minecraft.core.BlockPos;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.BlockState;

/**
 * Blast-resistant reinforced rubber-steel composite block with slight rubberized shock absorption.
 */
public class RubberSteelBlock extends Block {
    public static final float HARDNESS = 6.0F;
    public static final float BLAST_RESISTANCE = 30.0F;
    public static final float FALL_DAMAGE_MULTIPLIER = 0.75F;

    public RubberSteelBlock(Properties properties) {
        super(properties);
    }

    @Override
    public void fallOn(Level level, BlockState state, BlockPos pos, Entity entity, double fallDistance) {
        entity.causeFallDamage(fallDistance, FALL_DAMAGE_MULTIPLIER, level.damageSources().fall());
    }
}
