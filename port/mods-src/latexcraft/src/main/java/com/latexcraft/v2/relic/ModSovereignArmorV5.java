package com.latexcraft.v2.relic;

import com.latexcraft.ModIds;
import com.latexcraft.item.armor.ModArmorMaterials;
import com.latexcraft.v2.ModIdsV2;
import java.util.EnumMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import net.minecraft.resources.ResourceKey;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.Rarity;
import net.minecraft.world.item.equipment.ArmorMaterial;
import net.minecraft.world.item.equipment.ArmorType;
import net.minecraft.world.item.equipment.EquipmentAsset;
import net.minecraft.world.item.equipment.EquipmentAssets;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Standalone Wave v1.0.63 registry and integration contract for the 4-piece endgame
 * {@code Sovereign Abyssal Armor} set.
 *
 * <ul>
 *   <li>{@code latexcraft:sovereign_abyssal_helmet} (Defense 4, Toughness 3.5, KB Resist 0.15)</li>
 *   <li>{@code latexcraft:sovereign_abyssal_chestplate} (Defense 9, Toughness 3.5, KB Resist 0.15)</li>
 *   <li>{@code latexcraft:sovereign_abyssal_leggings} (Defense 7, Toughness 3.5, KB Resist 0.15)</li>
 *   <li>{@code latexcraft:sovereign_abyssal_boots} (Defense 4, Toughness 3.5, KB Resist 0.15)</li>
 * </ul>
 *
 * <p>100% dedicated-server safe (zero client references): invoke
 * {@link #register(DeferredRegister.Items)} during mod bootstrap.
 */
public final class ModSovereignArmorV5 {

    public static final String MOD_ID = ModIdsV2.MOD_ID;

    public static final String EQUIPMENT_ASSET_NAME = "sovereign_abyssal";

    public static final String SOVEREIGN_ABYSSAL_HELMET_ID = "sovereign_abyssal_helmet";
    public static final String SOVEREIGN_ABYSSAL_CHESTPLATE_ID = "sovereign_abyssal_chestplate";
    public static final String SOVEREIGN_ABYSSAL_LEGGINGS_ID = "sovereign_abyssal_leggings";
    public static final String SOVEREIGN_ABYSSAL_BOOTS_ID = "sovereign_abyssal_boots";

    /** Canonical ordered list of all 4 Sovereign Abyssal Armor item IDs. */
    public static final List<String> REGISTERED_ITEM_IDS = List.of(
            SOVEREIGN_ABYSSAL_HELMET_ID,
            SOVEREIGN_ABYSSAL_CHESTPLATE_ID,
            SOVEREIGN_ABYSSAL_LEGGINGS_ID,
            SOVEREIGN_ABYSSAL_BOOTS_ID
    );

    /** Convenience alias matching {@link #REGISTERED_ITEM_IDS}. */
    public static final List<String> ALL_ITEM_IDS = REGISTERED_ITEM_IDS;

    /** Equipment asset key referencing {@code assets/latexcraft/equipment/sovereign_abyssal.json}. */
    public static final ResourceKey<EquipmentAsset> SOVEREIGN_ABYSSAL_ASSET =
            ResourceKey.create(EquipmentAssets.ROOT_ID, ModIds.id(EQUIPMENT_ASSET_NAME));

    /** Lazy holder avoids triggering Minecraft SoundEvents bootstrap during pure-Java tests. */
    private static final class MaterialHolder {
        private static final ArmorMaterial INSTANCE = new ArmorMaterial(
                SovereignArmorMath.DURABILITY_MULTIPLIER,
                makeDefense(),
                SovereignArmorMath.ENCHANTABILITY,
                SoundEvents.ARMOR_EQUIP_NETHERITE,
                SovereignArmorMath.TOUGHNESS_PER_PIECE,
                SovereignArmorMath.KNOCKBACK_RESISTANCE_PER_PIECE,
                ModArmorMaterials.REPAIRS_RUBBER_STEEL_ARMOR,
                SOVEREIGN_ABYSSAL_ASSET
        );

        private static Map<ArmorType, Integer> makeDefense() {
            EnumMap<ArmorType, Integer> map = new EnumMap<>(ArmorType.class);
            map.put(ArmorType.BOOTS, SovereignArmorMath.BOOTS_DEFENSE);
            map.put(ArmorType.LEGGINGS, SovereignArmorMath.LEGGINGS_DEFENSE);
            map.put(ArmorType.CHESTPLATE, SovereignArmorMath.CHESTPLATE_DEFENSE);
            map.put(ArmorType.HELMET, SovereignArmorMath.HELMET_DEFENSE);
            map.put(ArmorType.BODY, SovereignArmorMath.BODY_DEFENSE);
            return map;
        }
    }

    private static volatile RegisteredSovereignArmor registered;

    private ModSovereignArmorV5() {}

    /** Returns the Netherite+ {@link ArmorMaterial} for Sovereign Abyssal Armor. */
    public static ArmorMaterial material() {
        return MaterialHolder.INSTANCE;
    }

    /**
     * Registers all 4 fireproof {@link Rarity#EPIC} Sovereign Abyssal Armor pieces into the
     * caller-supplied {@link DeferredRegister.Items}.
     */
    public static RegisteredSovereignArmor register(DeferredRegister.Items items) {
        Objects.requireNonNull(items, "items DeferredRegister must not be null");

        DeferredItem<SovereignAbyssalArmorItem> helmet = registerPiece(
                items,
                SOVEREIGN_ABYSSAL_HELMET_ID,
                ArmorType.HELMET
        );
        DeferredItem<SovereignAbyssalArmorItem> chestplate = registerPiece(
                items,
                SOVEREIGN_ABYSSAL_CHESTPLATE_ID,
                ArmorType.CHESTPLATE
        );
        DeferredItem<SovereignAbyssalArmorItem> leggings = registerPiece(
                items,
                SOVEREIGN_ABYSSAL_LEGGINGS_ID,
                ArmorType.LEGGINGS
        );
        DeferredItem<SovereignAbyssalArmorItem> boots = registerPiece(
                items,
                SOVEREIGN_ABYSSAL_BOOTS_ID,
                ArmorType.BOOTS
        );

        RegisteredSovereignArmor result = new RegisteredSovereignArmor(
                helmet,
                chestplate,
                leggings,
                boots
        );
        registered = result;
        return result;
    }

    /** Returns the most recently registered armor holders, or {@code null} if not yet wired. */
    public static RegisteredSovereignArmor getRegistered() {
        return registered;
    }

    /** Holder bundle returned by {@link #register(DeferredRegister.Items)}. */
    public record RegisteredSovereignArmor(
            DeferredItem<SovereignAbyssalArmorItem> helmet,
            DeferredItem<SovereignAbyssalArmorItem> chestplate,
            DeferredItem<SovereignAbyssalArmorItem> leggings,
            DeferredItem<SovereignAbyssalArmorItem> boots
    ) {
        public List<DeferredItem<SovereignAbyssalArmorItem>> asList() {
            return List.of(helmet, chestplate, leggings, boots);
        }
    }

    private static DeferredItem<SovereignAbyssalArmorItem> registerPiece(
            DeferredRegister.Items items,
            String id,
            ArmorType armorType
    ) {
        return items.registerItem(
                id,
                props -> new SovereignAbyssalArmorItem(armorType, props),
                props -> props
                        .humanoidArmor(material(), armorType)
                        .rarity(Rarity.EPIC)
                        .fireResistant()
        );
    }
}
