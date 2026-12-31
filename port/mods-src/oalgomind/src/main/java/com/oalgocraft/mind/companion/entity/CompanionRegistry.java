package com.oalgocraft.mind.companion.entity;

import com.oalgocraft.mind.core.OalgoMindConfig;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.MobCategory;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.event.entity.EntityAttributeCreationEvent;
import net.neoforged.neoforge.registries.DeferredHolder;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Deferred registration for {@code oalgomind:ai_companion} entity type and attributes.
 */
public final class CompanionRegistry {
    public static final String ENTITY_NAME = "ai_companion";

    public static final DeferredRegister.Entities ENTITY_TYPES =
            DeferredRegister.createEntities(OalgoMindConfig.MOD_ID);

    public static final DeferredHolder<EntityType<?>, EntityType<OalgoCompanionEntity>> AI_COMPANION =
            ENTITY_TYPES.registerEntityType(
                    ENTITY_NAME,
                    OalgoCompanionEntity::new,
                    MobCategory.MISC,
                    builder -> builder
                            .sized(OalgoCompanionEntity.WIDTH, OalgoCompanionEntity.HEIGHT)
                            .eyeHeight(OalgoCompanionEntity.EYE_HEIGHT)
                            .clientTrackingRange(10)
                            .updateInterval(2)
            );

    private CompanionRegistry() {
    }

    /**
     * Attaches the entity type register and attribute creation listener to the mod event bus.
     */
    public static void register(IEventBus modEventBus) {
        ENTITY_TYPES.register(modEventBus);
        modEventBus.addListener(CompanionRegistry::onEntityAttributes);
    }

    /**
     * Mod-bus listener registering default attributes for {@link OalgoCompanionEntity}.
     */
    public static void onEntityAttributes(EntityAttributeCreationEvent event) {
        event.put(AI_COMPANION.get(), OalgoCompanionEntity.createAttributes().build());
    }
}
