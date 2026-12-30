package com.latexcraft.v2.relic;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.mob.v3.ModBossTrophiesV3;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.common.NeoForge;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;
import org.jspecify.annotations.Nullable;

/**
 * Standalone Wave v1.0.62 (Track L) registry module for LatexCraft's 4 craftable Boss Relic Charms.
 *
 * <p>Kept strictly standalone and common-safe (zero client imports, zero shared-file edits):
 * call {@link #register(DeferredRegister.Items)} from mod bootstrap to wire all 4 fireproof
 * {@code Rarity.EPIC} charm items and attach {@link BossCharmEventsV4} idempotently to
 * {@link NeoForge#EVENT_BUS}:
 * <ul>
 *   <li>{@code latexcraft:abyssal_tide_amulet} — Water Breathing + Dolphin's Grace in water/latex</li>
 *   <li>{@code latexcraft:broodmother_chitin_sigil} — Night Vision below Y=56 + Poison/Slowness immunity</li>
 *   <li>{@code latexcraft:architect_kinetic_capacitor} — Speed I + 50% fall damage reduction</li>
 *   <li>{@code latexcraft:seraph_radiant_signet} — Fire Resistance + Regeneration I below 50% HP</li>
 * </ul>
 */
public final class ModBossCharmsV4 {
    public static final String MOD_ID = ModIdsV2.MOD_ID;

    public static final String ABYSSAL_TIDE_AMULET_ID = "abyssal_tide_amulet";
    public static final String BROODMOTHER_CHITIN_SIGIL_ID = "broodmother_chitin_sigil";
    public static final String ARCHITECT_KINETIC_CAPACITOR_ID = "architect_kinetic_capacitor";
    public static final String SERAPH_RADIANT_SIGNET_ID = "seraph_radiant_signet";

    /** Canonical ordered list of all 4 Wave v1.0.62 Boss Relic Charm IDs (bootstrap-free). */
    public static final List<String> CHARM_IDS = List.of(
            ABYSSAL_TIDE_AMULET_ID,
            BROODMOTHER_CHITIN_SIGIL_ID,
            ARCHITECT_KINETIC_CAPACITOR_ID,
            SERAPH_RADIANT_SIGNET_ID
    );

    /** Canonical mapping from each Boss Relic Charm ID to its source Track E Boss Trophy ID. */
    public static final Map<String, String> CHARM_TO_TROPHY_ID = Map.of(
            ABYSSAL_TIDE_AMULET_ID, ModBossTrophiesV3.SOVEREIGN_ABYSSAL_CROWN_ID,
            BROODMOTHER_CHITIN_SIGIL_ID, ModBossTrophiesV3.BROODMOTHER_CRYSTAL_HEART_ID,
            ARCHITECT_KINETIC_CAPACITOR_ID, ModBossTrophiesV3.ARCHITECT_PRIME_CORE_ID,
            SERAPH_RADIANT_SIGNET_ID, ModBossTrophiesV3.CRIMSON_SERAPH_HALO_ID
    );

    private static volatile @Nullable RegisteredBossCharms registered;

    private ModBossCharmsV4() {}

    /**
     * Registers all 4 Boss Relic Charm items into the caller-supplied {@link DeferredRegister.Items}
     * and idempotently wires {@link BossCharmEventsV4} onto {@link NeoForge#EVENT_BUS}.
     */
    public static RegisteredBossCharms register(DeferredRegister.Items items) {
        Objects.requireNonNull(items, "items DeferredRegister must not be null");

        DeferredItem<BossRelicCharmItem> abyssalTideAmulet = items.registerItem(
                ABYSSAL_TIDE_AMULET_ID,
                props -> new BossRelicCharmItem(props, BossRelicCharmType.ABYSSAL_TIDE_AMULET),
                BossRelicCharmItem::applyProperties
        );
        DeferredItem<BossRelicCharmItem> broodmotherChitinSigil = items.registerItem(
                BROODMOTHER_CHITIN_SIGIL_ID,
                props -> new BossRelicCharmItem(props, BossRelicCharmType.BROODMOTHER_CHITIN_SIGIL),
                BossRelicCharmItem::applyProperties
        );
        DeferredItem<BossRelicCharmItem> architectKineticCapacitor = items.registerItem(
                ARCHITECT_KINETIC_CAPACITOR_ID,
                props -> new BossRelicCharmItem(props, BossRelicCharmType.ARCHITECT_KINETIC_CAPACITOR),
                BossRelicCharmItem::applyProperties
        );
        DeferredItem<BossRelicCharmItem> seraphRadiantSignet = items.registerItem(
                SERAPH_RADIANT_SIGNET_ID,
                props -> new BossRelicCharmItem(props, BossRelicCharmType.SERAPH_RADIANT_SIGNET),
                BossRelicCharmItem::applyProperties
        );

        registerEvents(NeoForge.EVENT_BUS);

        RegisteredBossCharms bundle = new RegisteredBossCharms(
                abyssalTideAmulet,
                broodmotherChitinSigil,
                architectKineticCapacitor,
                seraphRadiantSignet
        );
        registered = bundle;
        return bundle;
    }

    /** Idempotently attaches {@link BossCharmEventsV4} onto the supplied NeoForge game event bus. */
    public static void registerEvents(IEventBus gameEventBus) {
        BossCharmEventsV4.register(gameEventBus);
    }

    /** Returns the registered charm holder bundle, or {@code null} if not yet wired. */
    public static @Nullable RegisteredBossCharms getRegistered() {
        return registered;
    }

    /** Complete holder bundle returned by {@link #register(DeferredRegister.Items)}. */
    public record RegisteredBossCharms(
            DeferredItem<BossRelicCharmItem> abyssalTideAmulet,
            DeferredItem<BossRelicCharmItem> broodmotherChitinSigil,
            DeferredItem<BossRelicCharmItem> architectKineticCapacitor,
            DeferredItem<BossRelicCharmItem> seraphRadiantSignet
    ) {
        public List<DeferredItem<BossRelicCharmItem>> asList() {
            return List.of(
                    abyssalTideAmulet,
                    broodmotherChitinSigil,
                    architectKineticCapacitor,
                    seraphRadiantSignet
            );
        }
    }
}
