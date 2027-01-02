package com.latexcraft.v3.weapon.ranged.client;

import com.latexcraft.v3.weapon.ranged.AbyssalBiolumTridentEntity;
import com.latexcraft.v3.weapon.ranged.ModRangedWeaponsV3;
import com.latexcraft.v3.weapon.ranged.MoltenCoreGlobProjectileEntity;
import com.latexcraft.v3.weapon.ranged.PressurizedBoltProjectileEntity;
import com.latexcraft.v3.weapon.ranged.RailHarpoonProjectileEntity;
import com.latexcraft.v3.weapon.ranged.RangedWeaponsV3Ids;
import com.latexcraft.v3.weapon.ranged.TendrilGrappleProjectileEntity;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.registries.DependentDeferredRegister;
import net.neoforged.neoforge.registries.DeferredHolder;

/**
 * Client-only renderer bootstrap for all 5 Wave 2 Ranged, Grapple &amp; Aquatic Weapon custom
 * projectile entities.
 *
 * <p>Strictly isolated inside {@code com.latexcraft.v3.weapon.ranged.client} and wired through
 * {@code ModV3ClientBootstrap} behind {@code FMLEnvironment.getDist().isClient()} so dedicated
 * servers never load client rendering classes.
 */
public final class ModRangedWeaponsV3Client {

    private static final AtomicBoolean INITIALIZED = new AtomicBoolean(false);

    public static final DependentDeferredRegister.EntityRenderers ENTITY_RENDERERS =
            DependentDeferredRegister.createEntityRenderers(RangedWeaponsV3Ids.MOD_ID);

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<RailHarpoonProjectileEntity>>
            RAIL_HARPOON_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModRangedWeaponsV3.RAIL_HARPOON_PROJECTILE,
                    RailHarpoonProjectileRenderer::new
            );

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<PressurizedBoltProjectileEntity>>
            PRESSURIZED_BOLT_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModRangedWeaponsV3.PRESSURIZED_BOLT_PROJECTILE,
                    PressurizedBoltProjectileRenderer::new
            );

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<TendrilGrappleProjectileEntity>>
            TENDRIL_GRAPPLE_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModRangedWeaponsV3.TENDRIL_GRAPPLE_PROJECTILE,
                    TendrilGrappleProjectileRenderer::new
            );

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<MoltenCoreGlobProjectileEntity>>
            MOLTEN_GLOB_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModRangedWeaponsV3.MOLTEN_GLOB_PROJECTILE,
                    MoltenCoreGlobProjectileRenderer::new
            );

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<AbyssalBiolumTridentEntity>>
            ABYSSAL_TRIDENT_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModRangedWeaponsV3.ABYSSAL_TRIDENT_PROJECTILE,
                    AbyssalBiolumTridentRenderer::new
            );

    private ModRangedWeaponsV3Client() {}

    /** Idempotently attaches all 5 ranged weapon projectile renderers on {@code Dist.CLIENT}. */
    public static void initClient(IEventBus modEventBus) {
        if (modEventBus == null || !INITIALIZED.compareAndSet(false, true)) {
            return;
        }
        ENTITY_RENDERERS.register(modEventBus);
    }

    public static boolean isInitialized() {
        return INITIALIZED.get();
    }
}
