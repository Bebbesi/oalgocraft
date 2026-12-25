package com.oalgocraft.core.mixin;

import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.Identifier;
import net.minecraft.tags.TagKey;
import net.minecraft.world.entity.decoration.painting.Painting;
import net.minecraft.world.entity.decoration.painting.PaintingVariant;
import net.minecraft.world.item.ItemStack;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.ModifyArg;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * A space painting of Ad Astra dropped a normal painting. The mod changes the drop in a method that Minecraft no longer
 * calls, and only until the chunk is loaded again, because it is saved as a normal painting. The picture tells them
 * apart in both cases. Without Ad Astra no picture has the tag.
 */
@Mixin(Painting.class)
public abstract class AdAstraPaintingMixin {
    @Unique
    private static final TagKey<PaintingVariant> oalgocraft$SPACE_PAINTINGS =
            TagKey.create(Registries.PAINTING_VARIANT, Identifier.fromNamespaceAndPath("ad_astra", "space_paintings"));
    @Unique
    private static final Identifier oalgocraft$SPACE_PAINTING =
            Identifier.fromNamespaceAndPath("ad_astra", "space_painting");

    @ModifyArg(method = "dropItem", index = 1, at = @At(value = "INVOKE",
            target = "Lnet/minecraft/world/entity/decoration/painting/Painting;spawnAtLocation(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/item/ItemStack;)Lnet/minecraft/world/entity/item/ItemEntity;"))
    private ItemStack oalgocraft$dropSpacePainting(ItemStack drop) {
        return this.oalgocraft$asSpacePainting(drop);
    }

    @Inject(method = "getPickResult", at = @At("RETURN"), cancellable = true)
    private void oalgocraft$pickSpacePainting(CallbackInfoReturnable<ItemStack> result) {
        result.setReturnValue(this.oalgocraft$asSpacePainting(result.getReturnValue()));
    }

    @Unique
    private ItemStack oalgocraft$asSpacePainting(ItemStack painting) {
        if (!((Painting) (Object) this).getVariant().is(oalgocraft$SPACE_PAINTINGS)) return painting;
        return BuiltInRegistries.ITEM.getOptional(oalgocraft$SPACE_PAINTING).map(painting::transmuteCopy).orElse(painting);
    }
}
