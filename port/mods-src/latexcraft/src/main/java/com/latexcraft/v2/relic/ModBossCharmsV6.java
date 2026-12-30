package com.latexcraft.v2.relic;

import com.latexcraft.v2.ModIdsV2;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.common.NeoForge;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;
import org.jspecify.annotations.Nullable;

/**
 * Standalone Wave v1.0.64 registry module for Boss 5 &amp; Boss 6 Relic Charms:
 * <ul>
 *   <li>{@code latexcraft:empress_velvet_veil_charm} — Nocturnal Night Vision, full fall-damage
 *       negation, and amethyst aura.</li>
 *   <li>{@code latexcraft:colossus_magma_core_charm} — Fire/lava immunity, 80% knockback
 *       resistance, and burning melee retaliation.</li>
 * </ul>
 *
 * <p>Strictly server-safe: zero client imports, zero direct Curios bytecode references, and zero
 * shared-file edits. Call {@link #register(DeferredRegister.Items)} during mod initialization to
 * register both charms and attach {@link BossCharmEventsV6} idempotently.
 */
public final class ModBossCharmsV6 {

    public static final String MOD_ID = ModIdsV2.MOD_ID;

    public static final String EMPRESS_VELVET_VEIL_CHARM_ID = "empress_velvet_veil_charm";
    public static final String COLOSSUS_MAGMA_CORE_CHARM_ID = "colossus_magma_core_charm";

    public static final List<String> CHARM_IDS = List.of(
            EMPRESS_VELVET_VEIL_CHARM_ID,
            COLOSSUS_MAGMA_CORE_CHARM_ID
    );

    public static final Map<String, String> CHARM_TO_TROPHY_ID = Map.of(
            EMPRESS_VELVET_VEIL_CHARM_ID, "empress_obsidian_diadem",
            COLOSSUS_MAGMA_CORE_CHARM_ID, "colossus_vulcan_heart"
    );

    private static volatile @Nullable RegisteredBossCharmsV6 registered;

    private ModBossCharmsV6() {}

    public static RegisteredBossCharmsV6 register(DeferredRegister.Items items) {
        Objects.requireNonNull(items, "items DeferredRegister must not be null");

        DeferredItem<BossRelicCharmV6Item> empressVeil = items.registerItem(
                EMPRESS_VELVET_VEIL_CHARM_ID,
                props -> new BossRelicCharmV6Item(props, BossRelicCharmV6Type.EMPRESS_VELVET_VEIL_CHARM),
                BossRelicCharmV6Item::applyProperties
        );
        DeferredItem<BossRelicCharmV6Item> colossusCore = items.registerItem(
                COLOSSUS_MAGMA_CORE_CHARM_ID,
                props -> new BossRelicCharmV6Item(props, BossRelicCharmV6Type.COLOSSUS_MAGMA_CORE_CHARM),
                BossRelicCharmV6Item::applyProperties
        );

        registerEvents(NeoForge.EVENT_BUS);

        RegisteredBossCharmsV6 bundle = new RegisteredBossCharmsV6(empressVeil, colossusCore);
        registered = bundle;
        return bundle;
    }

    public static void registerEvents(IEventBus gameEventBus) {
        BossCharmEventsV6.register(gameEventBus);
    }

    public static @Nullable RegisteredBossCharmsV6 getRegistered() {
        return registered;
    }

    public record RegisteredBossCharmsV6(
            DeferredItem<BossRelicCharmV6Item> empressVelvetVeilCharm,
            DeferredItem<BossRelicCharmV6Item> colossusMagmaCoreCharm
    ) {
        public List<DeferredItem<BossRelicCharmV6Item>> asList() {
            return List.of(empressVelvetVeilCharm, colossusMagmaCoreCharm);
        }
    }
}
