package com.latexcraft.v3.fluid;

import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.network.chat.Component;
import net.minecraft.world.item.BucketItem;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.TooltipDisplay;
import net.minecraft.world.level.material.Fluid;

/**
 * Fire-resistant high-energy bucket carrying Molten Black Latex Lava
 * ({@code latexcraft:molten_latex_bucket}).
 *
 * <p>Equipped with MC 26.4's {@code DataComponents.COOKING_FUEL} (24,000 ticks / 120 items smelted,
 * 1.25x thermal speed) so it acts as a premium fuel in vanilla Furnaces, Blast Furnaces, Smokers,
 * the v1 Vulcanizer, and v3 Foundry / Industrial Vulcanizer machines while returning an empty
 * bucket cleanly via {@code craftRemainder(Items.BUCKET)}.
 */
public class MoltenLatexBucketItem extends BucketItem {
    public MoltenLatexBucketItem(Fluid fluid, Item.Properties properties) {
        super(fluid, properties);
    }

    @Override
    public void appendHoverText(
            ItemStack stack,
            Item.TooltipContext context,
            TooltipDisplay tooltipDisplay,
            Consumer<Component> tooltipAdder,
            TooltipFlag flag
    ) {
        super.appendHoverText(stack, context, tooltipDisplay, tooltipAdder, flag);
        tooltipAdder.accept(Component.translatable(
                "tooltip.latexcraft.molten_latex_bucket.fuel",
                MoltenLatexMath.computeFuelSmeltItems(MoltenLatexFluidType.BUCKET_BURN_TIME_TICKS)
        ).withStyle(ChatFormatting.GOLD));
        tooltipAdder.accept(Component.translatable(
                "tooltip.latexcraft.molten_latex_bucket.machines"
        ).withStyle(ChatFormatting.LIGHT_PURPLE));
    }
}
