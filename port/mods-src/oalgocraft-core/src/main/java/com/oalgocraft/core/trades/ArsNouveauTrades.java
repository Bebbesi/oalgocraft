package com.oalgocraft.core.trades;

import static com.oalgocraft.core.trades.SimpleTrade.buy;
import static com.oalgocraft.core.trades.SimpleTrade.sell;

import com.oalgocraft.core.trades.LegacyVillagerTrades.Trade;
import it.unimi.dsi.fastutil.ints.Int2ObjectMap;
import java.util.ArrayList;
import java.util.List;
import java.util.function.Function;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.tags.TagKey;
import net.minecraft.world.entity.npc.villager.VillagerProfession;
import net.minecraft.world.item.Item;

/** Trades of the shady wizard, from {@code EventHandler.registerTrades} of Ars Nouveau for Minecraft 1.21.1. */
final class ArsNouveauTrades {
    private static final String MOD = "ars_nouveau:";
    private static final TagKey<Item> NO_RITUAL_TRADE = tag("ritual_trade_blacklist");

    private ArsNouveauTrades() {
    }

    static Int2ObjectMap<List<Trade>> trades(ResourceKey<VillagerProfession> profession) {
        Int2ObjectMap<List<Trade>> levels = LegacyVillagerTrades.emptyLevels();
        if (!LegacyVillagerTrades.is(profession, MOD + "shady_wizard")) return levels;

        levels.get(1).addAll(List.of(
                buy(MOD + "sourceberry_bush", 16, 1, 16, 2),
                buy(MOD + "magebloom_fiber", 16, 1, 16, 2),
                buy("minecraft:amethyst_shard", 32, 1, 16, 2),
                sell(MOD + "source_berry_roll", 1, 4, 16, 2)));
        addTag(levels.get(1), "shady_wizard_fruits", fruit -> buy(fruit, 6, 1, 16, 2));

        levels.get(2).addAll(List.of(
                sell(MOD + "ghostweave", 1, 1, 8, 2),
                sell(MOD + "mirrorweave", 1, 1, 8, 2),
                sell(MOD + "falseweave", 1, 1, 8, 2),
                sell(MOD + "warp_scroll", 1, 1, 8, 2)));
        addTag(levels.get(2), "wilden_drop", drop -> buy(drop, 4, 1, 8, 12));

        levels.get(3).addAll(ritualTablets());
        addTag(levels.get(4), "magic_shards", shard -> sell(shard, 1, 20, 1, 20));
        levels.get(5).add(sell(MOD + "source_berry_pie", 1, 4, 8, 2));
        return levels;
    }

    private static List<Trade> ritualTablets() {
        List<Trade> trades = new ArrayList<>();
        for (Item item : BuiltInRegistries.ITEM) {
            Identifier id = BuiltInRegistries.ITEM.getKey(item);
            boolean tablet = item.getClass().getName().equals("com.hollingsworth.arsnouveau.common.items.RitualTablet");
            if (tablet && !item.builtInRegistryHolder().is(NO_RITUAL_TRADE)) {
                trades.add(sell(id.toString(), 1, 4, 1, 12));
            }
        }
        return trades;
    }

    private static void addTag(List<Trade> trades, String tag, Function<String, Trade> toTrade) {
        BuiltInRegistries.ITEM.getTagOrEmpty(tag(tag))
                .forEach(item -> trades.add(toTrade.apply(BuiltInRegistries.ITEM.getKey(item.value()).toString())));
    }

    private static TagKey<Item> tag(String path) {
        return TagKey.create(Registries.ITEM, Identifier.parse(MOD + path));
    }
}
