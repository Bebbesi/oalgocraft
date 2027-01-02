package com.oalgocraft.createcontrol.mixin;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.oalgocraft.createcontrol.server.MachineOwners;
import net.minecraft.server.level.ServerPlayerGameMode;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.context.UseOnContext;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;

/**
 * Belts and tracks set their blocks directly inside ItemStack#useOn without firing EntityPlaceEvent, so the placer is
 * remembered strictly during item use (not during block interaction, which may disassemble another player's contraption).
 */
@Mixin(ServerPlayerGameMode.class)
abstract class ServerPlayerGameModeMixin {
    @WrapOperation(method = "useItemOn", at = {
            @At(value = "INVOKE", target = "Lnet/minecraft/world/item/ItemStack;onItemUseFirst(Lnet/minecraft/world/item/context/UseOnContext;)Lnet/minecraft/world/InteractionResult;"),
            @At(value = "INVOKE", target = "Lnet/minecraft/world/item/ItemStack;useOn(Lnet/minecraft/world/item/context/UseOnContext;)Lnet/minecraft/world/InteractionResult;")
    })
    private InteractionResult createControl$rememberPlacer(ItemStack stack, UseOnContext context,
                                                          Operation<InteractionResult> original) {
        Player player = context.getPlayer();
        String name = player != null && stack.getItem() instanceof BlockItem ? player.getGameProfile().name() : null;
        String previous = MachineOwners.setPlacer(name);
        if (name == null && previous == null) {
            return original.call(stack, context);
        }
        try {
            return original.call(stack, context);
        } finally {
            MachineOwners.setPlacer(previous);
        }
    }
}
