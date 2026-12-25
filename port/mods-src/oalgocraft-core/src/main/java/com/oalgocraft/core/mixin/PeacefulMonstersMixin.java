package com.oalgocraft.core.mixin;

import com.oalgocraft.core.compat.PeacefulMonsters;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.Mob;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Redirect;

/**
 * Entity types must declare {@code notInPeaceful} now. Most ported mods do not, so their monsters stayed after a switch
 * to Peaceful. Vanilla types keep the rule of the game.
 */
@Mixin(Mob.class)
public abstract class PeacefulMonstersMixin {
    @Redirect(
            method = "checkDespawn",
            at = @At(value = "INVOKE", target = "Lnet/minecraft/world/entity/EntityType;isAllowedInPeaceful()Z"))
    private boolean oalgocraft$vanishInPeaceful(EntityType<?> type) {
        return type.isAllowedInPeaceful()
                && (BuiltInRegistries.ENTITY_TYPE.getKey(type).getNamespace().equals("minecraft")
                        || !PeacefulMonsters.mustVanish((Mob) (Object) this));
    }
}
