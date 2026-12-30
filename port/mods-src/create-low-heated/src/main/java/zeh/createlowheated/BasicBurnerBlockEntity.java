package zeh.createlowheated;

import com.simibubi.create.api.equipment.goggles.IHaveGoggleInformation;
import java.util.List;
import java.util.Optional;
import net.minecraft.ChatFormatting;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.HolderGetter;
import net.minecraft.core.component.DataComponents;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.network.chat.Component;
import net.minecraft.network.protocol.game.ClientboundBlockEntityDataPacket;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.sounds.SoundSource;
import net.minecraft.util.Mth;
import net.minecraft.world.Containers;
import net.minecraft.world.SimpleContainer;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.ItemStackTemplate;
import net.minecraft.world.item.component.CookingFuel;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;
import net.minecraft.world.level.storage.loot.LootContext;
import net.minecraft.world.level.storage.loot.LootParams;
import net.minecraft.world.level.storage.loot.parameters.LootContextParamSets;
import net.minecraft.world.level.storage.loot.parameters.LootContextParams;
import net.minecraft.world.phys.Vec3;
import net.neoforged.neoforge.common.loot.NeoForgeLootContextParams;
import net.neoforged.neoforge.transfer.item.ItemResource;
import net.neoforged.neoforge.transfer.item.ItemStacksResourceHandler;

/** One stack of fuel and the fire that burns it. */
public class BasicBurnerBlockEntity extends BlockEntity implements IHaveGoggleInformation {
    private final BurnerFuel fire = new BurnerFuel();
    private final Inventory inventory = new Inventory();

    public BasicBurnerBlockEntity(BlockPos pos, BlockState state) {
        super(CreateLowHeated.BASIC_BURNER_ENTITY.get(), pos, state);
    }

    final class Inventory extends ItemStacksResourceHandler {
        private Inventory() {
            super(1);
        }

        @Override
        public boolean isValid(int index, ItemResource resource) {
            return CreateLowHeated.isFuel(resource);
        }

        @Override
        protected void onContentsChanged(int index, ItemStack previous) {
            sync();
        }

        ItemStack stack() {
            return stacks.getFirst();
        }

        void put(ItemStack stack) {
            stacks.set(0, stack);
            sync();
        }
    }

    Inventory inventory() {
        return inventory;
    }

    ItemStack fuel() {
        return inventory.stack();
    }

    static void tick(Level level, BlockPos pos, BlockState state, BasicBurnerBlockEntity burner) {
        if (!state.getValue(BasicBurnerBlock.LIT)) {
            return;
        }
        burner.fire.tick();
        if (burner.fire.wantsFuel()) {
            burner.burnNextPiece((ServerLevel) level);
        }
        if (!burner.fire.isBurning()) {
            level.setBlockAndUpdate(pos, BasicBurnerBlock.withFire(state, false));
            level.playSound(null, pos, SoundEvents.FIRE_EXTINGUISH, SoundSource.BLOCKS, 0.3F, 1.0F);
            burner.sync();
        } else if (level.getGameTime() % 200 == 0) {
            // Mark chunk dirty periodically for BurnTimeRemaining persistence without broadcasting redundant BE packets.
            burner.setChanged();
        }
    }

    private void burnNextPiece(ServerLevel level) {
        ItemStack fuel = fuel();
        if (fuel.isEmpty()) {
            return;
        }
        int ticks = burnTime(level, fuel);
        if (ticks <= 0) {
            return;
        }
        fire.add(ticks);
        ItemStackTemplate remainder = fuel.getCraftingRemainder();
        ItemStack rest = fuel.copy();
        rest.shrink(1);
        if (remainder != null) {
            if (rest.isEmpty()) {
                rest = remainder.create();
            } else {
                Containers.dropItemStack(level, worldPosition.getX(), worldPosition.getY() + 1, worldPosition.getZ(),
                        remainder.create());
            }
        }
        inventory.put(rest);
    }

    /** The time the stack burns in a furnace, or 0 if the burner does not take it. */
    private int burnTime(ServerLevel level, ItemStack stack) {
        CookingFuel fuel = CreateLowHeated.isFuel(stack) ? stack.get(DataComponents.COOKING_FUEL) : null;
        if (fuel == null) {
            return 0;
        }
        LootParams params = new LootParams.Builder(level)
                .withParameter(LootContextParams.BLOCK_STATE, getBlockState())
                .withParameter(LootContextParams.BLOCK_ENTITY, this)
                .withParameter(LootContextParams.ORIGIN, Vec3.atCenterOf(worldPosition))
                .withParameter(LootContextParams.CONTAINER, new SimpleContainer(stack))
                .withParameter(NeoForgeLootContextParams.QUERIED_STACK, stack)
                .create(LootContextParamSets.CONTAINER_PROCESS);
        return fuel.burnTime().get(new LootContext.Builder(params).create(Optional.empty()), 0);
    }

    boolean canBeLit() {
        return CreateLowHeated.isFuel(fuel());
    }

    void light() {
        if (level instanceof ServerLevel server) {
            burnNextPiece(server);
            if (fire.isBurning()) {
                server.setBlockAndUpdate(worldPosition, BasicBurnerBlock.withFire(getBlockState(), true));
            }
        }
    }

    /** Returns how many items of the stack were put in; the stack itself is not changed. */
    int addFuel(ItemStack stack) {
        ItemStack inside = fuel();
        if (!inside.isEmpty() && !ItemStack.isSameItemSameComponents(inside, stack)) {
            return 0;
        }
        int moved = Math.min(stack.getCount(), stack.getMaxStackSize() - inside.getCount());
        if (moved > 0) {
            inventory.put(stack.copyWithCount(inside.getCount() + moved));
        }
        return moved;
    }

    ItemStack takeFuel() {
        ItemStack fuel = fuel();
        inventory.put(ItemStack.EMPTY);
        return fuel;
    }

    int redstoneSignal() {
        ItemStack fuel = fuel();
        return fuel.isEmpty() ? 0 : 1 + Mth.floor(14.0F * fuel.getCount() / fuel.getMaxStackSize());
    }

    private void sync() {
        setChanged();
        if (level != null && !level.isClientSide()) {
            level.sendBlockUpdated(worldPosition, getBlockState(), getBlockState(), Block.UPDATE_CLIENTS);
        }
    }

    @Override
    public void preRemoveSideEffects(BlockPos pos, BlockState state) {
        if (level != null) {
            Containers.dropItemStack(level, pos.getX(), pos.getY(), pos.getZ(), fuel());
        }
    }

    @Override
    protected void loadAdditional(ValueInput input) {
        super.loadAdditional(input);
        inventory.deserialize(input.childOrEmpty("Fuel"));
        fire.setRemaining(input.getIntOr("BurnTimeRemaining", 0));
    }

    @Override
    protected void saveAdditional(ValueOutput output) {
        super.saveAdditional(output);
        inventory.serialize(output.child("Fuel"));
        output.putInt("BurnTimeRemaining", fire.remaining());
    }

    @Override
    public ClientboundBlockEntityDataPacket getUpdatePacket() {
        return ClientboundBlockEntityDataPacket.create(this);
    }

    @Override
    public CompoundTag getUpdateTag(HolderGetter.Provider registries) {
        return saveCustomOnly(registries);
    }

    @Override
    public boolean addToGoggleTooltip(List<Component> tooltip, boolean isPlayerSneaking) {
        ItemStack fuel = fuel();
        tooltip.add(Component.literal("    ").append(getBlockState().getBlock().getName()));
        tooltip.add(Component.literal("     ").append(fuel.isEmpty()
                ? Component.translatable("createlowheated.goggles.empty").withStyle(ChatFormatting.DARK_GRAY)
                : Component.translatable("createlowheated.goggles.fuel", fuel.getHoverName(), fuel.getCount())
                        .withStyle(ChatFormatting.GRAY)));
        if (fire.isBurning()) {
            tooltip.add(Component.literal("     ").append(Component.translatable("createlowheated.goggles.heated")
                    .withStyle(ChatFormatting.GOLD)));
        } else if (!fuel.isEmpty()) {
            tooltip.add(Component.literal("     ").append(Component.translatable("createlowheated.goggles.unlit")
                    .withStyle(ChatFormatting.YELLOW)));
        }
        return true;
    }
}
