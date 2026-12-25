package com.oalgocraft.core.mixin;

import net.minecraft.core.BlockPos;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.animal.bee.Bee;
import net.minecraft.world.level.block.entity.BeehiveBlockEntity;
import net.minecraft.world.level.block.state.BlockState;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.Shadow;

/**
 * Minecraft calls {@code addOccupant(Bee)} now, but Productive Bees still overrides the old variant for any entity. Its
 * advanced hives with an expansion box took three bees instead of five.
 */
@Pseudo
@Mixin(
        targets = "cy.jdkdigital.productivebees.common.block.entity.AdvancedBeehiveBlockEntityAbstract",
        remap = false)
abstract class ProductiveBeesHiveMixin extends BeehiveBlockEntity {
    ProductiveBeesHiveMixin(BlockPos pos, BlockState state) {
        super(pos, state);
    }

    @Shadow(remap = false)
    public abstract void addOccupant(Entity entity);

    @Override
    public void addOccupant(Bee bee) {
        this.addOccupant((Entity) bee);
    }
}
