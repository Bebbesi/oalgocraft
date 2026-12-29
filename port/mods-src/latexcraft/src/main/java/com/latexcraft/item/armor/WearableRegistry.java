package com.latexcraft.item.armor;

import com.latexcraft.ModConfig;
import com.latexcraft.ModDataComponents;
import com.latexcraft.ModIds;
import com.latexcraft.ModRegistries;
import com.latexcraft.compat.curios.CuriosCompat;
import com.mojang.serialization.Codec;
import java.util.List;
import net.minecraft.core.component.DataComponentType;
import net.minecraft.core.component.DataComponents;
import net.minecraft.network.codec.ByteBufCodecs;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.item.crafting.RecipeSerializer;
import net.minecraft.world.item.equipment.ArmorType;
import net.minecraft.world.item.equipment.Equippable;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.common.NeoForge;
import net.neoforged.neoforge.registries.DeferredHolder;
import net.neoforged.neoforge.registries.DeferredItem;

/**
 * Registers all 12 wearable/armor items owned by the armor-wearables module, plus the tactical
 * night-vision component and gas-mask filter recharge recipe serializer.
 *
 * <p>Note: {@code latex_collar}, {@code reinforced_collar}, and {@code latex_leash} are registered
 * by {@code com.latexcraft.leash.LeashRegistry}.
 */
public final class WearableRegistry {
    public static final String COMPONENT_TACTICAL_NIGHT_VISION = "tactical_night_vision";
    public static final String RECIPE_GAS_MASK_RECHARGE = "gas_mask_recharge";

    /** All 12 wearable item IDs registered by this class. */
    public static final List<String> REGISTERED_ITEM_IDS = List.of(
            ModIds.GAS_MASK,
            ModIds.TACTICAL_GAS_MASK,
            ModIds.LATEX_CATSUIT_CHEST,
            ModIds.LATEX_CATSUIT_LEGGINGS,
            ModIds.LATEX_HARNESS,
            ModIds.LATEX_GLOVES,
            ModIds.LATEX_BOOTS,
            ModIds.LATEX_HEELS,
            ModIds.RUBBER_STEEL_HELMET,
            ModIds.RUBBER_STEEL_CHESTPLATE,
            ModIds.RUBBER_STEEL_LEGGINGS,
            ModIds.RUBBER_STEEL_BOOTS
    );

    /** Toggle state for {@link TacticalGasMaskItem} integrated night vision. */
    public static final DeferredHolder<DataComponentType<?>, DataComponentType<Boolean>> TACTICAL_NIGHT_VISION =
            ModRegistries.DATA_COMPONENTS.registerComponentType(
                    COMPONENT_TACTICAL_NIGHT_VISION,
                    builder -> builder
                            .persistent(Codec.BOOL)
                            .networkSynchronized(ByteBufCodecs.BOOL)
            );

    /** Special crafting serializer recharging gas masks with {@code filter_cartridge}. */
    public static final DeferredHolder<RecipeSerializer<?>, RecipeSerializer<GasMaskRechargeRecipe>> GAS_MASK_RECHARGE_SERIALIZER =
            ModRegistries.RECIPE_SERIALIZERS.register(
                    RECIPE_GAS_MASK_RECHARGE,
                    () -> GasMaskRechargeRecipe.SERIALIZER
            );

    // -------------------------------------------------------------------------
    // Respirators
    // -------------------------------------------------------------------------

    public static final DeferredItem<GasMaskItem> GAS_MASK =
            ModRegistries.ITEMS.registerItem(
                    ModIds.GAS_MASK,
                    GasMaskItem::new,
                    props -> LatexWearableArmorItem.withLatexDefaults(
                                    props.humanoidArmor(ModArmorMaterials.LATEX, ArmorType.HELMET)
                                            .component(
                                                    DataComponents.EQUIPPABLE,
                                                    Equippable.builder(EquipmentSlot.HEAD)
                                                            .setEquipSound(ModArmorMaterials.LATEX.equipSound())
                                                            .setAsset(ModArmorMaterials.GAS_MASK_ASSET)
                                                            .build()
                                            )
                            )
                            .component(ModDataComponents.FILTER_CHARGE.get(), ModConfig.DEFAULT_GAS_MASK_FILTER_TICKS)
            );

    public static final DeferredItem<TacticalGasMaskItem> TACTICAL_GAS_MASK =
            ModRegistries.ITEMS.registerItem(
                    ModIds.TACTICAL_GAS_MASK,
                    TacticalGasMaskItem::new,
                    props -> LatexWearableArmorItem.withLatexDefaults(
                                    props.humanoidArmor(ModArmorMaterials.RUBBER_STEEL, ArmorType.HELMET)
                                            .attributes(TacticalGasMaskItem.createTacticalAttributes())
                                            .component(
                                                    DataComponents.EQUIPPABLE,
                                                    Equippable.builder(EquipmentSlot.HEAD)
                                                            .setEquipSound(ModArmorMaterials.RUBBER_STEEL.equipSound())
                                                            .setAsset(ModArmorMaterials.TACTICAL_GAS_MASK_ASSET)
                                                            .build()
                                            )
                            )
                            .component(
                                    ModDataComponents.FILTER_CHARGE.get(),
                                    ModConfig.DEFAULT_GAS_MASK_FILTER_TICKS * TacticalGasMaskItem.FILTER_CAPACITY_MULTIPLIER
                            )
                            .component(TACTICAL_NIGHT_VISION.get(), false)
            );

    // -------------------------------------------------------------------------
    // Latex Catsuit, Harness, Gloves, Boots & Heels
    // -------------------------------------------------------------------------

    public static final DeferredItem<LatexCatsuitItem> LATEX_CATSUIT_CHEST =
            ModRegistries.ITEMS.registerItem(
                    ModIds.LATEX_CATSUIT_CHEST,
                    props -> new LatexCatsuitItem(ArmorType.CHESTPLATE, props),
                    props -> LatexWearableArmorItem.withLatexDefaults(
                            props.humanoidArmor(ModArmorMaterials.LATEX, ArmorType.CHESTPLATE)
                    )
            );

    public static final DeferredItem<LatexCatsuitItem> LATEX_CATSUIT_LEGGINGS =
            ModRegistries.ITEMS.registerItem(
                    ModIds.LATEX_CATSUIT_LEGGINGS,
                    props -> new LatexCatsuitItem(ArmorType.LEGGINGS, props),
                    props -> LatexWearableArmorItem.withLatexDefaults(
                            props.humanoidArmor(ModArmorMaterials.LATEX, ArmorType.LEGGINGS)
                    )
            );

    public static final DeferredItem<LatexHarnessItem> LATEX_HARNESS =
            ModRegistries.ITEMS.registerItem(
                    ModIds.LATEX_HARNESS,
                    LatexHarnessItem::new,
                    props -> LatexWearableArmorItem.withLatexDefaults(
                            props.humanoidArmor(ModArmorMaterials.LATEX, ArmorType.CHESTPLATE)
                                    .attributes(LatexHarnessItem.createHarnessAttributes())
                    )
            );

    public static final DeferredItem<LatexGlovesItem> LATEX_GLOVES =
            ModRegistries.ITEMS.registerItem(
                    ModIds.LATEX_GLOVES,
                    LatexGlovesItem::new,
                    props -> LatexWearableArmorItem.withLatexDefaults(
                            props.stacksTo(1)
                                    .durability(LatexGlovesItem.GLOVES_DURABILITY)
                                    .enchantable(ModArmorMaterials.LATEX_ENCHANTABILITY)
                                    .repairable(ModArmorMaterials.REPAIRS_LATEX_ARMOR)
                                    .attributes(LatexGlovesItem.createOffhandAttributes())
                    )
            );

    public static final DeferredItem<LatexBootsItem> LATEX_BOOTS =
            ModRegistries.ITEMS.registerItem(
                    ModIds.LATEX_BOOTS,
                    LatexBootsItem::new,
                    props -> LatexWearableArmorItem.withLatexDefaults(
                            props.humanoidArmor(ModArmorMaterials.LATEX, ArmorType.BOOTS)
                                    .attributes(LatexBootsItem.createBootsAttributes())
                    )
            );

    public static final DeferredItem<LatexHeelsItem> LATEX_HEELS =
            ModRegistries.ITEMS.registerItem(
                    ModIds.LATEX_HEELS,
                    LatexHeelsItem::new,
                    props -> LatexWearableArmorItem.withLatexDefaults(
                            props.humanoidArmor(ModArmorMaterials.LATEX, ArmorType.BOOTS)
                                    .attributes(LatexHeelsItem.createHeelsAttributes())
                    )
            );

    // -------------------------------------------------------------------------
    // Rubber-Steel Armored Set
    // -------------------------------------------------------------------------

    public static final DeferredItem<RubberSteelArmorItem> RUBBER_STEEL_HELMET =
            ModRegistries.ITEMS.registerItem(
                    ModIds.RUBBER_STEEL_HELMET,
                    props -> new RubberSteelArmorItem(ArmorType.HELMET, props),
                    props -> props.humanoidArmor(ModArmorMaterials.RUBBER_STEEL, ArmorType.HELMET)
            );

    public static final DeferredItem<RubberSteelArmorItem> RUBBER_STEEL_CHESTPLATE =
            ModRegistries.ITEMS.registerItem(
                    ModIds.RUBBER_STEEL_CHESTPLATE,
                    props -> new RubberSteelArmorItem(ArmorType.CHESTPLATE, props),
                    props -> props.humanoidArmor(ModArmorMaterials.RUBBER_STEEL, ArmorType.CHESTPLATE)
            );

    public static final DeferredItem<RubberSteelArmorItem> RUBBER_STEEL_LEGGINGS =
            ModRegistries.ITEMS.registerItem(
                    ModIds.RUBBER_STEEL_LEGGINGS,
                    props -> new RubberSteelArmorItem(ArmorType.LEGGINGS, props),
                    props -> props.humanoidArmor(ModArmorMaterials.RUBBER_STEEL, ArmorType.LEGGINGS)
            );

    public static final DeferredItem<RubberSteelArmorItem> RUBBER_STEEL_BOOTS =
            ModRegistries.ITEMS.registerItem(
                    ModIds.RUBBER_STEEL_BOOTS,
                    props -> new RubberSteelArmorItem(ArmorType.BOOTS, props),
                    props -> props.humanoidArmor(ModArmorMaterials.RUBBER_STEEL, ArmorType.BOOTS)
            );

    private WearableRegistry() {}

    /**
     * Triggers static field registration into {@link ModRegistries} and idempotently registers
     * {@link WearableEvents} on {@link NeoForge#EVENT_BUS}. Safe to call repeatedly.
     */
    public static void init() {
        WearableEvents.register(NeoForge.EVENT_BUS);
    }

    /**
     * Full initialization hook: runs {@link #init()} and registers optional Curios item
     * capabilities on {@code modEventBus} when Curios is loaded.
     */
    public static void init(IEventBus modEventBus) {
        init();
        CuriosCompat.registerCurios(modEventBus);
    }
}
