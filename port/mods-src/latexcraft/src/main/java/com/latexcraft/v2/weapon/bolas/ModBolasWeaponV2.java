package com.latexcraft.v2.weapon.bolas;

import com.latexcraft.v2.ModIdsV2;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.MobCategory;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.registries.DeferredHolder;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Registry module for the LatexCraft v2.0 Chain Bolas ({@code chain_bolas}),
 * Cult Goo Glaive ({@code cult_goo_glaive}), thrown bolas projectile
 * ({@code chain_bolas_projectile}), and dynamic vulcanized rubber prison cage entity
 * ({@code rubber_cage_entity}).
 *
 * <p>Wired into the mod event bus by {@code w5-int-registries} via {@link #register(IEventBus)}.
 */
public final class ModBolasWeaponV2 {

    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(ModIdsV2.MOD_ID);

    public static final DeferredRegister.Entities ENTITY_TYPES =
            DeferredRegister.createEntities(ModIdsV2.MOD_ID);

    public static final DeferredItem<ChainBolasItem> CHAIN_BOLAS =
            ITEMS.registerItem(
                    ModIdsV2.CHAIN_BOLAS,
                    ChainBolasItem::new,
                    ChainBolasItem::applyProperties
            );

    public static final DeferredItem<CultGooGlaiveItem> CULT_GOO_GLAIVE =
            ITEMS.registerItem(
                    ModIdsV2.CULT_GOO_GLAIVE,
                    CultGooGlaiveItem::new,
                    CultGooGlaiveItem::applyProperties
            );

    public static final DeferredHolder<EntityType<?>, EntityType<ChainBolasProjectileEntity>> CHAIN_BOLAS_PROJECTILE =
            ENTITY_TYPES.registerEntityType(
                    ModIdsV2.CHAIN_BOLAS_PROJECTILE,
                    ChainBolasProjectileEntity::new,
                    MobCategory.MISC,
                    builder -> builder
                            .sized(0.42f, 0.42f)
                            .clientTrackingRange(6)
                            .updateInterval(2)
            );

    public static final DeferredHolder<EntityType<?>, EntityType<RubberCageEntity>> RUBBER_CAGE_ENTITY =
            ENTITY_TYPES.registerEntityType(
                    ModIdsV2.RUBBER_CAGE_ENTITY,
                    RubberCageEntity::new,
                    MobCategory.MISC,
                    builder -> builder
                            .sized(1.10f, 2.15f)
                            .clientTrackingRange(8)
                            .updateInterval(2)
                            .fireImmune()
            );

    private ModBolasWeaponV2() {}

    /** Attaches bolas &amp; glaive item and entity registers to the mod event bus. */
    public static void register(IEventBus modEventBus) {
        ITEMS.register(modEventBus);
        ENTITY_TYPES.register(modEventBus);
    }

    /** Ensures static registry holders initialize during mod setup. */
    public static void init() {}
}
