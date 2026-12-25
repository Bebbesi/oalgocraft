package com.oalgocraft.core.trades;

import com.oalgocraft.core.trades.LegacyVillagerTrades.Trade;
import it.unimi.dsi.fastutil.ints.Int2ObjectMap;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import java.lang.reflect.InvocationTargetException;
import java.lang.reflect.Method;
import java.util.List;
import java.util.function.Function;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.util.RandomSource;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.npc.villager.VillagerProfession;
import net.minecraft.world.item.trading.MerchantOffer;

/** Trades of mods that still have the code for them, but that nothing calls any more. */
final class OriginalModTrades {
    private static final String IE_VILLAGES = "blusunrize.immersiveengineering.common.world.Villages";
    private static final String PB = "com.vicmatskiv.pointblank.";

    private OriginalModTrades() {
    }

    static Int2ObjectMap<List<Trade>> immersiveEngineering(ResourceKey<VillagerProfession> profession)
            throws ReflectiveOperationException {
        Int2ObjectMap<List<Object>> listings = LegacyVillagerTrades.emptyLevels();
        Class.forName(IE_VILLAGES + "$Events")
                .getMethod("populateTrades", Identifier.class, Int2ObjectMap.class)
                .invoke(null, profession.identifier(), listings);
        Method offer = Class.forName(IE_VILLAGES + "$ItemListing")
                .getMethod("getOffer", Entity.class, RandomSource.class);
        return convert(listings, listing -> (level, villager, random) -> invoke(offer, listing, villager, random));
    }

    static Int2ObjectMap<List<Trade>> pointBlank(ResourceKey<VillagerProfession> profession)
            throws ReflectiveOperationException {
        Int2ObjectMap<List<Object>> listings = LegacyVillagerTrades.emptyLevels();
        Object event = Class.forName(PB + "event.VillagerTradesEvent")
                .getConstructor(Int2ObjectMap.class, ResourceKey.class).newInstance(listings, profession);
        Class<?> platform = Class.forName(PB + "Platform");
        Class<?> eventBus = Class.forName(PB + "event.EventBus");
        Object bus = getEventBusWithoutClientClasses(platform, eventBus);
        eventBus.getMethod("postEvent", Class.forName(PB + "event.CustomEvent"))
                .invoke(bus, event);
        Method offer = Class.forName(PB + "util.VillagerTradeEntry")
                .getMethod("getOffer", ServerLevel.class, Entity.class, RandomSource.class);
        return convert(listings,
                listing -> (level, villager, random) -> invoke(offer, listing, level, villager, random));
    }

    /**
     * Resolves {@code getInstance().getEventBus()} via {@link MethodHandles#publicLookup()} so the JVM never
     * inspects client-only {@code KeyMapping} method signatures on PointBlank's {@code Platform} interface
     * (which caused {@code NoClassDefFoundError: net/minecraft/client/KeyMapping} via {@code Class.getMethod}
     * on dedicated servers).
     */
    static Object getEventBusWithoutClientClasses(Class<?> platform, Class<?> eventBus)
            throws ReflectiveOperationException {
        try {
            MethodHandles.Lookup lookup = MethodHandles.publicLookup();
            Object instance = lookup
                    .findStatic(platform, "getInstance", MethodType.methodType(platform))
                    .invoke();
            return lookup
                    .findVirtual(platform, "getEventBus", MethodType.methodType(eventBus))
                    .invoke(instance);
        } catch (ReflectiveOperationException e) {
            throw e;
        } catch (Throwable t) {
            if (t instanceof Error err) throw err;
            if (t instanceof RuntimeException rt) throw rt;
            throw new IllegalStateException("Cannot resolve PointBlank EventBus on " + platform.getName(), t);
        }
    }

    static Int2ObjectMap<List<Trade>> convert(Int2ObjectMap<List<Object>> listings, Function<Object, Trade> toTrade) {
        Int2ObjectMap<List<Trade>> trades = LegacyVillagerTrades.emptyLevels();
        listings.int2ObjectEntrySet().forEach(
                entry -> trades.put(entry.getIntKey(), entry.getValue().stream().map(toTrade).toList()));
        return trades;
    }

    private static MerchantOffer invoke(Method offer, Object listing, Object... arguments) {
        try {
            return (MerchantOffer) offer.invoke(listing, arguments);
        } catch (IllegalAccessException | InvocationTargetException e) {
            throw new IllegalStateException("Cannot create an offer from " + listing, e);
        }
    }
}
