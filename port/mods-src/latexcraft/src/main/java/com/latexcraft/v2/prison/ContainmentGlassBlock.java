package com.latexcraft.v2.prison;

import net.minecraft.world.level.block.TransparentBlock;

/**
 * Heavy blast-resistant transparent security glass for containment cells and observation booths.
 */
public class ContainmentGlassBlock extends TransparentBlock {
    public static final float HARDNESS = 8.0F;
    public static final float BLAST_RESISTANCE = 48.0F;

    public ContainmentGlassBlock(Properties properties) {
        super(properties);
    }
}
