package com.latexcraft.v2.decor.client;

import com.latexcraft.v2.decor.DecorSeatEntity;
import com.latexcraft.v2.decor.ModInteractiveDecorV4;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.NoopRenderer;
import net.minecraft.world.entity.EntityType;
import net.neoforged.neoforge.client.registries.DependentDeferredRegister;
import net.neoforged.neoforge.registries.DeferredHolder;

/**
 * Client-only invisible no-op renderer for {@link DecorSeatEntity}.
 *
 * <p>Kept strictly inside {@code com.latexcraft.v2.decor.client} for dedicated-server side safety.
 * Extends MC 26.4 {@link NoopRenderer} so zero geometry draw calls or per-frame allocations occur
 * for active furniture seats.
 */
public final class DecorSeatRenderer extends NoopRenderer<DecorSeatEntity> {

    public DecorSeatRenderer(EntityRendererProvider.Context context) {
        super(context);
    }

    /** Convenience hook for registering {@link DecorSeatRenderer} on NeoForge 26.4 EntityRenderers register. */
    public static void register(DependentDeferredRegister.EntityRenderers entityRenderers) {
        DeferredHolder<EntityType<?>, EntityType<DecorSeatEntity>> seatHolder =
                ModInteractiveDecorV4.getSeatEntityType();
        if (entityRenderers != null && seatHolder != null) {
            entityRenderers.registerRenderer(seatHolder, DecorSeatRenderer::new);
        }
    }
}
