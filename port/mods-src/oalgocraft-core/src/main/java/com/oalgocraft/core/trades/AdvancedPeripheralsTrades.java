package com.oalgocraft.core.trades;

import static com.oalgocraft.core.trades.SimpleTrade.buy;
import static com.oalgocraft.core.trades.SimpleTrade.sell;

import it.unimi.dsi.fastutil.ints.Int2ObjectMap;
import java.util.List;
import net.minecraft.resources.ResourceKey;
import net.minecraft.world.entity.npc.villager.VillagerProfession;

/** Trades of the computer scientist, from {@code VillagerTrades} of Advanced Peripherals for Minecraft 1.21.1. */
final class AdvancedPeripheralsTrades {
    private AdvancedPeripheralsTrades() {
    }

    static Int2ObjectMap<List<LegacyVillagerTrades.Trade>> trades(ResourceKey<VillagerProfession> profession) {
        Int2ObjectMap<List<LegacyVillagerTrades.Trade>> levels = LegacyVillagerTrades.emptyLevels();
        if (!LegacyVillagerTrades.is(profession, "advancedperipherals:computer_scientist")) return levels;
        levels.put(1, List.of(
                sell("advancedperipherals:peripheral_casing", 1, 1, 10, 1),
                sell("advancedperipherals:chat_box", 1, 2, 10, 2),
                sell("computercraft:monitor_normal", 2, 2, 10, 2),
                buy("advancedperipherals:peripheral_casing", 1, 1, 5, 2)));
        levels.put(2, List.of(
                sell("advancedperipherals:inventory_manager", 1, 2, 10, 4),
                sell("computercraft:computer_advanced", 1, 3, 10, 4)));
        levels.put(3, List.of(
                buy("advancedperipherals:chunk_controller", 1, 5, 6, 8),
                sell("advancedperipherals:computer_tool", 1, 1, 1, 16),
                sell("computercraft:monitor_advanced", 4, 6, 10, 7)));
        levels.put(4, List.of(
                sell("advancedperipherals:energy_detector", 1, 4, 10, 6),
                sell("computercraft:computer_advanced", 1, 4, 3, 5),
                buy("advancedperipherals:memory_card", 1, 2, 10, 4),
                sell("advancedperipherals:chunk_controller", 1, 6, 6, 6)));
        levels.put(5, List.of(
                sell("advancedperipherals:me_bridge", 2, 4, 10, 4),
                sell("computercraft:speaker", 1, 3, 10, 6),
                sell("computercraft:wireless_modem_advanced", 1, 4, 10, 8)));
        return levels;
    }
}
