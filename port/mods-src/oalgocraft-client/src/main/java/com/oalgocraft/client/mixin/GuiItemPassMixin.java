package com.oalgocraft.client.mixin;

import com.llamalad7.mixinextras.injector.wrapmethod.WrapMethod;
import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.oalgocraft.client.render.GuiModelPass;
import net.minecraft.client.gui.render.GuiItemAtlas;
import net.minecraft.client.renderer.item.ItemStackRenderState;
import org.spongepowered.asm.mixin.Mixin;

/** Marks item icons, see {@link GuiModelPass}. */
@Mixin(GuiItemAtlas.class)
public abstract class GuiItemPassMixin {
    @WrapMethod(method = "drawToSlot")
    private void oalgo$markGuiPass(int slotX, int slotY, boolean clear, ItemStackRenderState item,
            Operation<Void> original) {
        GuiModelPass.begin();
        try {
            original.call(slotX, slotY, clear, item);
        } finally {
            GuiModelPass.end();
        }
    }
}
