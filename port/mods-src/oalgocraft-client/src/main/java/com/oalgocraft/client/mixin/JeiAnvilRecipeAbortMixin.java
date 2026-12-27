package com.oalgocraft.client.mixin;

import com.oalgocraft.client.jei.JeiAsyncPacer;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Stops {@code JEI-AsyncStart} from evaluating {@code ItemStack.supportsEnchantment} across every
 * item x enchantment pair if the client crashes or disconnects mid-{@code VanillaPlugin.registerRecipes}
 * and unloads mod server configs (preventing hundreds of {@code Cannot get config value before config is loaded}
 * errors on the background thread).
 */
@Pseudo
@Mixin(targets = "mezz.jei.library.plugins.vanilla.anvil.AnvilRecipeMaker$EnchantmentData", remap = false)
public abstract class JeiAnvilRecipeAbortMixin {
    @Inject(method = "canEnchant", at = @At("HEAD"), cancellable = true, remap = false, require = 0)
    private void oalgo$abortCanEnchantOnDisconnect(CallbackInfoReturnable<Boolean> cir) {
        if (JeiAsyncPacer.shouldAbortAsyncWork()) {
            cir.setReturnValue(false);
        }
    }
}
