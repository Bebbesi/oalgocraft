package com.oalgocraft.core.trades;

import java.util.Optional;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.util.RandomSource;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.item.trading.ItemCost;
import net.minecraft.world.item.trading.MerchantOffer;

/** Trades items for emeralds, or the other way round. Not offered if the item does not exist. */
record SimpleTrade(boolean villagerSells, String item, int itemCount, int emeralds, int maxUses, int xp)
        implements LegacyVillagerTrades.Trade {
    private static final float PRICE_MULTIPLIER = 0.05F;

    static SimpleTrade sell(String item, int itemCount, int emeralds, int maxUses, int xp) {
        return new SimpleTrade(true, item, itemCount, emeralds, maxUses, xp);
    }

    static SimpleTrade buy(String item, int itemCount, int emeralds, int maxUses, int xp) {
        return new SimpleTrade(false, item, itemCount, emeralds, maxUses, xp);
    }

    @Override
    public MerchantOffer offer(ServerLevel level, Entity villager, RandomSource random) {
        Optional<Item> found = BuiltInRegistries.ITEM.getOptional(Identifier.parse(item));
        if (found.isEmpty()) return null;
        ItemCost cost = villagerSells ? new ItemCost(Items.EMERALD, emeralds) : new ItemCost(found.get(), itemCount);
        ItemStack result =
                villagerSells ? new ItemStack(found.get(), itemCount) : new ItemStack(Items.EMERALD, emeralds);
        return new MerchantOffer(cost, result, maxUses, xp, PRICE_MULTIPLIER);
    }
}
