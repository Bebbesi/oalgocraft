package com.oalgocraft.core.mixin;

import com.oalgocraft.core.perf.RecipeUnlockIndex;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import net.minecraft.advancements.predicates.entity.EntityPredicate;
import net.minecraft.advancements.triggers.RecipeUnlockedTrigger;
import net.minecraft.advancements.triggers.SimpleCriterionTrigger;
import net.minecraft.server.PlayerAdvancements;
import net.minecraft.server.PlayerAdvancements.TriggerInstanceKey;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.item.crafting.RecipeHolder;
import net.minecraft.world.level.storage.loot.LootContext;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/** Asks only the criteria that name the unlocked recipe, see {@link RecipeUnlockIndex}. The result is the same. */
@Mixin(RecipeUnlockedTrigger.class)
public abstract class RecipeUnlockedTriggerMixin extends SimpleCriterionTrigger<RecipeUnlockedTrigger.TriggerInstance> {
    @Inject(method = "trigger(Lnet/minecraft/server/level/ServerPlayer;Lnet/minecraft/world/item/crafting/RecipeHolder;)V",
            at = @At("HEAD"), cancellable = true)
    private void oalgocraft$askOnlyThisRecipe(ServerPlayer player, RecipeHolder<?> recipe, CallbackInfo ci) {
        ci.cancel();
        PlayerAdvancements advancements = player.getAdvancements();
        Map<TriggerInstanceKey, RecipeUnlockedTrigger.TriggerInstance> waiting = advancements.getTriggerMapForType(this);
        if (waiting == null || waiting.isEmpty()) return;
        LootContext context = null;
        List<TriggerInstanceKey> matched = new ArrayList<>(1);
        for (TriggerInstanceKey key : RecipeUnlockIndex.of(player.level().getServer().getAdvancements())
                .candidates(recipe.id())) {
            RecipeUnlockedTrigger.TriggerInstance instance = waiting.get(key);
            if (instance == null || !instance.matches(recipe)) continue;
            if (instance.player().isPresent()) {
                if (context == null) context = EntityPredicate.createContext(player, player);
                if (!instance.player().get().value().test(context)) continue;
            }
            matched.add(key);
        }
        for (TriggerInstanceKey key : matched) advancements.award(key.advancement(), key.criterion());
    }
}
