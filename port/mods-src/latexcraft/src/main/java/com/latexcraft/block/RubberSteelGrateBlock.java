package com.latexcraft.block;

import net.minecraft.world.level.block.WaterloggedTransparentBlock;

/**
 * Blast-resistant cutout/translucent rubber-coated steel grating block with full waterlogging support.
 */
public class RubberSteelGrateBlock extends WaterloggedTransparentBlock {
    public static final float HARDNESS = 5.0F;
    public static final float BLAST_RESISTANCE = 24.0F;

    public RubberSteelGrateBlock(Properties properties) {
        super(properties);
    }
}
