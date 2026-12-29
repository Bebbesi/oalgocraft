package com.latexcraft.v2.tree;

import com.latexcraft.v2.ModSoundsV2;
import net.minecraft.sounds.SoundSource;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.food.FoodProperties;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.component.Consumables;
import net.minecraft.world.level.Level;

/**
 * Glossy black spherical fruit harvested from {@link LatexTreeFruitBlock}
 * ({@code latexcraft:processed_latex_orb}).
 *
 * <p>Counts as rich pre-processed latex for vulcanizer/crafting recipes AND serves as an
 * edible restorative emergency snack.
 */
public class ProcessedLatexOrbItem extends Item {
    public static final FoodProperties ORB_FOOD = new FoodProperties(
            LatexTreeConstants.ORB_FOOD_NUTRITION,
            LatexTreeConstants.ORB_FOOD_SATURATION,
            true
    );

    public ProcessedLatexOrbItem(Item.Properties properties) {
        super(properties.food(ORB_FOOD, Consumables.defaultFood().build()));
    }

    @Override
    public ItemStack finishUsingItem(ItemStack stack, Level level, LivingEntity entity) {
        ItemStack result = super.finishUsingItem(stack, level, entity);
        if (!level.isClientSide()) {
            entity.heal(LatexTreeConstants.ORB_CONSUME_HEAL);
            level.playSound(
                    null,
                    entity.blockPosition(),
                    ModSoundsV2.GOO_HEAL_PULSE.get(),
                    SoundSource.PLAYERS,
                    0.55f,
                    1.15f
            );
        }
        return result;
    }
}
