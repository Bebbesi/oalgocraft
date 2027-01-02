package com.latexcraft.v3.machine.refinery.client;

import com.latexcraft.v3.machine.refinery.CuringAutoclaveBlockEntity;
import com.latexcraft.v3.machine.refinery.CuringAutoclaveMenu;
import com.latexcraft.v3.machine.refinery.PolymerCentrifugeBlockEntity;
import com.latexcraft.v3.machine.refinery.PolymerCentrifugeMenu;
import com.latexcraft.v3.machine.refinery.RefineryIds;
import com.latexcraft.v3.machine.refinery.RefineryMachinesV3;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.client.gui.screens.MenuScreens;
import net.minecraft.client.renderer.blockentity.BlockEntityRendererProvider;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.registries.DependentDeferredRegister;
import net.neoforged.neoforge.registries.DeferredHolder;

/**
 * Isolated client-only registration for the LatexCraft V3 Refinery screens and 3D BlockEntityRenderers.
 *
 * <p>Invoked strictly inside {@code FMLEnvironment.getDist().isClient()} by {@code ModV3ClientBootstrap}.
 */
public final class RefineryMachinesClientV3 {
    private static final AtomicBoolean INITIALIZED = new AtomicBoolean(false);

    public static final DependentDeferredRegister.MenuScreen MENU_SCREENS =
            DependentDeferredRegister.createMenuScreens(RefineryIds.MOD_ID);

    public static final DependentDeferredRegister.BlockEntityRenderers BLOCK_ENTITY_RENDERERS =
            DependentDeferredRegister.createBlockEntityRenderers(RefineryIds.MOD_ID);

    public static final DeferredHolder<
            MenuScreens.ScreenConstructor<?, ?>,
            MenuScreens.ScreenConstructor<PolymerCentrifugeMenu, PolymerCentrifugeScreen>>
            POLYMER_CENTRIFUGE_SCREEN = MENU_SCREENS.registerScreen(
                    RefineryMachinesV3.POLYMER_CENTRIFUGE_MENU,
                    PolymerCentrifugeScreen::new
            );

    public static final DeferredHolder<
            MenuScreens.ScreenConstructor<?, ?>,
            MenuScreens.ScreenConstructor<CuringAutoclaveMenu, CuringAutoclaveScreen>>
            CURING_AUTOCLAVE_SCREEN = MENU_SCREENS.registerScreen(
                    RefineryMachinesV3.CURING_AUTOCLAVE_MENU,
                    CuringAutoclaveScreen::new
            );

    public static final DeferredHolder<
            BlockEntityRendererProvider<?, ?>,
            BlockEntityRendererProvider<PolymerCentrifugeBlockEntity, PolymerCentrifugeBlockEntityRenderer.CentrifugeRenderState>>
            POLYMER_CENTRIFUGE_BER = BLOCK_ENTITY_RENDERERS.registerRenderer(
                    RefineryMachinesV3.POLYMER_CENTRIFUGE_BE,
                    PolymerCentrifugeBlockEntityRenderer::new
            );

    public static final DeferredHolder<
            BlockEntityRendererProvider<?, ?>,
            BlockEntityRendererProvider<CuringAutoclaveBlockEntity, CuringAutoclaveBlockEntityRenderer.AutoclaveRenderState>>
            CURING_AUTOCLAVE_BER = BLOCK_ENTITY_RENDERERS.registerRenderer(
                    RefineryMachinesV3.CURING_AUTOCLAVE_BE,
                    CuringAutoclaveBlockEntityRenderer::new
            );

    private RefineryMachinesClientV3() {}

    /**
     * Idempotent client initialization hook wired by {@code ModV3ClientBootstrap}.
     */
    public static void initClient(IEventBus modEventBus) {
        if (modEventBus == null || !INITIALIZED.compareAndSet(false, true)) {
            return;
        }
        MENU_SCREENS.register(modEventBus);
        BLOCK_ENTITY_RENDERERS.register(modEventBus);
    }
}
