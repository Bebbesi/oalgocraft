package com.oalgocraft.core.mixin;

import net.minecraft.core.BlockPos;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.context.BlockPlaceContext;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.BlockState;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.Shadow;

/**
 * An energizer of Ad Astra keeps its energy when it is broken, but lost it when it was placed again: the method of the
 * mod that gives the energy to the block is no longer called, because Minecraft made its own version static.
 */
@Pseudo
@Mixin(targets = "earth.terrarium.adastra.common.items.machines.EnergizerBlockItem", remap = false)
public abstract class AdAstraEnergizerMixin extends BlockItem {
    protected AdAstraEnergizerMixin(Block block, Properties properties) {
        super(block, properties);
    }

    @Shadow(remap = false)
    protected abstract boolean updateCustomBlockEntityTag(BlockPos pos, Level level, Player player, ItemStack stack,
                                                          BlockState state);

    @Override
    public InteractionResult place(BlockPlaceContext context) {
        // Placing the last item empties the stack.
        ItemStack placed = context.getItemInHand().copyWithCount(1);
        BlockPos pos = context.getClickedPos();
        InteractionResult result = super.place(context);
        if (result.consumesAction()) {
            Level level = context.getLevel();
            this.updateCustomBlockEntityTag(pos, level, context.getPlayer(), placed, level.getBlockState(pos));
        }
        return result;
    }
}
