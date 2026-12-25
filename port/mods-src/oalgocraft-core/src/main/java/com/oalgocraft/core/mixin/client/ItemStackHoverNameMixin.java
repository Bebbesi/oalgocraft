package com.oalgocraft.core.mixin.client;

import com.oalgocraft.core.rules.AgeLock;
import com.oalgocraft.core.sync.ClientState;
import net.minecraft.client.Minecraft;
import net.minecraft.network.chat.Component;
import net.minecraft.world.item.ItemStack;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

@Mixin(ItemStack.class)
public abstract class ItemStackHoverNameMixin {
    @Inject(method = "getHoverName", at = @At("HEAD"), cancellable = true)
    private void oalgocraft$hideLockedName(CallbackInfoReturnable<Component> cir) {
        // Only the render thread: in singleplayer the integrated server also calls getHoverName (anvils, chat, death messages).
        Minecraft mc = Minecraft.getInstance();
        if (mc == null || !mc.isSameThread()) return;
        var player = mc.player;
        if (player != null && AgeLock.isLocked(player, (ItemStack) (Object) this)) {
            ClientState.markHoverNameMasked();
            cir.setReturnValue(AgeLock.HIDDEN_NAME);
        }
    }
}
