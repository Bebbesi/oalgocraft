package com.oalgocraft.core.mixin;

import com.oalgocraft.core.loot.AgeLootBalancer;
import it.unimi.dsi.fastutil.objects.ObjectArrayList;
import net.minecraft.world.Container;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.storage.loot.LootContext;
import net.minecraft.world.level.storage.loot.LootParams;
import net.minecraft.world.level.storage.loot.LootTable;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.Redirect;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Intercepts {@link LootTable#fill(Container, LootParams, long)} immediately after {@code getRandomItems(LootContext)}
 * (post-GLM) to enforce Age gating, volume/density caps, and Age-appropriate fallbacks on all world chests/containers
 * without touching block drops, fishing, farming, or mob/boss drops.
 * <p>
 * Also guards direct {@link LootTable#getRandomItems(LootContext)} callers (e.g. Trial Vaults, Archaeology brushable
 * blocks, and chest loot bags) ONLY when the loot table ID targets chest, archaeology, or vault tables.
 */
@Mixin(LootTable.class)
public abstract class LootTableAgeBalanceMixin {
    @Unique
    private static final ThreadLocal<Boolean> OALGOCRAFT_IN_FILL = ThreadLocal.withInitial(() -> Boolean.FALSE);

    @Shadow
    private ObjectArrayList<ItemStack> getRandomItems(LootContext context) {
        throw new AssertionError();
    }

    @Redirect(
            method = "fill(Lnet/minecraft/world/Container;Lnet/minecraft/world/level/storage/loot/LootParams;J)V",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/world/level/storage/loot/LootTable;getRandomItems(Lnet/minecraft/world/level/storage/loot/LootContext;)Lit/unimi/dsi/fastutil/objects/ObjectArrayList;"
            )
    )
    private ObjectArrayList<ItemStack> oalgocraft$balanceChestLoot(
            LootTable instance,
            LootContext context,
            Container container,
            LootParams params,
            long seed
    ) {
        Boolean prev = OALGOCRAFT_IN_FILL.get();
        OALGOCRAFT_IN_FILL.set(Boolean.TRUE);
        ObjectArrayList<ItemStack> raw;
        try {
            raw = this.getRandomItems(context);
        } finally {
            OALGOCRAFT_IN_FILL.set(prev);
        }
        return AgeLootBalancer.balance(raw, container, params, instance, seed);
    }

    @Inject(
            method = "getRandomItems(Lnet/minecraft/world/level/storage/loot/LootContext;)Lit/unimi/dsi/fastutil/objects/ObjectArrayList;",
            at = @At("RETURN")
    )
    private void oalgocraft$guardDirectVaultAndArchLoot(
            LootContext context,
            CallbackInfoReturnable<ObjectArrayList<ItemStack>> cir
    ) {
        if (Boolean.TRUE.equals(OALGOCRAFT_IN_FILL.get())) {
            return;
        }
        ObjectArrayList<ItemStack> items = cir.getReturnValue();
        if (items == null || items.isEmpty()) {
            return;
        }
        AgeLootBalancer.balanceDirectInPlace(items, context, (LootTable) (Object) this);
    }
}
