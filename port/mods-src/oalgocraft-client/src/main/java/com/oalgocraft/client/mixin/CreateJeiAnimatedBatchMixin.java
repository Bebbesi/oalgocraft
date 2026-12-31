package com.oalgocraft.client.mixin;

import com.llamalad7.mixinextras.injector.wrapmethod.WrapMethod;
import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.oalgocraft.client.render.gui.OalgoGuiBlockScene;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;

/**
 * Wraps Create's 10 animated JEI 3D machines in {@link OalgoGuiBlockScene} so all parts of each
 * machine share a single depth-buffered Vulkan PiP pass and recover their exact Create two-stage
 * camera + local-block-axis rotations (eliminating shaft/pole/blaze misalignment and wheel wobble).
 */
@Pseudo
@Mixin(
        targets = {
            "com.simibubi.create.compat.jei.category.animations.AnimatedPress",
            "com.simibubi.create.compat.jei.category.animations.AnimatedDeployer",
            "com.simibubi.create.compat.jei.category.animations.AnimatedSpout",
            "com.simibubi.create.compat.jei.category.animations.AnimatedSaw",
            "com.simibubi.create.compat.jei.category.animations.AnimatedMixer",
            "com.simibubi.create.compat.jei.category.animations.AnimatedBlazeBurner",
            "com.simibubi.create.compat.jei.category.animations.AnimatedCrushingWheels",
            "com.simibubi.create.compat.jei.category.animations.AnimatedItemDrain",
            "com.simibubi.create.compat.jei.category.animations.AnimatedMillstone",
            "com.simibubi.create.compat.jei.category.animations.AnimatedCrafter"
        },
        remap = false)
public abstract class CreateJeiAnimatedBatchMixin {
    @WrapMethod(method = "draw(Lnet/minecraft/client/gui/GuiGraphicsExtractor;II)V", remap = false)
    private void oalgo$batchAnimatedDraw(
            GuiGraphicsExtractor guiGraphics, int xOffset, int yOffset, Operation<Void> original) {
        OalgoGuiBlockScene.beginForAnimatedClass(this.getClass().getName(), guiGraphics);
        try {
            original.call(guiGraphics, xOffset, yOffset);
        } finally {
            OalgoGuiBlockScene.end(guiGraphics);
        }
    }
}
