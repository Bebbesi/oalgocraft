package com.oalgocraft.core.resources;

import java.util.Map;
import net.minecraft.core.component.DataComponents;
import net.minecraft.world.item.enchantment.Enchantable;
import net.neoforged.neoforge.event.ModifyDefaultComponentsEvent;

/**
 * Lets items of ported mods be enchanted in an enchanting table.
 *
 * <p>These items still override {@code Item.getEnchantmentValue}, which Minecraft no longer has. It uses the component
 * {@link DataComponents#ENCHANTABLE} instead, so the table offered nothing for them. Items that already have the
 * component keep it.
 */
public final class LegacyEnchantItems {
    /** Item class (subclasses included) and the value from its old method or from the default config of the mod. */
    static final Map<String, Integer> VALUES = Map.ofEntries(
            Map.entry("com.Polarice3.Goety.common.items.RavagerArmorItem", 1),
            Map.entry("com.Polarice3.Goety.common.items.TramplerArmorItem", 1),
            Map.entry("com.Polarice3.Goety.common.items.block.BlackCrystalItem", 25),
            Map.entry("com.Polarice3.Goety.common.items.block.EnchantableBlockItem", 25),
            Map.entry("com.Polarice3.Goety.common.items.curios.SingleStackItem", 15),
            Map.entry("com.Polarice3.Goety.common.items.curios.WardingCharmItem", 1),
            Map.entry("com.Polarice3.Goety.common.items.equipment.HauntedBroomItem", 1),
            Map.entry("com.Polarice3.Goety.common.items.equipment.PhilosophersMaceItem", 20),
            Map.entry("com.Polarice3.Goety.common.items.magic.InfernalTome", 5),
            Map.entry("com.Polarice3.Goety.common.items.magic.MagicFocus", 1),
            Map.entry("com.curseforge.macabre.item.ChaniswordItem", 30),
            Map.entry("com.curseforge.macabre.item.GrossbowItem", 30),
            Map.entry("com.curseforge.macabre.item.MawshieldItem", 30),
            Map.entry("com.curseforge.macabre.item.PumpItem", 30),
            Map.entry("com.curseforge.macabre.item.ShorganItem", 30),
            Map.entry("com.curseforge.macabre.item.SpearplunderItem", 30),
            Map.entry("com.curseforge.macabre.item.TrueGorescytheItem", 30),
            Map.entry("com.curseforge.macabre.item.ValamonAxeItem", 30),
            Map.entry("com.curseforge.macabre.item.ValamonGutWhipItem", 30),
            Map.entry("com.curseforge.macabre.item.ValamonSickleItem", 30),
            Map.entry("com.github.alexthe666.alexsmobs.item.ItemPigshoes", 1),
            Map.entry("com.github.alexthe666.alexsmobs.item.ItemStraddleboard", 1),
            Map.entry("net.acetheeldritchking.aces_spell_utils.items.weapons.maces.MaceStaffItem", 20),
            Map.entry("ttv.migami.jeg.item.GunItem", 10));

    private LegacyEnchantItems() {
    }

    public static void onModifyDefaultComponents(ModifyDefaultComponentsEvent event) {
        event.modifyMatching(
                (item, components) -> !components.has(DataComponents.ENCHANTABLE)
                        && LegacyRepairItems.find(VALUES, item.getClass()) != null,
                (builder, _, item) -> builder.set(DataComponents.ENCHANTABLE,
                        new Enchantable(LegacyRepairItems.find(VALUES, item.getClass()))));
    }
}
