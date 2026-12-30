package com.latexcraft.v2.entity.goo;

import com.latexcraft.v2.ModIdsV2;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.MobCategory;
import net.minecraft.world.entity.SpawnPlacementTypes;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.item.SpawnEggItem;
import net.minecraft.world.level.levelgen.Heightmap;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.event.entity.EntityAttributeCreationEvent;
import net.neoforged.neoforge.event.entity.RegisterSpawnPlacementsEvent;
import net.neoforged.neoforge.registries.DeferredHolder;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Deferred registrations for {@code latexcraft:goo_slime_stalker} and its spawn egg.
 *
 * <p>Wired by {@code w5-int-registries}:
 * <ul>
 *   <li>Common mod bus: {@link #register(IEventBus)}</li>
 *   <li>Attributes event: {@code modEventBus.addListener(ModMobGooV2::registerAttributes)}</li>
 *   <li>Client renderer ({@code Dist.CLIENT}): bind {@link #GOO_SLIME_STALKER} to
 *       {@code GooSlimeStalkerRenderer::new} and register
 *       {@code GooSlimeStalkerModel.LAYER_LOCATION} with
 *       {@code GooSlimeStalkerModel::createBodyLayer}.</li>
 * </ul>
 */
public final class ModMobGooV2 {
    public static final DeferredRegister.Entities ENTITIES =
            DeferredRegister.createEntities(ModIdsV2.MOD_ID);

    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(ModIdsV2.MOD_ID);

    public static final DeferredHolder<EntityType<?>, EntityType<GooSlimeStalkerEntity>>
            GOO_SLIME_STALKER =
                    ENTITIES.registerEntityType(
                            ModIdsV2.GOO_SLIME_STALKER,
                            GooSlimeStalkerEntity::new,
                            MobCategory.MONSTER,
                            builder -> builder
                                    .sized(0.85F, 1.45F)
                                    .eyeHeight(1.18F)
                                    .clientTrackingRange(8)
                                    .updateInterval(3));

    public static final DeferredItem<SpawnEggItem> GOO_SLIME_STALKER_SPAWN_EGG =
            ITEMS.registerItem(
                    ModIdsV2.GOO_SLIME_STALKER_SPAWN_EGG,
                    SpawnEggItem::new,
                    props -> props.spawns(GOO_SLIME_STALKER.get()));

    private ModMobGooV2() {}

    /** Attaches entity and spawn-egg registers to the mod event bus. */
    public static void register(IEventBus modEventBus) {
        ENTITIES.register(modEventBus);
        ITEMS.register(modEventBus);
    }

    /** Ensures static holders are initialized. */
    public static void init() {}

    /** Builds default attributes for {@link GooSlimeStalkerEntity}. */
    public static AttributeSupplier createAttributes() {
        return GooSlimeStalkerEntity.createAttributes().build();
    }

    /** Mod-bus listener for {@link EntityAttributeCreationEvent}. */
    public static void registerAttributes(EntityAttributeCreationEvent event) {
        event.put(GOO_SLIME_STALKER.get(), createAttributes());
    }

    /** Mod-bus listener for {@link RegisterSpawnPlacementsEvent}. */
    public static void registerSpawnPlacements(RegisterSpawnPlacementsEvent event) {
        event.register(
                GOO_SLIME_STALKER.get(),
                SpawnPlacementTypes.ON_GROUND,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                GooSlimeStalkerEntity::checkGooStalkerSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
    }
}
