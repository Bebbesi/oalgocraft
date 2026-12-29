package com.oalgocraft.client.mixin;

import com.llamalad7.mixinextras.injector.ModifyReturnValue;
import com.oalgocraft.client.armor.ArmorPieceModel;
import java.util.EnumMap;
import java.util.Map;
import net.minecraft.client.model.Model;
import net.minecraft.client.resources.model.EquipmentClientInfo;
import net.minecraft.core.component.DataComponents;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.equipment.Equippable;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import team.lodestar.lodestone.systems.model.LodestoneArmorModel;

/** Malum knows only the legs and the chest here. Without this, helmets and boots stay invisible. */
@Pseudo
@Mixin(targets = "com.sammy.malum.client.extensions.ArmorClientItemExtensions", remap = false)
abstract class MalumArmorMixin {
    @Unique
    private final Map<EquipmentSlot, ArmorPieceModel> oalgocraft$pieces = new EnumMap<>(EquipmentSlot.class);

    @ModifyReturnValue(method = "getHumanoidArmorModel", at = @At("RETURN"))
    private Model oalgocraft$onePiece(Model model, ItemStack stack, EquipmentClientInfo.LayerType type, Model original) {
        if (stack == null || !(model instanceof LodestoneArmorModel armor)) return model;
        Equippable equippable = stack.get(DataComponents.EQUIPPABLE);
        if (equippable == null) return model;
        EquipmentSlot slot = equippable.slot();
        ArmorPieceModel piece = this.oalgocraft$pieces.get(slot);
        if (piece == null || !piece.isFor(armor)) {
            piece = new ArmorPieceModel(armor, slot);
            this.oalgocraft$pieces.put(slot, piece);
        }
        return piece;
    }
}
