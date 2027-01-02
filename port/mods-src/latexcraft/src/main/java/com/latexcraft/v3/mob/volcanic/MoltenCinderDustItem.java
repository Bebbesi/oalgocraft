package com.latexcraft.v3.mob.volcanic;

import net.minecraft.world.item.Item;

/**
 * Molten Cinder Dust ({@code latexcraft:v3_cinder_ember_wisp_dust}) dropped by
 * {@link CinderEmberWispEntity}.
 *
 * <p>Fire-resistant incandescent volcanic spark-ash functioning as high-energy furnace/vulcanizer
 * fuel (1,600 ticks, 1.15x cook speed — smelts 8 items) and thermal curing reagent.
 */
public class MoltenCinderDustItem extends Item {

    public static final int BURN_TIME_TICKS = 1_600;
    public static final float COOK_SPEED_MULTIPLIER = 1.15F;

    public MoltenCinderDustItem(Item.Properties properties) {
        super(properties);
    }
}
