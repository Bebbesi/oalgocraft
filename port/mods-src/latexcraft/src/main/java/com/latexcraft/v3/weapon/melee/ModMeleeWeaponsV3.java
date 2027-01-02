package com.latexcraft.v3.weapon.melee;

import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.world.item.Item;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * V3 Registry &amp; bootstrap module for the 5 Wave 2 heavy latex/rubber-steel/molten melee weapons:
 * <ul>
 *   <li>{@code latexcraft:v3_molten_latex_flail}</li>
 *   <li>{@code latexcraft:v3_rubber_steel_greatsword}</li>
 *   <li>{@code latexcraft:v3_fanatic_censer_scythe}</li>
 *   <li>{@code latexcraft:v3_elastic_shock_hammer}</li>
 *   <li>{@code latexcraft:v3_pressurized_latex_sawblade}</li>
 * </ul>
 *
 * <p>Wired deterministically by {@code ModV3Bootstrap} via {@code tools/v3_fragments/lc2_wpn_melee.json}.
 * Strictly dedicated-server safe (zero client references).
 */
public final class ModMeleeWeaponsV3 {

    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(MeleeWeaponsV3Ids.MOD_ID);

    public static final DeferredItem<MoltenLatexFlailItem> MOLTEN_LATEX_FLAIL =
            ITEMS.registerItem(
                    MeleeWeaponsV3Ids.MOLTEN_LATEX_FLAIL,
                    MoltenLatexFlailItem::new,
                    MoltenLatexFlailItem::applyProperties
            );

    public static final DeferredItem<RubberSteelGreatswordItem> RUBBER_STEEL_GREATSWORD =
            ITEMS.registerItem(
                    MeleeWeaponsV3Ids.RUBBER_STEEL_GREATSWORD,
                    RubberSteelGreatswordItem::new,
                    RubberSteelGreatswordItem::applyProperties
            );

    public static final DeferredItem<FanaticCenserScytheItem> FANATIC_CENSER_SCYTHE =
            ITEMS.registerItem(
                    MeleeWeaponsV3Ids.FANATIC_CENSER_SCYTHE,
                    FanaticCenserScytheItem::new,
                    FanaticCenserScytheItem::applyProperties
            );

    public static final DeferredItem<ElasticShockHammerItem> ELASTIC_SHOCK_HAMMER =
            ITEMS.registerItem(
                    MeleeWeaponsV3Ids.ELASTIC_SHOCK_HAMMER,
                    ElasticShockHammerItem::new,
                    ElasticShockHammerItem::applyProperties
            );

    public static final DeferredItem<PressurizedLatexSawbladeItem> PRESSURIZED_LATEX_SAWBLADE =
            ITEMS.registerItem(
                    MeleeWeaponsV3Ids.PRESSURIZED_LATEX_SAWBLADE,
                    PressurizedLatexSawbladeItem::new,
                    PressurizedLatexSawbladeItem::applyProperties
            );

    public static final Map<String, DeferredItem<? extends Item>> WEAPONS_BY_ID;

    private static final AtomicBoolean MOD_BUS_REGISTERED = new AtomicBoolean(false);

    static {
        Map<String, DeferredItem<? extends Item>> map = new LinkedHashMap<>();
        map.put(MeleeWeaponsV3Ids.MOLTEN_LATEX_FLAIL, MOLTEN_LATEX_FLAIL);
        map.put(MeleeWeaponsV3Ids.RUBBER_STEEL_GREATSWORD, RUBBER_STEEL_GREATSWORD);
        map.put(MeleeWeaponsV3Ids.FANATIC_CENSER_SCYTHE, FANATIC_CENSER_SCYTHE);
        map.put(MeleeWeaponsV3Ids.ELASTIC_SHOCK_HAMMER, ELASTIC_SHOCK_HAMMER);
        map.put(MeleeWeaponsV3Ids.PRESSURIZED_LATEX_SAWBLADE, PRESSURIZED_LATEX_SAWBLADE);
        WEAPONS_BY_ID = Collections.unmodifiableMap(map);
    }

    private ModMeleeWeaponsV3() {}

    /** Idempotently attaches {@link #ITEMS} to the mod event bus. */
    public static void register(IEventBus modEventBus) {
        if (modEventBus == null || !MOD_BUS_REGISTERED.compareAndSet(false, true)) {
            return;
        }
        ITEMS.register(modEventBus);
    }

    /** Idempotently attaches game-bus combat &amp; Overdrive Rev listeners to {@code NeoForge.EVENT_BUS}. */
    public static void registerGameEvents(IEventBus gameEventBus) {
        MeleeWeaponsV3Events.register(gameEventBus);
    }
}
