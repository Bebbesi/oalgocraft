package com.latexcraft.v2.entity.cultist;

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
 * Deferred registrations for {@code latexcraft:latex_cultist} and its spawn egg.
 *
 * <p>Wired via {@code ModRegistries}, {@code LatexCraft}, and {@code LatexV2ClientSetup}.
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

    /** Mod-bus listener for {@link RegisterSpawnPlacementsEvent}. */
    public static void registerSpawnPlacements(RegisterSpawnPlacementsEvent event) {
        event.register(
                LATEX_CULTIST.get(),
                SpawnPlacementTypes.ON_GROUND,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                LatexCultistEntity::checkCultistSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
    }
}
