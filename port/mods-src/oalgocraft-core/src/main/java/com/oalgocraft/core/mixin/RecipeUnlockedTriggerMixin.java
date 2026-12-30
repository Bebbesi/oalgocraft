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
    @SuppressWarnings("unchecked")
    @Inject(method = "trigger(Lnet/minecraft/server/level/ServerPlayer;Lnet/minecraft/world/item/crafting/RecipeHolder;)V",
            at = @At("HEAD"), cancellable = true)
    private void oalgocraft$askOnlyThisRecipe(ServerPlayer player, RecipeHolder<?> recipe, CallbackInfo ci) {
        ci.cancel();
        PlayerAdvancements advancements = player.getAdvancements();
        Map<TriggerInstanceKey, RecipeUnlockedTrigger.TriggerInstance> waiting = advancements.getTriggerMapForType(this);
        if (waiting == null || waiting.isEmpty()) return;
        RecipeUnlockIndex idx = RecipeUnlockIndex.of(player.level().getServer().getAdvancements());
        Object named = idx.namedEntry(recipe.id());
        List<TriggerInstanceKey> others = idx.others();
        if (named == null && others.isEmpty()) return;

        LootContext context = null;
        TriggerInstanceKey firstMatch = null;
        List<TriggerInstanceKey> extraMatches = null;
        if (named instanceof TriggerInstanceKey single) {
            RecipeUnlockedTrigger.TriggerInstance instance = waiting.get(single);
            if (instance != null && instance.matches(recipe)) {
                if (instance.player().isPresent()) {
                    context = EntityPredicate.createContext(player, player);
                    if (instance.player().get().value().test(context)) {
                        firstMatch = single;
                    }
                } else {
                    firstMatch = single;
                }
            }
        } else if (named instanceof List<?> rawList) {
            List<TriggerInstanceKey> list = (List<TriggerInstanceKey>) rawList;
            for (int i = 0, n = list.size(); i < n; i++) {
                TriggerInstanceKey key = list.get(i);
                RecipeUnlockedTrigger.TriggerInstance instance = waiting.get(key);
                if (instance == null || !instance.matches(recipe)) continue;
                if (instance.player().isPresent()) {
                    if (context == null) context = EntityPredicate.createContext(player, player);
                    if (!instance.player().get().value().test(context)) continue;
                }
                if (firstMatch == null) {
                    firstMatch = key;
                } else {
                    if (extraMatches == null) extraMatches = new ArrayList<>(2);
                    extraMatches.add(key);
                }
            }
        }
        for (int i = 0, n = others.size(); i < n; i++) {
            TriggerInstanceKey key = others.get(i);
            RecipeUnlockedTrigger.TriggerInstance instance = waiting.get(key);
            if (instance == null || !instance.matches(recipe)) continue;
            if (instance.player().isPresent()) {
                if (context == null) context = EntityPredicate.createContext(player, player);
                if (!instance.player().get().value().test(context)) continue;
            }
            if (firstMatch == null) {
                firstMatch = key;
            } else {
                if (extraMatches == null) extraMatches = new ArrayList<>(2);
                extraMatches.add(key);
            }
        }
        if (firstMatch != null) {
            advancements.award(firstMatch.advancement(), firstMatch.criterion());
            if (extraMatches != null) {
                for (int i = 0, n = extraMatches.size(); i < n; i++) {
                    TriggerInstanceKey key = extraMatches.get(i);
                    advancements.award(key.advancement(), key.criterion());
                }
            }
        }
    }
}
