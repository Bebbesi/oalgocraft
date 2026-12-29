package com.latexcraft.v2.utility;

import net.minecraft.core.BlockPos;
import net.minecraft.core.HolderGetter;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.network.protocol.Packet;
import net.minecraft.network.protocol.game.ClientGamePacketListener;
import net.minecraft.network.protocol.game.ClientboundBlockEntityDataPacket;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;
import org.jspecify.annotations.Nullable;

/**
 * Block entity for {@link PetBowlBlock} ({@code latexcraft:pet_bowl}), tracking remaining
 * sip/lap charges ({@code 0..4}) and keeping the blockstate {@code fill} property synchronized.
 */
public class PetBowlBlockEntity extends BlockEntity {

    private static final String KEY_USES_REMAINING = "UsesRemaining";

    private int usesRemaining = 0;

    public PetBowlBlockEntity(BlockPos pos, BlockState state) {
        super(ModUtilityV2.PET_BOWL_BE.get(), pos, state);
    }

    public int getUsesRemaining() {
        return usesRemaining;
    }

    public ShowerBowlLogic.BowlFillType getCurrentFill() {
        BlockState state = getBlockState();
        if (state.hasProperty(PetBowlBlock.FILL)) {
            return state.getValue(PetBowlBlock.FILL).toLogic();
        }
        return ShowerBowlLogic.BowlFillType.EMPTY;
    }

    public int getComparatorSignal() {
        if (usesRemaining <= 0) {
            return 0;
        }
        return Math.min(15, (int) Math.ceil((usesRemaining / (double) ShowerBowlLogic.PET_BOWL_MAX_USES) * 15.0));
    }

    /** Attempts to fill or top up the bowl with {@code incoming}. */
    public boolean tryFill(ShowerBowlLogic.BowlFillType incoming) {
        ShowerBowlLogic.BowlTransition next =
                ShowerBowlLogic.tryFillBowl(getCurrentFill(), usesRemaining, incoming);
        if (!next.changed()) {
            return false;
        }
        applyTransition(next);
        return true;
    }

    /** Consumes one sip/lap from the bowl, transitioning to {@code empty} on the last charge. */
    public boolean trySip() {
        ShowerBowlLogic.BowlTransition next =
                ShowerBowlLogic.trySipBowl(getCurrentFill(), usesRemaining);
        if (!next.changed()) {
            return false;
        }
        applyTransition(next);
        return true;
    }

    private void applyTransition(ShowerBowlLogic.BowlTransition next) {
        this.usesRemaining = next.usesRemaining();
        setChanged();
        if (level == null || level.isClientSide()) {
            return;
        }
        BlockState current = getBlockState();
        PetBowlBlock.BowlFill nextProp = PetBowlBlock.BowlFill.fromLogic(next.fill());
        if (current.hasProperty(PetBowlBlock.FILL) && current.getValue(PetBowlBlock.FILL) != nextProp) {
            BlockState updated = current.setValue(PetBowlBlock.FILL, nextProp);
            level.setBlock(worldPosition, updated, Block.UPDATE_ALL);
            level.sendBlockUpdated(worldPosition, current, updated, Block.UPDATE_ALL);
        } else {
            level.sendBlockUpdated(worldPosition, current, current, Block.UPDATE_ALL);
        }
        level.updateNeighbourForOutputSignal(worldPosition, current.getBlock());
    }

    @Override
    protected void saveAdditional(ValueOutput output) {
        super.saveAdditional(output);
        output.putInt(KEY_USES_REMAINING, usesRemaining);
    }

    @Override
    protected void loadAdditional(ValueInput input) {
        super.loadAdditional(input);
        int raw = input.getIntOr(KEY_USES_REMAINING, 0);
        this.usesRemaining = ShowerBowlLogic.clampBowlUses(getCurrentFill(), raw);
    }

    @Override
    public CompoundTag getUpdateTag(HolderGetter.Provider registries) {
        return saveWithoutMetadata(registries);
    }

    @Nullable
    @Override
    public Packet<ClientGamePacketListener> getUpdatePacket() {
        return ClientboundBlockEntityDataPacket.create(this);
    }
}
