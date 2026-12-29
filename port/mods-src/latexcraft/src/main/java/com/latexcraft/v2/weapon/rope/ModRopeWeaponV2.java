package com.latexcraft.v2.weapon.rope;

import com.latexcraft.v2.ModIdsV2;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.MobCategory;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.registries.DeferredHolder;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Registry module for the LatexCraft v2.0 Rubber Rope Launcher ({@code rubber_rope_launcher}),
 * its fast glossy-black rubber rope projectile ({@code rubber_rope_projectile}), and its radial
 * steel ground-anchor stakes ({@code rubber_stake_entity}).
 *
 * <p>Wired into the mod event bus by {@code w5-int-registries} via {@link #register(IEventBus)}.
 */
public final class ModRopeWeaponV2 {

    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(ModIdsV2.MOD_ID);

    public static final DeferredRegister.Entities ENTITY_TYPES =
            DeferredRegister.createEntities(ModIdsV2.MOD_ID);

    public static final DeferredItem<RubberRopeLauncherItem> RUBBER_ROPE_LAUNCHER =
            ITEMS.registerItem(
                    ModIdsV2.RUBBER_ROPE_LAUNCHER,
                    RubberRopeLauncherItem::new,
                    RubberRopeLauncherItem::applyProperties
            );

    public static final DeferredHolder<EntityType<?>, EntityType<RubberRopeProjectileEntity>> RUBBER_ROPE_PROJECTILE =
            ENTITY_TYPES.registerEntityType(
                    ModIdsV2.RUBBER_ROPE_PROJECTILE,
                    RubberRopeProjectileEntity::new,
                    MobCategory.MISC,
                    builder -> builder
                            .sized(0.32f, 0.32f)
                            .clientTrackingRange(6)
                            .updateInterval(2)
            );

    public static final DeferredHolder<EntityType<?>, EntityType<RubberStakeEntity>> RUBBER_STAKE_ENTITY =
            ENTITY_TYPES.registerEntityType(
                    ModIdsV2.RUBBER_STAKE_ENTITY,
                    RubberStakeEntity::new,
                    MobCategory.MISC,
                    builder -> builder
                            .sized(0.38f, 0.72f)
                            .clientTrackingRange(8)
                            .updateInterval(2)
                            .fireImmune()
            );

    private ModRopeWeaponV2() {}

    /** Attaches rope weapon item &amp; entity registers to the mod event bus. */
    public static void register(IEventBus modEventBus) {
        ITEMS.register(modEventBus);
        ENTITY_TYPES.register(modEventBus);
    }

    /** Ensures static registry holders initialize during mod setup. */
    public static void init() {}
}
