package com.latexcraft.v3.weapon.tactical.client;

import com.latexcraft.v3.weapon.tactical.ElastomerGrappleHookEntity;
import com.latexcraft.v3.weapon.tactical.ModTacticalGearV3;
import com.latexcraft.v3.weapon.tactical.TacticalGearIds;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.registries.DependentDeferredRegister;
import net.neoforged.neoforge.registries.DeferredHolder;

/**
 * Client-only V3 bootstrap module registering the 3D grappling hook tether entity renderer.
 *
 * <p>Strictly isolated inside {@code com.latexcraft.v3.weapon.tactical.client} so dedicated servers
 * never touch client rendering classes. Wired via {@code tools/v3_fragments/lc2_wpn_tools_shields.json}.
 */
public final class ModTacticalGearClientV3 {

    private static final AtomicBoolean INITIALIZED = new AtomicBoolean(false);

    public static final DependentDeferredRegister.EntityRenderers ENTITY_RENDERERS =
            DependentDeferredRegister.createEntityRenderers(TacticalGearIds.MOD_ID);

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<ElastomerGrappleHookEntity>>
            ELASTOMER_GRAPPLE_HOOK_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModTacticalGearV3.ELASTOMER_GRAPPLE_HOOK_ENTITY,
                    ElastomerGrappleHookRenderer::new
            );

    private ModTacticalGearClientV3() {}

    /** Idempotently attaches Tactical Gear V3 client renderers on {@code Dist.CLIENT}. */
    public static void initClient(IEventBus modEventBus) {
        if (modEventBus == null || !INITIALIZED.compareAndSet(false, true)) {
            return;
        }
        ENTITY_RENDERERS.register(modEventBus);
    }
}
