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
 * Standalone Wave v1.0.65 registry module for Boss 7 &amp; Boss 8 Relic Charms (completing 8/8
 * Boss Relic Charms):
 * <ul>
 *   <li>{@code latexcraft:behemoth_hadal_gill_charm} — Permanent Water Breathing, Dolphin's Grace
 *       underwater, liquid-latex swim boost, and Mining Fatigue immunity/cleanse.</li>
 *   <li>{@code latexcraft:matriarch_prism_focus_charm} — Permanent Haste II, underground Night
 *       Vision, and periodic 12-second Absorption shield refresh.</li>
 * </ul>
 *
 * <p>Strictly server-safe: zero client imports, zero direct Curios API bytecode references, and
 * zero shared-file edits. Call {@link #register(DeferredRegister.Items)} during mod initialization
 * to register both charms and attach {@link BossCharmEventsV7} idempotently.
 */
public final class ModBossCharmsV7 {

    public static final String MOD_ID = ModIdsV2.MOD_ID;

    public static final String BEHEMOTH_HADAL_GILL_CHARM_ID = "behemoth_hadal_gill_charm";
    public static final String MATRIARCH_PRISM_FOCUS_CHARM_ID = "matriarch_prism_focus_charm";

    public static final List<String> CHARM_IDS = List.of(
            BEHEMOTH_HADAL_GILL_CHARM_ID,
            MATRIARCH_PRISM_FOCUS_CHARM_ID
    );

    public static final Map<String, String> CHARM_TO_TROPHY_ID = Map.of(
            BEHEMOTH_HADAL_GILL_CHARM_ID, ModBossTrophiesV6.BEHEMOTH_ABYSSAL_FANG_ID,
            MATRIARCH_PRISM_FOCUS_CHARM_ID, ModBossTrophiesV6.MATRIARCH_PRISMATIC_CROWN_ID
    );

    private static volatile @Nullable RegisteredBossCharmsV7 registered;

    private ModBossCharmsV7() {}

    public static RegisteredBossCharmsV7 register(DeferredRegister.Items items) {
        Objects.requireNonNull(items, "items DeferredRegister must not be null");

        DeferredItem<BossRelicCharmV7Item> behemothGill = items.registerItem(
                BEHEMOTH_HADAL_GILL_CHARM_ID,
                props -> new BossRelicCharmV7Item(props, BossRelicCharmV7Type.BEHEMOTH_HADAL_GILL_CHARM),
                BossRelicCharmV7Item::applyProperties
        );
        DeferredItem<BossRelicCharmV7Item> matriarchFocus = items.registerItem(
                MATRIARCH_PRISM_FOCUS_CHARM_ID,
                props -> new BossRelicCharmV7Item(props, BossRelicCharmV7Type.MATRIARCH_PRISM_FOCUS_CHARM),
                BossRelicCharmV7Item::applyProperties
        );

        registerEvents(NeoForge.EVENT_BUS);

        RegisteredBossCharmsV7 bundle = new RegisteredBossCharmsV7(behemothGill, matriarchFocus);
        registered = bundle;
        return bundle;
    }

    public static void registerEvents(IEventBus gameEventBus) {
        BossCharmEventsV7.register(gameEventBus);
    }

    public static @Nullable RegisteredBossCharmsV7 getRegistered() {
        return registered;
    }

    public record RegisteredBossCharmsV7(
            DeferredItem<BossRelicCharmV7Item> behemothHadalGillCharm,
            DeferredItem<BossRelicCharmV7Item> matriarchPrismFocusCharm
    ) {
        public List<DeferredItem<BossRelicCharmV7Item>> asList() {
            return List.of(behemothHadalGillCharm, matriarchPrismFocusCharm);
        }
    }
}
