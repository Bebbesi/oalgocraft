package com.latexcraft.v3.machine.vulcanizer.client;

import com.latexcraft.v3.machine.vulcanizer.IndustrialVulcanizerMenu;
import com.latexcraft.v3.machine.vulcanizer.ModVulcanizerExtruderV3;
import com.latexcraft.v3.machine.vulcanizer.PolymerExtruderMenu;
import com.latexcraft.v3.machine.vulcanizer.VulcanizerExtruderIds;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.client.gui.screens.MenuScreens;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.registries.DependentDeferredRegister;
import net.neoforged.neoforge.registries.DeferredHolder;

/**
 * Isolated client-only screen registration hook for the V3 Industrial Vulcanizer and
 * High-Pressure Polymer Extruder.
 *
 * <p>Call {@link #initClient(IEventBus)} strictly behind a {@code Dist.CLIENT} guard from
 * {@code ModV3ClientBootstrap}.
 */
public final class VulcanizerExtruderClientSetup {
    private static final AtomicBoolean INITIALIZED = new AtomicBoolean(false);

    public static final DependentDeferredRegister.MenuScreen MENU_SCREENS =
            DependentDeferredRegister.createMenuScreens(VulcanizerExtruderIds.MOD_ID);

    public static final DeferredHolder<MenuScreens.ScreenConstructor<?, ?>,
            MenuScreens.ScreenConstructor<IndustrialVulcanizerMenu, IndustrialVulcanizerScreen>>
            INDUSTRIAL_VULCANIZER_SCREEN = MENU_SCREENS.registerScreen(
                    ModVulcanizerExtruderV3.INDUSTRIAL_VULCANIZER_MENU,
                    IndustrialVulcanizerScreen::new
            );

    public static final DeferredHolder<MenuScreens.ScreenConstructor<?, ?>,
            MenuScreens.ScreenConstructor<PolymerExtruderMenu, PolymerExtruderScreen>>
            POLYMER_EXTRUDER_SCREEN = MENU_SCREENS.registerScreen(
                    ModVulcanizerExtruderV3.POLYMER_EXTRUDER_MENU,
                    PolymerExtruderScreen::new
            );

    private VulcanizerExtruderClientSetup() {}

    public static void initClient(IEventBus modEventBus) {
        if (modEventBus == null || !INITIALIZED.compareAndSet(false, true)) {
            return;
        }
        MENU_SCREENS.register(modEventBus);
    }

    public static boolean isInitialized() {
        return INITIALIZED.get();
    }
}
