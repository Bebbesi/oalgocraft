package com.oalgocraft.core.mixin;

import net.minecraft.world.level.storage.ValueOutput;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Epic Knights 10.17: a Pavise block entity gets its {@code shieldId} only from the item a player places it with. Placed
 * any other way ({@code /setblock}, structure templates, mods that place blocks or copy block data) the field stays
 * null, and the next save or client update calls {@code output.putString("ShieldId", null)}, which throws inside
 * the server tick and crashes the whole server (reproduced on the test server with {@code setblock ... stone_pavise}).
 * Loading a pavise saved without the field already yields "" ({@code ValueInput.getString}), and only the block
 * entity itself reads the id (the renderer draws from the block state), so "" is the safe default.
 * {@link Pseudo}: if Epic Knights is removed, the class is never loaded and this mixin does nothing.
 */
@Pseudo
@Mixin(targets = "com.magistuarmory.block.PaviseBlockEntity")
public abstract class PaviseBlockEntityMixin {
    @Shadow
    String shieldId;

    @Inject(method = "saveAdditional", at = @At("HEAD"), require = 0)
    private void oalgocraft$defaultShieldId(ValueOutput output, CallbackInfo ci) {
        if (shieldId == null) shieldId = "";
    }
}
