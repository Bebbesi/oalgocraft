package com.oalgocraft.core.trades;

import com.oalgocraft.core.OalgoCraft;
import it.unimi.dsi.fastutil.ints.Int2ObjectMap;
import it.unimi.dsi.fastutil.ints.Int2ObjectOpenHashMap;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import net.minecraft.core.Holder;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.util.RandomSource;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.npc.villager.VillagerProfession;
import net.minecraft.world.item.trading.ItemCost;
import net.minecraft.world.item.trading.MerchantOffer;
import net.minecraft.world.item.trading.MerchantOffers;

/**
 * Gives villagers with a profession of a ported mod something to trade.
 *
 * <p>Mods used to add their trades in {@code VillagerTradesEvent}. NeoForge for Minecraft 26.4 has no such event: trades
 * are data files, and a profession names the trade set of each level. The professions listed here name none, so their
 * villagers took the job but never offered anything.
 */
public final class LegacyVillagerTrades {
    static final int MAX_LEVEL = 5;
    /** Offers a villager gets per level, as before 26.4. */
    static final int OFFERS_PER_LEVEL = 2;

    /** One possible offer of a villager. The result is null if the offer is not possible for this villager. */
    @FunctionalInterface
    interface Trade {
        MerchantOffer offer(ServerLevel level, Entity villager, RandomSource random);
    }

    /** Lists the trades of a profession for every level from 1 to {@link #MAX_LEVEL}. */
    @FunctionalInterface
    interface Source {
        Int2ObjectMap<List<Trade>> trades(ResourceKey<VillagerProfession> profession) throws ReflectiveOperationException;
    }

    /** Sources by the namespace of the profession. */
    static final Map<String, Source> SOURCES = Map.of(
            "advancedperipherals", AdvancedPeripheralsTrades::trades,
            "ars_nouveau", ArsNouveauTrades::trades,
            "immersiveengineering", OriginalModTrades::immersiveEngineering,
            "pointblank", OriginalModTrades::pointBlank);

    private LegacyVillagerTrades() {
    }

    /** Adds the offers of one level, unless the profession has its own trade set. */
    public static void addOffers(ServerLevel level, Entity villager, Holder<VillagerProfession> profession,
            int professionLevel, MerchantOffers offers) {
        ResourceKey<VillagerProfession> key = profession.unwrapKey().orElse(null);
        if (key == null || profession.value().getTrades(professionLevel) != null) return;
        Source source = SOURCES.get(key.identifier().getNamespace());
        if (source == null) return;
        try {
            List<Trade> trades = source.trades(key).get(professionLevel);
            if (trades != null) pick(trades, level, villager, villager.getRandom(), offers);
        } catch (ReflectiveOperationException | RuntimeException | LinkageError e) {
            OalgoCraft.LOG.error("[oalgocraft] No trades for villagers of the profession {}", key.identifier(), e);
        }
    }

    /** Adds up to {@link #OFFERS_PER_LEVEL} different trades. */
    static void pick(List<Trade> trades, ServerLevel level, Entity villager, RandomSource random,
            MerchantOffers offers) {
        List<Trade> left = new ArrayList<>(trades);
        for (int added = 0; added < OFFERS_PER_LEVEL && !left.isEmpty(); ) {
            MerchantOffer offer = left.remove(random.nextInt(left.size())).offer(level, villager, random);
            if (offer != null) {
                offers.add(payable(offer));
                added++;
            }
        }
    }

    /** Splits a price that does not fit in one slot, such as 100 emeralds, over both slots. */
    static MerchantOffer payable(MerchantOffer offer) {
        ItemCost cost = offer.getItemCostA();
        int max = cost.itemStack().getMaxStackSize();
        if (cost.count() <= max || offer.getItemCostB().isPresent()) return offer;
        ItemCost first = new ItemCost(cost.item(), max, cost.components());
        ItemCost second = new ItemCost(cost.item(), Math.min(cost.count() - max, max), cost.components());
        return new MerchantOffer(first, Optional.of(second), offer.getResult(), offer.getMaxUses(), offer.getXp(),
                offer.getPriceMultiplier());
    }

    static <T> Int2ObjectMap<List<T>> emptyLevels() {
        Int2ObjectMap<List<T>> levels = new Int2ObjectOpenHashMap<>();
        for (int level = 1; level <= MAX_LEVEL; level++) {
            levels.put(level, new ArrayList<>());
        }
        return levels;
    }

    static boolean is(ResourceKey<VillagerProfession> profession, String id) {
        return profession.identifier().equals(Identifier.parse(id));
    }
}
