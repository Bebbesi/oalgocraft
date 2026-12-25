package com.oalgocraft.client.adastra;

import com.mojang.logging.LogUtils;
import net.minecraft.client.renderer.blockentity.BlockEntityRendererProvider;
import net.minecraft.client.renderer.blockentity.state.BlockEntityRenderState;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.NoopRenderer;
import net.minecraft.client.renderer.entity.ThrownItemRenderer;
import net.minecraft.resources.Identifier;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.level.block.entity.BlockEntity;
import org.jspecify.annotations.Nullable;
import org.slf4j.Logger;

/**
 * Renderers for Ad Astra. The 26.4 port of the mod registers an empty renderer for every entity and block entity, so
 * rockets, rovers, mobs, sliding doors, flags and the moving parts of machines were invisible.
 */
public final class AdAstraRenderers {
    private static final Logger LOGGER = LogUtils.getLogger();

    private AdAstraRenderers() {}

    /** {@return the renderer for an entity type of Ad Astra, or null to keep the one of the mod} */
    public static @Nullable Object entity(Identifier type) {
        EntityRendererProvider<?> provider = switch (type.getPath()) {
            case "tier_1_rocket", "tier_2_rocket", "tier_3_rocket", "tier_4_rocket" ->
                    of(context -> new VehicleRenderer.Rocket(context, type.getPath()));
            case "tier_1_rover" -> of(VehicleRenderer.Rover::new);
            case "lander" -> of(VehicleRenderer.Lander::new);
            case "lunarian" -> of(context -> new LunarianRenderer<>(context, null));
            case "lunarian_wandering_trader" -> of(context -> new LunarianRenderer<>(context, "lunarian_wandering_trader"));
            case "corrupted_lunarian" -> of(MobRenderers::corruptedLunarian);
            case "star_crawler" -> of(MobRenderers::starCrawler);
            case "martian_raptor" -> of(MobRenderers::martianRaptor);
            case "mogler", "zombified_mogler" -> of(context -> MobRenderers.mogler(context, type.getPath()));
            case "sulfur_creeper" -> of(SulfurCreeperRenderer::new);
            case "glacian_ram" -> of(GlacianRamRenderer::new);
            case "pygro", "zombified_pygro", "pygro_brute" -> of(context -> new PygroRenderer(context, type.getPath()));
            case "ice_spit" -> of(ThrownItemRenderer::new);
            default -> null;
        };
        if (provider == null) LOGGER.debug("No renderer for {}", type);
        return provider;
    }

    /** {@return the renderer for a block entity type of Ad Astra, or null to keep the one of the mod} */
    public static @Nullable Object blockEntity(Identifier type) {
        BlockEntityRendererProvider<?, ?> provider = switch (type.getPath()) {
            case "sliding_door" -> ofBlock(_ -> new SlidingDoorRenderer());
            case "globe" -> ofBlock(_ -> new MachineTopRenderer.Globe());
            case "oxygen_distributor" -> ofBlock(_ -> new MachineTopRenderer.OxygenDistributor());
            case "gravity_normalizer" -> ofBlock(_ -> new MachineTopRenderer.GravityNormalizer());
            case "energizer" -> ofBlock(EnergizerRenderer::new);
            case "flag" -> ofBlock(FlagRenderer::new);
            default -> null;
        };
        if (provider == null) LOGGER.debug("No renderer for {}", type);
        return provider;
    }

    /** One renderer that cannot be created would stop the loading of all resources, so its entity stays invisible. */
    private static <T extends Entity> EntityRendererProvider<T> of(EntityRendererProvider<T> provider) {
        return context -> {
            try {
                return provider.create(context);
            } catch (RuntimeException e) {
                LOGGER.error("Cannot create a renderer for an entity of Ad Astra", e);
                return new NoopRenderer<>(context);
            }
        };
    }

    private static <T extends BlockEntity, S extends BlockEntityRenderState> BlockEntityRendererProvider<T, S> ofBlock(
            BlockEntityRendererProvider<T, S> provider) {
        return provider;
    }
}
