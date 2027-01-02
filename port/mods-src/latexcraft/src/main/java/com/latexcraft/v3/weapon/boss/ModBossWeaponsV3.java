package com.latexcraft.v3.weapon.boss;

import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.world.item.Item;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;
import org.jetbrains.annotations.Nullable;

/**
 * Exclusive Wave 2 V3 DeferredRegister bootstrap for all **6 Endgame Giant-Boss Signature
 * Weapons** forged from the 6 Wave 2 Giant-Boss cores + {@code aether_elastomer_ingot}.
 *
 * <p>Wired deterministically by {@code ModV3Bootstrap} via
 * {@code tools/v3_fragments/lc2_wpn_boss_tier.json} ({@code order: 70}). Strictly
 * dedicated-server safe (zero client references).
 */
public final class ModBossWeaponsV3 {

    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(BossWeaponIdsV3.MOD_ID);

    public static final DeferredItem<LeviathanMagmaCleaverItem> LEVIATHAN_MAGMA_CLEAVER =
            ITEMS.registerItem(
                    BossWeaponIdsV3.LEVIATHAN_MAGMA_CLEAVER,
                    LeviathanMagmaCleaverItem::new,
                    LeviathanMagmaCleaverItem::applyProperties
            );

    public static final DeferredItem<InquisitorJudgmentHalberdItem> INQUISITOR_JUDGMENT_HALBERD =
            ITEMS.registerItem(
                    BossWeaponIdsV3.INQUISITOR_JUDGMENT_HALBERD,
                    InquisitorJudgmentHalberdItem::new,
                    InquisitorJudgmentHalberdItem::applyProperties
            );

    public static final DeferredItem<KrakenAbyssalScepterItem> KRAKEN_ABYSSAL_SCEPTER =
            ITEMS.registerItem(
                    BossWeaponIdsV3.KRAKEN_ABYSSAL_SCEPTER,
                    KrakenAbyssalScepterItem::new,
                    KrakenAbyssalScepterItem::applyProperties
            );

    public static final DeferredItem<JuggernautPilebunkerGauntletItem> JUGGERNAUT_PILEBUNKER_GAUNTLET =
            ITEMS.registerItem(
                    BossWeaponIdsV3.JUGGERNAUT_PILEBUNKER_GAUNTLET,
                    JuggernautPilebunkerGauntletItem::new,
                    JuggernautPilebunkerGauntletItem::applyProperties
            );

    public static final DeferredItem<SeraphPrismaticLanceItem> SERAPH_PRISMATIC_LANCE =
            ITEMS.registerItem(
                    BossWeaponIdsV3.SERAPH_PRISMATIC_LANCE,
                    SeraphPrismaticLanceItem::new,
                    SeraphPrismaticLanceItem::applyProperties
            );

    public static final DeferredItem<GoomotherHiveBladeItem> GOOMOTHER_HIVE_BLADE =
            ITEMS.registerItem(
                    BossWeaponIdsV3.GOOMOTHER_HIVE_BLADE,
                    GoomotherHiveBladeItem::new,
                    GoomotherHiveBladeItem::applyProperties
            );

    public static final List<DeferredItem<? extends BossWeaponV3BaseItem>> ALL_ITEMS = List.of(
            LEVIATHAN_MAGMA_CLEAVER,
            INQUISITOR_JUDGMENT_HALBERD,
            KRAKEN_ABYSSAL_SCEPTER,
            JUGGERNAUT_PILEBUNKER_GAUNTLET,
            SERAPH_PRISMATIC_LANCE,
            GOOMOTHER_HIVE_BLADE
    );

    public static final Map<String, DeferredItem<? extends Item>> ITEMS_BY_ID;

    static {
        Map<String, DeferredItem<? extends Item>> map = new LinkedHashMap<>();
        map.put(BossWeaponIdsV3.LEVIATHAN_MAGMA_CLEAVER, LEVIATHAN_MAGMA_CLEAVER);
        map.put(BossWeaponIdsV3.INQUISITOR_JUDGMENT_HALBERD, INQUISITOR_JUDGMENT_HALBERD);
        map.put(BossWeaponIdsV3.KRAKEN_ABYSSAL_SCEPTER, KRAKEN_ABYSSAL_SCEPTER);
        map.put(BossWeaponIdsV3.JUGGERNAUT_PILEBUNKER_GAUNTLET, JUGGERNAUT_PILEBUNKER_GAUNTLET);
        map.put(BossWeaponIdsV3.SERAPH_PRISMATIC_LANCE, SERAPH_PRISMATIC_LANCE);
        map.put(BossWeaponIdsV3.GOOMOTHER_HIVE_BLADE, GOOMOTHER_HIVE_BLADE);
        ITEMS_BY_ID = Collections.unmodifiableMap(map);
    }

    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);

    private ModBossWeaponsV3() {}

    /** Ensures static DeferredRegister entries are initialized cleanly. */
    public static void init() {}

    /** Idempotently attaches {@link #ITEMS} to the mod event bus. */
    public static void register(IEventBus modEventBus) {
        if (modEventBus != null && REGISTERED.compareAndSet(false, true)) {
            ITEMS.register(modEventBus);
        }
    }

    public static @Nullable DeferredItem<? extends Item> getItem(String id) {
        return ITEMS_BY_ID.get(id);
    }
}
