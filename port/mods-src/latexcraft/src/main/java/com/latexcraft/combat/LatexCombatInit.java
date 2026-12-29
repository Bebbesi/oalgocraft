package com.latexcraft.combat;

import java.util.concurrent.atomic.AtomicBoolean;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.common.NeoForge;

/**
 * Entry point wiring LatexCraft's Wave-2 combat synergies onto {@link NeoForge#EVENT_BUS}.
 *
 * <p>Dedicated-server safe (zero client-only references) and idempotent so repeated calls from
 * {@code ModRegistries.registerAll(IEventBus)} or {@code LatexCraft} never double-register
 * listeners.
 */
public final class LatexCombatInit {
    private static final AtomicBoolean INITIALIZED = new AtomicBoolean(false);

    private LatexCombatInit() {}

    /**
     * Registers {@link LatexCombatSynergyHandler} on {@link NeoForge#EVENT_BUS}. Idempotent.
     */
    public static void init() {
        register(NeoForge.EVENT_BUS);
    }

    /**
     * Registers {@link LatexCombatSynergyHandler} on the supplied game {@link IEventBus}.
     * Idempotent.
     */
    public static void register(IEventBus gameEventBus) {
        if (gameEventBus == null || !INITIALIZED.compareAndSet(false, true)) {
            return;
        }
        LatexCombatSynergyHandler.registerListeners(gameEventBus);
    }

    /** Returns {@code true} once combat synergy listeners have been registered. */
    public static boolean isInitialized() {
        return INITIALIZED.get();
    }
}
