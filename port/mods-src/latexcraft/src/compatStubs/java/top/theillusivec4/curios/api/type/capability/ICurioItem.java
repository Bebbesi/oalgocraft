package top.theillusivec4.curios.api.type.capability;

import net.minecraft.world.item.ItemStack;
import top.theillusivec4.curios.api.CurioAttributeModifiers;
import top.theillusivec4.curios.api.SlotContext;

public interface ICurioItem {
    default boolean canEquipFromUse(SlotContext slotContext, ItemStack stack) {
        return false;
    }

    default ICurio.SoundInfo getEquipSound(SlotContext slotContext, ItemStack stack) {
        return null;
    }

    default CurioAttributeModifiers getDefaultCurioAttributeModifiers(ItemStack stack) {
        return CurioAttributeModifiers.EMPTY;
    }
}
