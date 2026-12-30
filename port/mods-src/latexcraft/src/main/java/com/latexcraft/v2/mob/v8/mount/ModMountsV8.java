package com.latexcraft.v2.mob.v8.mount;

import com.latexcraft.v2.ModIdsV2;
import java.util.List;
import java.util.Objects;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.world.entity.EntityAttachment;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.MobCategory;
import net.minecraft.world.entity.SpawnPlacementTypes;
import net.minecraft.world.item.SpawnEggItem;
import net.minecraft.world.level.levelgen.Heightmap;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.event.entity.EntityAttributeCreationEvent;
import net.neoforged.neoforge.event.entity.RegisterSpawnPlacementsEvent;
import net.neoforged.neoforge.registries.DeferredHolder;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;
import org.jetbrains.annotations.Nullable;

/**
 * Standalone common-safe Wave {@code v1.0.66} (V8 — "The Grand Sovereign Apotheosis") entity,
 * summon-item, attribute, and natural spawn-placement registry for the 2 Rideable Latex Dimension
 * Mounts:
 *
 * <ol>
 *   <li>{@code latexcraft:obsidian_velvet_steed} — Sleek obsidian-gold spirit-steed ({@code 44 HP}),
 *       fast sprint + high jump + liquid-latex stride immunity, summoned via
 *       {@code latexcraft:velvet_bridle_whistle}.</li>
 *   <li>{@code latexcraft:abyssal_manta_mount} — Bioluminescent aquatic &amp; cliff-gliding manta
 *       ({@code 40 HP}), 3D swimming through water/latex fluids &amp; zero-fall cliff-gliding,
 *       summoned via {@code latexcraft:abyssal_manta_lure}.</li>
 * </ol>
 *
 * <p>100% dedicated-server safe (zero client imports): invoke
 * {@link #register(DeferredRegister.Entities)}, {@link #registerItems(DeferredRegister.Items)},
 * {@link #registerAttributes(EntityAttributeCreationEvent)}, and
 * {@link #registerSpawnPlacements(RegisterSpawnPlacementsEvent)} during mod bootstrap.
 */
public final class ModMountsV8 {

    public static final String MOD_ID = ModIdsV2.MOD_ID;

    public static final String OBSIDIAN_VELVET_STEED_ID = ObsidianVelvetSteedEntity.ENTITY_ID;
    public static final String ABYSSAL_MANTA_MOUNT_ID = AbyssalMantaMountEntity.ENTITY_ID;

    public static final String VELVET_BRIDLE_WHISTLE_ID = "velvet_bridle_whistle";
    public static final String ABYSSAL_MANTA_LURE_ID = "abyssal_manta_lure";

    public static final List<String> REGISTERED_ENTITY_IDS = List.of(
            OBSIDIAN_VELVET_STEED_ID,
            ABYSSAL_MANTA_MOUNT_ID
    );

    public static final List<String> REGISTERED_ITEM_IDS = List.of(
            VELVET_BRIDLE_WHISTLE_ID,
            ABYSSAL_MANTA_LURE_ID
    );

    private static volatile RegisteredMountsV8 registered;
    private static volatile RegisteredMountItemsV8 registeredItems;

    private ModMountsV8() {}

    /** Registers both V8 rideable mount entities into caller-supplied {@link DeferredRegister.Entities}. */
    public static RegisteredMountsV8 register(DeferredRegister.Entities entities) {
        Objects.requireNonNull(entities, "entities DeferredRegister must not be null");

        DeferredHolder<EntityType<?>, EntityType<ObsidianVelvetSteedEntity>> steed =
                entities.registerEntityType(
                        OBSIDIAN_VELVET_STEED_ID,
                        ObsidianVelvetSteedEntity::new,
                        MobCategory.CREATURE,
                        builder -> builder
                                .sized(1.38F, 1.68F)
                                .eyeHeight(1.52F)
                                .attach(EntityAttachment.PASSENGER, 0.0F, 1.38F, -0.08F)
                                .clientTrackingRange(12)
                                .updateInterval(2)
                );

        DeferredHolder<EntityType<?>, EntityType<AbyssalMantaMountEntity>> manta =
                entities.registerEntityType(
                        ABYSSAL_MANTA_MOUNT_ID,
                        AbyssalMantaMountEntity::new,
                        MobCategory.WATER_CREATURE,
                        builder -> builder
                                .sized(1.85F, 0.78F)
                                .eyeHeight(0.45F)
                                .attach(EntityAttachment.PASSENGER, 0.0F, 0.56F, -0.10F)
                                .clientTrackingRange(12)
                                .updateInterval(2)
                );

        RegisteredMountsV8 result = new RegisteredMountsV8(steed, manta);
        registered = result;
        return result;
    }

    /** Registers both craftable mount summon items ({@code velvet_bridle_whistle}, {@code abyssal_manta_lure}). */
    public static RegisteredMountItemsV8 registerItems(DeferredRegister.Items items) {
        Objects.requireNonNull(items, "items DeferredRegister must not be null");

        DeferredItem<MountSummonItem> whistle = items.registerItem(
                VELVET_BRIDLE_WHISTLE_ID,
                props -> new MountSummonItem(MountSummonItem.MountKind.OBSIDIAN_VELVET_STEED, props),
                MountSummonItem::applyProperties
        );

        DeferredItem<MountSummonItem> lure = items.registerItem(
                ABYSSAL_MANTA_LURE_ID,
                props -> new MountSummonItem(MountSummonItem.MountKind.ABYSSAL_MANTA_MOUNT, props),
                MountSummonItem::applyProperties
        );

        RegisteredMountItemsV8 result = new RegisteredMountItemsV8(whistle, lure);
        registeredItems = result;
        return result;
    }

    /** Convenience helper registering spawn eggs for both V8 rideable mounts. */
    public static List<DeferredItem<SpawnEggItem>> registerSpawnEggs(
            DeferredRegister.Items items,
            RegisteredMountsV8 reg
    ) {
        Objects.requireNonNull(items, "items DeferredRegister must not be null");
        Objects.requireNonNull(reg, "registered V8 mount holders must not be null");
        return List.of(
                registerSpawnEgg(items, OBSIDIAN_VELVET_STEED_ID, reg.obsidianVelvetSteed()),
                registerSpawnEgg(items, ABYSSAL_MANTA_MOUNT_ID, reg.abyssalMantaMount())
        );
    }

    private static <T extends Mob> DeferredItem<SpawnEggItem> registerSpawnEgg(
            DeferredRegister.Items items,
            String entityId,
            DeferredHolder<EntityType<?>, EntityType<T>> holder
    ) {
        return items.registerItem(
                entityId + "_spawn_egg",
                SpawnEggItem::new,
                props -> props.spawns(holder.get())
        );
    }

    public static RegisteredMountsV8 getRegistered() {
        return registered;
    }

    public static RegisteredMountItemsV8 getRegisteredItems() {
        return registeredItems;
    }

    /** Resolves the bound {@link EntityType} for the requested mount kind (supports both wired and registry lookup). */
    @SuppressWarnings("unchecked")
    public static @Nullable EntityType<? extends Mob> resolveEntityType(MountSummonItem.MountKind kind) {
        Objects.requireNonNull(kind, "mount kind must not be null");
        RegisteredMountsV8 reg = registered;
        if (reg != null) {
            DeferredHolder<EntityType<?>, ? extends EntityType<? extends Mob>> holder = switch (kind) {
                case OBSIDIAN_VELVET_STEED -> reg.obsidianVelvetSteed();
                case ABYSSAL_MANTA_MOUNT -> reg.abyssalMantaMount();
            };
            if (holder.isBound()) {
                return holder.get();
            }
        }
        Identifier key = Identifier.fromNamespaceAndPath(MOD_ID, kind.entityId());
        return BuiltInRegistries.ENTITY_TYPE.getOptional(key)
                .map(type -> (EntityType<? extends Mob>) type)
                .orElse(null);
    }

    /** One-call standalone registration wiring entities, summon items, spawn eggs, attributes &amp; spawn placements. */
    public static RegisteredMountsV8 registerStandalone(IEventBus modEventBus) {
        Objects.requireNonNull(modEventBus, "modEventBus must not be null");
        DeferredRegister.Entities entities = DeferredRegister.createEntities(MOD_ID);
        DeferredRegister.Items items = DeferredRegister.createItems(MOD_ID);
        RegisteredMountsV8 result = register(entities);
        registerItems(items);
        registerSpawnEggs(items, result);
        entities.register(modEventBus);
        items.register(modEventBus);
        modEventBus.addListener(ModMountsV8::registerAttributes);
        modEventBus.addListener(ModMountsV8::registerSpawnPlacements);
        return result;
    }

    public static void registerAttributes(EntityAttributeCreationEvent event) {
        RegisteredMountsV8 reg = registered;
        if (reg == null) {
            return;
        }
        event.put(reg.obsidianVelvetSteed().get(), ObsidianVelvetSteedEntity.createAttributes().build());
        event.put(reg.abyssalMantaMount().get(), AbyssalMantaMountEntity.createAttributes().build());
    }

    public static void registerSpawnPlacements(RegisterSpawnPlacementsEvent event) {
        RegisteredMountsV8 reg = registered;
        if (reg == null) {
            return;
        }
        event.register(
                reg.obsidianVelvetSteed().get(),
                SpawnPlacementTypes.ON_GROUND,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                ObsidianVelvetSteedEntity::checkSteedSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
        event.register(
                reg.abyssalMantaMount().get(),
                SpawnPlacementTypes.NO_RESTRICTIONS,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                AbyssalMantaMountEntity::checkMantaMountSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
    }

    public record RegisteredMountsV8(
            DeferredHolder<EntityType<?>, EntityType<ObsidianVelvetSteedEntity>> obsidianVelvetSteed,
            DeferredHolder<EntityType<?>, EntityType<AbyssalMantaMountEntity>> abyssalMantaMount
    ) {
        public List<DeferredHolder<EntityType<?>, ? extends EntityType<?>>> asList() {
            return List.of(obsidianVelvetSteed, abyssalMantaMount);
        }
    }

    public record RegisteredMountItemsV8(
            DeferredItem<MountSummonItem> velvetBridleWhistle,
            DeferredItem<MountSummonItem> abyssalMantaLure
    ) {
        public List<DeferredItem<MountSummonItem>> asList() {
            return List.of(velvetBridleWhistle, abyssalMantaLure);
        }
    }
}
