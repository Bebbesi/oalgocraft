package com.latexcraft.v3.machine.foundry.client;

import com.latexcraft.ModIds;
import com.latexcraft.v3.machine.foundry.ModFoundryLaminatorV3;
import com.latexcraft.v3.machine.foundry.MoltenFoundryMenu;
import com.latexcraft.v3.machine.foundry.SteelLaminatorMenu;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.client.gui.screens.MenuScreens;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.registries.DependentDeferredRegister;
import net.neoforged.neoforge.registries.DeferredHolder;

/**
 * Isolated client-only screen registration hook for the Molten Latex Foundry and Steel-Rubber
 * Laminator (MC 26.4 {@link DependentDeferredRegister.MenuScreen}).
 *
 * <p>Invoked exclusively on {@code Dist.CLIENT} via {@code ModV3ClientBootstrap}.
 */
public final class FoundryLaminatorClientSetup {
    private static final AtomicBoolean INITIALIZED = new AtomicBoolean(false);

    public static final DependentDeferredRegister.MenuScreen MENU_SCREENS =
            DependentDeferredRegister.createMenuScreens(ModIds.MOD_ID);

    public static final DeferredHolder<MenuScreens.ScreenConstructor<?, ?>, MenuScreens.ScreenConstructor<MoltenFoundryMenu, MoltenFoundryScreen>> MOLTEN_FOUNDRY_SCREEN =
            MENU_SCREENS.registerScreen(ModFoundryLaminatorV3.MOLTEN_LATEX_FOUNDRY_MENU, MoltenFoundryScreen::new);

    public static final DeferredHolder<MenuScreens.ScreenConstructor<?, ?>, MenuScreens.ScreenConstructor<SteelLaminatorMenu, SteelLaminatorScreen>> STEEL_LAMINATOR_SCREEN =
            MENU_SCREENS.registerScreen(ModFoundryLaminatorV3.STEEL_RUBBER_LAMINATOR_MENU, SteelLaminatorScreen::new);

    private FoundryLaminatorClientSetup() {}

    /**
     * Idempotent client initialization entry point wired into {@code ModV3ClientBootstrap}.
     */
    public static void initClient(IEventBus modEventBus) {
        if (modEventBus == null || !INITIALIZED.compareAndSet(false, true)) {
            return;
        }
        MENU_SCREENS.register(modEventBus);
    }
}
