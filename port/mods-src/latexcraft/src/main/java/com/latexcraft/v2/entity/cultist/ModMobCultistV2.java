package com.latexcraft.v2.entity.cultist;

import com.latexcraft.v2.ModIdsV2;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.MobCategory;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.item.SpawnEggItem;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.event.entity.EntityAttributeCreationEvent;
import net.neoforged.neoforge.registries.DeferredHolder;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Deferred registrations for {@code latexcraft:latex_cultist} and its spawn egg.
 *
 * <p>Wired by {@code w5-int-registries}:
 * <ul>
 *   <li>Common mod bus: {@link #register(IEventBus)}</li>
 *   <li>Attributes event: {@code modEventBus.addListener(ModMobCultistV2::registerAttributes)}</li>
 *   <li>Client layer definition ({@code EntityRenderersEvent.RegisterLayerDefinitions}):
 *       {@code event.registerLayerDefinition(LatexCultistModel.LAYER_LOCATION, LatexCultistModel::createBodyLayer)}</li>
 *   <li>Client renderer ({@code DependentDeferredRegister.EntityRenderers} on {@code Dist.CLIENT}):
 *       {@code ENTITY_RENDERERS.registerRenderer(ModMobCultistV2.LATEX_CULTIST, LatexCultistRenderer::new)}</li>
 * </ul>
 */
public final class ModMobCultistV2 {
    public static final DeferredRegister.Entities ENTITIES =
            DeferredRegister.createEntities(ModIdsV2.MOD_ID);

    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(ModIdsV2.MOD_ID);

    public static final DeferredHolder<EntityType<?>, EntityType<LatexCultistEntity>> LATEX_CULTIST =
            ENTITIES.registerEntityType(
                    ModIdsV2.LATEX_CULTIST,
                    LatexCultistEntity::new,
                    MobCategory.MONSTER,
                    builder -> builder
                            .sized(0.62F, 1.92F)
                            .eyeHeight(1.74F)
                            .clientTrackingRange(8)
                            .updateInterval(3));

    public static final DeferredItem<SpawnEggItem> LATEX_CULTIST_SPAWN_EGG =
            ITEMS.registerItem(
                    ModIdsV2.LATEX_CULTIST_SPAWN_EGG,
                    SpawnEggItem::new,
                    props -> props.spawns(LATEX_CULTIST.get()));

    private ModMobCultistV2() {}

    /** Attaches entity and spawn-egg registers to the mod event bus. */
    public static void register(IEventBus modEventBus) {
        ENTITIES.register(modEventBus);
        ITEMS.register(modEventBus);
    }

    /** Ensures static holders are initialized. */
    public static void init() {}

    /** Builds default attributes for {@link LatexCultistEntity}. */
    public static AttributeSupplier createAttributes() {
        return LatexCultistEntity.createAttributes().build();
    }

    /** Mod-bus listener for {@link EntityAttributeCreationEvent}. */
    public static void registerAttributes(EntityAttributeCreationEvent event) {
        event.put(LATEX_CULTIST.get(), createAttributes());
    }
}
