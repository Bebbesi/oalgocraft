package com.oalgocraft.createcontrol.mixin;

import com.llamalad7.mixinextras.injector.wrapmethod.WrapMethod;
import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.oalgocraft.createcontrol.server.MachineOwners;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.server.level.ServerPlayerGameMode;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.Level;
import net.minecraft.world.phys.BlockHitResult;
import org.spongepowered.asm.mixin.Mixin;

/** Belts and tracks set their blocks directly, without a place event, so the placer is remembered for the whole click. */
@Mixin(ServerPlayerGameMode.class)
abstract class ServerPlayerGameModeMixin {
    @WrapMethod(method = "useItemOn")
    private InteractionResult createControl$rememberPlacer(ServerPlayer player, Level level, ItemStack stack, InteractionHand hand,
                                                          BlockHitResult hit, Operation<InteractionResult> original) {
        // Only block items: a click with an empty hand can put a contraption back, whose blocks somebody else placed.
        String name = stack.getItem() instanceof BlockItem ? player.getGameProfile().name() : null;
        String previous = MachineOwners.setPlacer(name);
        if (name == null && previous == null) {
            return original.call(player, level, stack, hand, hit);
        }
        try {
            return original.call(player, level, stack, hand, hit);
        } finally {
            MachineOwners.setPlacer(previous);
        }
    }
}
