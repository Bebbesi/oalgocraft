package com.latexcraft.v3.machine.synthesis.client;

import com.latexcraft.v3.machine.synthesis.BioResinSynthesizerMenu;
import com.latexcraft.v3.machine.synthesis.LatexSteelInfuserMenu;
import com.latexcraft.v3.machine.synthesis.ModSynthesisMachinesV3;
import com.latexcraft.v3.machine.synthesis.SynthesisIdsV3;
import com.latexcraft.v3.machine.synthesis.VacuumLatexCondenserMenu;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.client.gui.screens.MenuScreens;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.registries.DependentDeferredRegister;
import net.neoforged.neoforge.registries.DeferredHolder;

/**
 * Isolated client-only screen registration hook for all 3 Wave 1 V3 Synthesis Machines.
 *
 * <p>Kept strictly inside {@code .client} so dedicated servers never load any
 * {@code net.minecraft.client.*} classes.
 */
public final class ModSynthesisMachinesClientV3 {
    public static final DependentDeferredRegister.MenuScreen MENU_SCREENS =
            DependentDeferredRegister.createMenuScreens(SynthesisIdsV3.MOD_ID);

    public static final DeferredHolder<MenuScreens.ScreenConstructor<?, ?>,
            MenuScreens.ScreenConstructor<BioResinSynthesizerMenu, BioResinSynthesizerScreen>>
            BIO_RESIN_SYNTHESIZER_SCREEN = MENU_SCREENS.registerScreen(
                    ModSynthesisMachinesV3.BIO_RESIN_SYNTHESIZER_MENU,
                    BioResinSynthesizerScreen::new
            );

    public static final DeferredHolder<MenuScreens.ScreenConstructor<?, ?>,
            MenuScreens.ScreenConstructor<LatexSteelInfuserMenu, LatexSteelInfuserScreen>>
            LATEX_STEEL_INFUSER_SCREEN = MENU_SCREENS.registerScreen(
                    ModSynthesisMachinesV3.LATEX_STEEL_INFUSER_MENU,
                    LatexSteelInfuserScreen::new
            );

    public static final DeferredHolder<MenuScreens.ScreenConstructor<?, ?>,
            MenuScreens.ScreenConstructor<VacuumLatexCondenserMenu, VacuumLatexCondenserScreen>>
            VACUUM_LATEX_CONDENSER_SCREEN = MENU_SCREENS.registerScreen(
                    ModSynthesisMachinesV3.VACUUM_LATEX_CONDENSER_MENU,
                    VacuumLatexCondenserScreen::new
            );

    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);

    private ModSynthesisMachinesClientV3() {}

    /** Registers all 3 client-only machine screens onto the mod event bus (idempotent). */
    public static void registerClient(IEventBus modEventBus) {
        if (modEventBus == null || !REGISTERED.compareAndSet(false, true)) {
            return;
        }
        MENU_SCREENS.register(modEventBus);
    }

    /** Canonical V3 client bootstrap entrypoint matching {@code V3_FRAGMENT_SCHEMA.md}. */
    public static void initClient(IEventBus modEventBus) {
        registerClient(modEventBus);
    }

    /** Alias matching {@code init(IEventBus)} conventions. */
    public static void init(IEventBus modEventBus) {
        registerClient(modEventBus);
    }
}
