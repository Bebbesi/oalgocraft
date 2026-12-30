package com.oalgocraft.core.mixin;

import com.llamalad7.mixinextras.injector.wrapmethod.WrapMethod;
import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.oalgocraft.core.safety.ServerRecipeBookLogGuard;
import java.util.List;
import java.util.function.Consumer;
import java.util.function.Predicate;
import net.minecraft.resources.ResourceKey;
import net.minecraft.stats.ServerRecipeBook;
import net.minecraft.world.item.crafting.Recipe;
import org.slf4j.Logger;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;

/**
 * Collapses {@link ServerRecipeBook#loadRecipes} unrecognized-recipe {@code ERROR} floods into
 * {@code DEBUG} entries plus one {@code INFO} summary line per batch, preserving vanilla pruning.
 */
@Mixin(ServerRecipeBook.class)
public abstract class ServerRecipeBookLogMixin {
    @Shadow
    @Final
    private static Logger LOGGER;

    @WrapMethod(
            method = "loadRecipes(Ljava/util/List;Ljava/util/function/Consumer;Ljava/util/function/Predicate;)V"
    )
    private void oalgocraft$batchUnrecognizedRecipeErrors(
            List<ResourceKey<Recipe<?>>> recipes,
            Consumer<ResourceKey<Recipe<?>>> consumer,
            Predicate<ResourceKey<Recipe<?>>> predicate,
            Operation<Void> original
    ) {
        ServerRecipeBookLogGuard.begin();
        try {
            original.call(recipes, consumer, predicate);
        } finally {
            ServerRecipeBookLogGuard.end(LOGGER);
        }
    }

    @WrapOperation(
            method = "loadRecipes(Ljava/util/List;Ljava/util/function/Consumer;Ljava/util/function/Predicate;)V",
            at = @At(
                    value = "INVOKE",
                    target = "Lorg/slf4j/Logger;error(Ljava/lang/String;Ljava/lang/Object;)V",
                    remap = false
            )
    )
    private void oalgocraft$downgradeUnrecognizedRecipeError(
            Logger logger,
            String message,
            Object recipeArg,
            Operation<Void> original
    ) {
        if (ServerRecipeBookLogGuard.tryRecordAndDowngrade(message, recipeArg)) {
            logger.debug(message, recipeArg);
            return;
        }
        original.call(logger, message, recipeArg);
    }
}
