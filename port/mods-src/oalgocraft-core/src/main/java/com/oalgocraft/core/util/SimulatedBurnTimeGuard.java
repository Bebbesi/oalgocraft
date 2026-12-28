package com.oalgocraft.core.util;

import java.util.Optional;
import net.minecraft.core.component.DataComponents;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.component.CookingFuel;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.storage.loot.LootContext;
import net.minecraft.world.level.storage.loot.LootParams;
import net.minecraft.world.level.storage.loot.parameters.LootContextParamSets;
import net.minecraft.world.level.storage.loot.providers.number.ints.ResolvableInt;

/**
 * Safely resolves {@link DataComponents#COOKING_FUEL} burn times on both {@link ServerLevel} and
 * {@link net.minecraft.client.multiplayer.ClientLevel}.
 *
 * <p>Create Aeronautics' {@code NeoForgeSimItemService.getBurnTime(Level, ItemStack)} passes
 * {@code null} as the {@link LootContext} to {@link ResolvableInt#get(LootContext, int)}, which
 * throws {@code NullPointerException: Cannot invoke "LootContext.getResolver()" because "context" is null}
 * whenever an item uses a data-driven {@link ResolvableInt.Reference} (such as vanilla fuels in
 * MC 26.4), crashing Portable Engine ticking on both client and server.
 */
public final class SimulatedBurnTimeGuard {
    /** Standard 1-item furnace burn duration (ticks) used as a safe client-side fallback for reference fuels. */
    public static final int CLIENT_REFERENCE_FALLBACK_TICKS = 200;

    private SimulatedBurnTimeGuard() {}

    public static int resolveBurnTime(Level level, ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return 0;
        }
        CookingFuel fuel = stack.get(DataComponents.COOKING_FUEL);
        if (fuel == null) {
            return 0;
        }
        return resolveResolvableInt(level, fuel.burnTime());
    }

    public static int resolveResolvableInt(Level level, ResolvableInt burnTime) {
        if (burnTime == null) {
            return 0;
        }
        if (burnTime instanceof ResolvableInt.Constant constant) {
            return Math.max(0, constant.value());
        }
        if (level instanceof ServerLevel serverLevel) {
            try {
                LootParams params = new LootParams.Builder(serverLevel).create(LootContextParamSets.EMPTY);
                LootContext context = new LootContext.Builder(params).create(Optional.empty());
                return Math.max(0, burnTime.get(context, 0));
            } catch (RuntimeException ignored) {
                return CLIENT_REFERENCE_FALLBACK_TICKS;
            }
        }
        // On ClientLevel (or null level), a LootContext cannot be built, but the presence of
        // DataComponents.COOKING_FUEL proves the item is a valid fuel (e.g. Portable Engine hatch check).
        return CLIENT_REFERENCE_FALLBACK_TICKS;
    }
}
