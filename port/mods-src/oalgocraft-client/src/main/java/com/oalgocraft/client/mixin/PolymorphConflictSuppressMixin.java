package com.oalgocraft.client.mixin;

import com.oalgocraft.client.crafting.CraftingConflictUiHandler;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.input.MouseButtonEvent;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Suppresses Polymorph's floating selector button/popup strictly while OalgoCraft's
 * {@code < 1/N >} crafting conflict cycler is active for the open container, preventing
 * duplicate overlapping recipe-choice widgets while leaving Polymorph untouched on
 * furnaces, smithing tables, crafters, AE2 ({@code PolyEng}), and Tom's Storage.
 */
@Pseudo
@Mixin(targets = "com.illusivesoulworks.polymorph.client.PolymorphClientEvents", remap = false)
public abstract class PolymorphConflictSuppressMixin {
    @Inject(method = "render", at = @At("HEAD"), cancellable = true, remap = false)
    private static void oalgocraft$suppressPolymorphRender(
            Screen screen, GuiGraphicsExtractor graphics, CallbackInfo ci) {
        if (CraftingConflictUiHandler.shouldSuppressPolymorph(screen)) {
            ci.cancel();
        }
    }

    @Inject(method = "mouseClick", at = @At("HEAD"), cancellable = true, remap = false)
    private static void oalgocraft$suppressPolymorphClick(
            Screen screen, MouseButtonEvent event, boolean doubleClick, CallbackInfoReturnable<Boolean> cir) {
        if (CraftingConflictUiHandler.shouldSuppressPolymorph(screen)) {
            cir.setReturnValue(false);
        }
    }
}
