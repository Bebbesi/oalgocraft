package com.latexcraft.machine.client;

import com.latexcraft.ModIds;
import com.latexcraft.machine.MachineRegistry;
import net.minecraft.client.gui.screens.MenuScreens;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.registries.DependentDeferredRegister;
import net.neoforged.neoforge.registries.DeferredHolder;

/**
 * Isolated client-only screen registration hook for the Vulcanizer workstation.
 *
 * <p>Kept strictly separate from {@link MachineRegistry} so dedicated servers never load
 * {@link VulcanizerScreen} or any {@code net.minecraft.client.*} classes.
 *
 * <p>Call {@link #init(IEventBus)} from client-only setup ({@code LatexClientSetup} or a
 * {@code Dist.CLIENT} mod constructor).
 */
public final class MachineClientSetup {
    public static final DependentDeferredRegister.MenuScreen MENU_SCREENS =
            DependentDeferredRegister.createMenuScreens(ModIds.MOD_ID);

    public static final DeferredHolder<MenuScreens.ScreenConstructor<?, ?>, MenuScreens.ScreenConstructor<com.latexcraft.machine.VulcanizerMenu, VulcanizerScreen>> VULCANIZER_SCREEN =
            MENU_SCREENS.registerScreen(MachineRegistry.VULCANIZER_MENU, VulcanizerScreen::new);

    private MachineClientSetup() {}

    /**
     * Attaches the client-only {@link DependentDeferredRegister.MenuScreen} to the mod event bus.
     */
    public static void init(IEventBus modEventBus) {
        MENU_SCREENS.register(modEventBus);
    }
}
