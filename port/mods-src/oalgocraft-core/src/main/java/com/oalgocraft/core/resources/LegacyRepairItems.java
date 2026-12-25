package com.oalgocraft.core.resources;

import java.util.Map;
import java.util.Optional;
import net.minecraft.core.Holder;
import net.minecraft.core.HolderGetter;
import net.minecraft.core.HolderSet;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.tags.TagKey;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.enchantment.Repairable;
import net.neoforged.neoforge.event.ModifyDefaultComponentsEvent;

/**
 * Gives items of ported mods the material that repairs them in an anvil.
 *
 * <p>These items still override {@code Item.isValidRepairItem}, which Minecraft no longer has. It uses the component
 * {@link DataComponents#REPAIRABLE} instead, so nothing repaired them. Items that already have the component keep it.
 */
public final class LegacyRepairItems {
    /** Item class (subclasses included) and the material from its old method: an item or a {@code #tag}. */
    static final Map<String, String> MATERIALS = Map.ofEntries(
            Map.entry("com.Polarice3.Goety.common.items.PhilosophersStone", "minecraft:crying_obsidian"),
            Map.entry("com.Polarice3.Goety.common.items.equipment.PhilosophersMaceItem", "goety:dark_ingot"),
            Map.entry("com.Polarice3.Goety.common.items.magic.EsotericTesseract", "#c:ender_pearls"),
            Map.entry("com.Polarice3.Goety.common.items.magic.InfernalTome", "minecraft:paper"),
            Map.entry("com.aetherteam.aether.item.accessories.pendant.IcePendantItem", "#aether:ice_repairing"),
            Map.entry("com.aetherteam.aether.item.accessories.pendant.ZanitePendantItem", "#aether:zanite_repairing"),
            Map.entry("com.brandon3055.draconicevolution.items.tools.Dislocator", "draconicevolution:draconium_ingot"),
            Map.entry("com.github.L_Ender.cataclysm.items.Ancient_Spear", "cataclysm:ancient_metal_ingot"),
            Map.entry("com.github.L_Ender.cataclysm.items.Athame", "minecraft:prismarine_shard"),
            Map.entry("ttv.migami.jeg.item.GunItem", "jeg:repair_kit"));

    private LegacyRepairItems() {
    }

    public static void onModifyDefaultComponents(ModifyDefaultComponentsEvent event) {
        event.modifyMatching(
                (item, components) -> !components.has(DataComponents.REPAIRABLE) && material(item.getClass()) != null,
                (builder, registries, item) -> resolve(material(item.getClass()),
                        registries.lookupOrThrow(Registries.ITEM)).ifPresent(
                        items -> builder.set(DataComponents.REPAIRABLE, new Repairable(items))));
    }

    static String material(Class<?> itemClass) {
        return find(MATERIALS, itemClass);
    }

    /** {@return the value of the class or of its closest parent, or null} */
    static <T> T find(Map<String, T> values, Class<?> itemClass) {
        for (Class<?> type = itemClass; type != null && type != Item.class; type = type.getSuperclass()) {
            T value = values.get(type.getName());
            if (value != null) return value;
        }
        return null;
    }

    static Optional<? extends HolderSet<Item>> resolve(String material, HolderGetter<Item> items) {
        if (material.startsWith("#")) {
            return items.get(TagKey.create(Registries.ITEM, Identifier.parse(material.substring(1))));
        }
        Optional<Holder.Reference<Item>> item =
                items.get(ResourceKey.create(Registries.ITEM, Identifier.parse(material)));
        return item.map(HolderSet::direct);
    }
}
