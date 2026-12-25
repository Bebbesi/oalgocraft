package com.oalgocraft.core.trades;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.oalgocraft.core.trades.LegacyVillagerTrades.Trade;
import it.unimi.dsi.fastutil.ints.Int2ObjectMap;
import java.util.List;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.util.RandomSource;
import net.minecraft.world.entity.npc.villager.VillagerProfession;
import net.minecraft.world.item.trading.MerchantOffers;
import org.junit.jupiter.api.Test;

/** Real offers need the item components of a running game, so these tests cover everything around them. */
final class LegacyVillagerTradesTest {
    private static final RandomSource RANDOM = RandomSource.create(1);

    @Test
    void itemsThatDoNotExistAreNotOffered() {
        Trade missing = SimpleTrade.sell("no_such_mod:item", 1, 1, 1, 1);
        assertNull(missing.offer(null, null, RANDOM));

        MerchantOffers offers = new MerchantOffers();
        LegacyVillagerTrades.pick(List.of(missing, missing, missing), null, null, RANDOM, offers);
        assertTrue(offers.isEmpty());
    }

    @Test
    void theComputerScientistHasTradesOnEveryLevel() {
        var levels = AdvancedPeripheralsTrades.trades(profession("advancedperipherals:computer_scientist"));
        for (int level = 1; level <= LegacyVillagerTrades.MAX_LEVEL; level++) {
            assertTrue(levels.get(level).size() >= LegacyVillagerTrades.OFFERS_PER_LEVEL);
        }
    }

    @Test
    void otherProfessionsOfTheSameModsHaveNoTrades() {
        assertTrue(AdvancedPeripheralsTrades.trades(profession("advancedperipherals:other")).get(1).isEmpty());
        assertTrue(ArsNouveauTrades.trades(profession("ars_nouveau:other")).get(1).isEmpty());
    }

    @Test
    void convertsTheListingsOfEveryLevel() {
        Int2ObjectMap<List<Object>> listings = LegacyVillagerTrades.emptyLevels();
        listings.get(2).add("a");
        listings.get(2).add("b");
        var trades = OriginalModTrades.convert(listings, listing -> (level, villager, random) -> null);
        assertEquals(LegacyVillagerTrades.MAX_LEVEL, trades.size());
        assertEquals(2, trades.get(2).size());
        assertTrue(trades.get(1).isEmpty());
    }

    public interface FakeEventBus {
    }

    public interface FakePlatformWithServerEventBus {
        FakeEventBus BUS = new FakeEventBus() {
        };

        static FakePlatformWithServerEventBus getInstance() {
            return new FakePlatformWithServerEventBus() {
                @Override
                public FakeEventBus getEventBus() {
                    return BUS;
                }
            };
        }

        FakeEventBus getEventBus();
    }

    @Test
    void resolvesEventBusViaMethodHandles() throws Exception {
        Object bus = OriginalModTrades.getEventBusWithoutClientClasses(
                FakePlatformWithServerEventBus.class, FakeEventBus.class);
        assertEquals(FakePlatformWithServerEventBus.BUS, bus);
    }

    private static ResourceKey<VillagerProfession> profession(String id) {
        return ResourceKey.create(Registries.VILLAGER_PROFESSION, Identifier.parse(id));
    }
}
