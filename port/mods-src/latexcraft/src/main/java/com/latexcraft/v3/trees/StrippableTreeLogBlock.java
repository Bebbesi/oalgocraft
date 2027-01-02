package com.latexcraft.v3.trees;

import java.util.Objects;
import java.util.function.Supplier;
import net.minecraft.core.BlockPos;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.sounds.SoundSource;
import net.minecraft.tags.ItemTags;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.RotatedPillarBlock;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.gameevent.GameEvent;
import net.minecraft.world.phys.BlockHitResult;

/**
 * MC 26.4 strippable tree log / wood pillar block.
 *
 * <p>Right-clicking with any axe ({@link ItemTags#AXES}) cleanly strips this block into its
 * matching stripped log/wood block while preserving {@link RotatedPillarBlock#AXIS}, playing
 * {@link SoundEvents#AXE_STRIP}, consuming 1 durability, and emitting {@link GameEvent#BLOCK_CHANGE}.
 */
public final class StrippableTreeLogBlock extends RotatedPillarBlock {

    private final Supplier<? extends Block> strippedVariant;

    public StrippableTreeLogBlock(Supplier<? extends Block> strippedVariant, BlockBehaviour.Properties properties) {
        super(properties);
        this.strippedVariant = Objects.requireNonNull(strippedVariant, "strippedVariant supplier must not be null");
    }

    public Block getStrippedBlock() {
        return this.strippedVariant.get();
    }

    @Override
    protected InteractionResult useItemOn(
            ItemStack stack,
            BlockState state,
            Level level,
            BlockPos pos,
            Player player,
            InteractionHand hand,
            BlockHitResult hitResult
    ) {
        if (!stack.is(ItemTags.AXES)) {
            return super.useItemOn(stack, state, level, pos, player, hand, hitResult);
        }

        Block stripped = this.strippedVariant.get();
        BlockState nextState = stripped.defaultBlockState()
                .trySetValue(AXIS, state.getValue(AXIS));

        level.playSound(player, pos, SoundEvents.AXE_STRIP, SoundSource.BLOCKS, 0.85F, 1.0F);
        if (!level.isClientSide()) {
            level.setBlock(pos, nextState, Block.UPDATE_ALL_IMMEDIATE);
            level.gameEvent(GameEvent.BLOCK_CHANGE, pos, GameEvent.Context.of(player, nextState));
            if (player != null && !player.hasInfiniteMaterials()) {
                stack.hurtAndBreak(1, player, hand);
            }
        }
        return InteractionResult.SUCCESS;
    }
}
