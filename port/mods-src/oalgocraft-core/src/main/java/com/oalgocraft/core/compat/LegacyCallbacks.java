package com.oalgocraft.core.compat;

import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import net.minecraft.core.BlockPos;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.LevelReader;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.BlockState;
import org.jspecify.annotations.Nullable;

/** Calls methods that NeoForge removed but blocks and items of ported mods still implement. */
public final class LegacyCallbacks {
    private static final ClassValue<Handler> NEIGHBOR_CHANGE = handlers(
            "onNeighborChange",
            MethodType.methodType(
                    void.class, Block.class, BlockState.class, LevelReader.class, BlockPos.class, BlockPos.class));
    private static final ClassValue<Handler> CAN_ELYTRA_FLY = handlers(
            "canElytraFly", MethodType.methodType(boolean.class, Item.class, ItemStack.class, LivingEntity.class));

    private LegacyCallbacks() {}

    /** Tells the block at {@code pos} that the block entity at {@code neighbor} changed. */
    public static void neighborChange(BlockState state, LevelReader level, BlockPos pos, BlockPos neighbor) {
        if (state.isAir()) {
            return;
        }
        Block block = state.getBlock();
        MethodHandle handle = NEIGHBOR_CHANGE.get(block.getClass()).handle();
        if (handle != null) {
            try {
                handle.invokeExact(block, state, level, pos.immutable(), neighbor);
            } catch (Throwable t) {
                throw rethrow(t);
            }
        }
    }

    /** Asks the item whether its wearer may glide without an elytra. */
    public static boolean canElytraFly(ItemStack stack, LivingEntity wearer) {
        Item item = stack.getItem();
        MethodHandle handle = CAN_ELYTRA_FLY.get(item.getClass()).handle();
        if (handle == null) {
            return false;
        }
        try {
            return (boolean) handle.invokeExact(item, stack, wearer);
        } catch (Throwable t) {
            throw rethrow(t);
        }
    }

    /** {@code type} is the method with its owner as first parameter. */
    static ClassValue<Handler> handlers(String name, MethodType type) {
        MethodType signature = type.dropParameterTypes(0, 1);
        return new ClassValue<>() {
            @Override
            protected Handler computeValue(Class<?> owner) {
                try {
                    return new Handler(MethodHandles.publicLookup().findVirtual(owner, name, signature).asType(type));
                } catch (ReflectiveOperationException | LinkageError ignored) {
                    return new Handler(null);
                }
            }
        };
    }

    record Handler(@Nullable MethodHandle handle) {}

    private static RuntimeException rethrow(Throwable t) {
        if (t instanceof Error e) {
            throw e;
        }
        return t instanceof RuntimeException e ? e : new IllegalStateException(t);
    }
}
