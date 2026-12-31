package com.oalgocraft.client.mixin;

import com.llamalad7.mixinextras.injector.wrapmethod.WrapMethod;
import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.oalgocraft.client.render.gui.OalgoGuiBlockLayout;
import com.oalgocraft.client.render.gui.OalgoGuiBlockScene;
import mezz.jei.api.gui.ingredient.IRecipeSlotsView;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.world.item.crafting.Recipe;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;

/**
 * Wraps {@code ProcessingViaFanCategory.draw} in a shared depth-buffered {@link OalgoGuiBlockScene}
 * with {@code (-12.5, 22.5)} isometric camera tilt so the Encased Fan, spinning inner propeller,
 * and every subclass's attached catalyst (lava, water, fire, soul fire, etc. across Create and
 * addons) align over their shadows with zero wobble and true 3D depth occlusion.
 */
@Pseudo
@Mixin(targets = "com.simibubi.create.compat.jei.category.ProcessingViaFanCategory", remap = false)
public abstract class CreateJeiFanCategoryMixin {
    @WrapMethod(
            method = "draw(Lnet/minecraft/world/item/crafting/Recipe;Lmezz/jei/api/gui/ingredient/IRecipeSlotsView;"
                    + "Lnet/minecraft/client/gui/GuiGraphicsExtractor;DD)V",
            remap = false)
    private void oalgo$batchFanCategoryDraw(
            Recipe<?> recipe,
            IRecipeSlotsView recipeSlotsView,
            GuiGraphicsExtractor guiGraphics,
            double mouseX,
            double mouseY,
            Operation<Void> original) {
        OalgoGuiBlockScene.begin(
                guiGraphics, -12.5f, 22.5f, OalgoGuiBlockLayout.SceneMode.STRIP_CAM_FROM_FAN_ONLY);
        try {
            original.call(recipe, recipeSlotsView, guiGraphics, mouseX, mouseY);
        } finally {
            OalgoGuiBlockScene.end(guiGraphics);
        }
    }
}
