package com.latexcraft.v3.machine.foundry.client;

import com.latexcraft.ModIds;
import com.latexcraft.v3.machine.foundry.LaminatingRecipe;
import com.latexcraft.v3.machine.foundry.ModFoundryLaminatorV3;
import com.latexcraft.v3.machine.foundry.MoltenAlloyingRecipe;
import com.latexcraft.v3.machine.foundry.MoltenFoundryLogic;
import com.latexcraft.v3.machine.foundry.SteelLaminatorLogic;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Optional;
import net.minecraft.client.Minecraft;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.server.MinecraftServer;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStackTemplate;
import net.minecraft.world.item.Items;
import net.minecraft.world.item.crafting.Ingredient;
import net.minecraft.world.item.crafting.RecipeHolder;
import net.minecraft.world.item.crafting.RecipeMap;
import net.neoforged.api.distmarker.Dist;
import net.neoforged.bus.api.EventPriority;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.fml.common.EventBusSubscriber;
import net.neoforged.neoforge.client.event.ClientPlayerNetworkEvent;
import net.neoforged.neoforge.client.event.RecipesReceivedEvent;

/**
 * Client-only cache of synced NeoForge 26.4 {@link RecipeMap} data for the Molten Latex Foundry
 * and Steel-Rubber Laminator JEI categories.
 *
 * <p>Contains ZERO {@code mezz.jei.*} imports so it is 100% safe when JEI is not installed.
 */
@EventBusSubscriber(modid = ModIds.MOD_ID, value = Dist.CLIENT)
public final class FoundryLaminatorClientRecipeCache {
    private static volatile RecipeMap syncedRecipes = RecipeMap.EMPTY;

    private FoundryLaminatorClientRecipeCache() {}

    @SubscribeEvent(priority = EventPriority.HIGHEST)
    public static void onRecipesReceived(RecipesReceivedEvent event) {
        RecipeMap map = event.getRecipeMap();
        syncedRecipes = map != null ? map : RecipeMap.EMPTY;
    }

    @SubscribeEvent
    public static void onClientLogout(ClientPlayerNetworkEvent.LoggingOut event) {
        syncedRecipes = RecipeMap.EMPTY;
    }

    public static List<MoltenAlloyingRecipe> getMoltenAlloyingRecipes() {
        List<MoltenAlloyingRecipe> collected = collectAlloying(syncedRecipes);
        if (collected.isEmpty()) {
            Minecraft mc = Minecraft.getInstance();
            MinecraftServer integrated = mc != null ? mc.getSingleplayerServer() : null;
            if (integrated != null) {
                collected = collectAlloying(integrated.getRecipeManager().recipeMap());
            }
        }
        if (collected.isEmpty()) {
            collected = buildBuiltinAlloyingFallback();
        }
        collected.sort(Comparator
                .comparing((MoltenAlloyingRecipe r) -> BuiltInRegistries.ITEM.getKey(r.result().item().value()).toString())
                .thenComparingInt(MoltenAlloyingRecipe::fluidAmount)
                .thenComparingInt(MoltenAlloyingRecipe::cookingTime));
        return List.copyOf(collected);
    }

    public static List<LaminatingRecipe> getLaminatingRecipes() {
        List<LaminatingRecipe> collected = collectLaminating(syncedRecipes);
        if (collected.isEmpty()) {
            Minecraft mc = Minecraft.getInstance();
            MinecraftServer integrated = mc != null ? mc.getSingleplayerServer() : null;
            if (integrated != null) {
                collected = collectLaminating(integrated.getRecipeManager().recipeMap());
            }
        }
        if (collected.isEmpty()) {
            collected = buildBuiltinLaminatingFallback();
        }
        collected.sort(Comparator
                .comparing((LaminatingRecipe r) -> BuiltInRegistries.ITEM.getKey(r.result().item().value()).toString())
                .thenComparingInt(LaminatingRecipe::fluidAmount)
                .thenComparingInt(LaminatingRecipe::pressingTime));
        return List.copyOf(collected);
    }

    private static List<MoltenAlloyingRecipe> collectAlloying(RecipeMap map) {
        if (map == null || !ModFoundryLaminatorV3.MOLTEN_ALLOYING_RECIPE_TYPE.isBound()) {
            return new ArrayList<>();
        }
        List<MoltenAlloyingRecipe> out = new ArrayList<>();
        for (RecipeHolder<MoltenAlloyingRecipe> holder : map.byType(ModFoundryLaminatorV3.MOLTEN_ALLOYING_RECIPE_TYPE.get())) {
            if (holder != null && holder.value() != null) {
                out.add(holder.value());
            }
        }
        return out;
    }

    private static List<LaminatingRecipe> collectLaminating(RecipeMap map) {
        if (map == null || !ModFoundryLaminatorV3.LAMINATING_RECIPE_TYPE.isBound()) {
            return new ArrayList<>();
        }
        List<LaminatingRecipe> out = new ArrayList<>();
        for (RecipeHolder<LaminatingRecipe> holder : map.byType(ModFoundryLaminatorV3.LAMINATING_RECIPE_TYPE.get())) {
            if (holder != null && holder.value() != null) {
                out.add(holder.value());
            }
        }
        return out;
    }

    private static List<MoltenAlloyingRecipe> buildBuiltinAlloyingFallback() {
        List<MoltenAlloyingRecipe> out = new ArrayList<>();
        for (MoltenFoundryLogic.AlloyRecipeSpec spec : MoltenFoundryLogic.getBuiltinRecipes()) {
            Optional<Item> primary = resolveItem(spec.primaryId());
            Optional<Item> result = resolveItem(spec.outputId());
            if (primary.isEmpty() || result.isEmpty()) {
                continue;
            }
            Optional<Ingredient> secondary = Optional.empty();
            if (spec.hasSecondary()) {
                Optional<Item> secItem = resolveItem(spec.secondaryId());
                if (secItem.isEmpty()) {
                    continue;
                }
                secondary = Optional.of(Ingredient.of(secItem.get()));
            }
            out.add(new MoltenAlloyingRecipe(
                    Ingredient.of(primary.get()),
                    secondary,
                    spec.fluidCostMb(),
                    new ItemStackTemplate(result.get(), spec.outputCount()),
                    spec.cookTimeTicks(),
                    spec.experience(),
                    spec.id()
            ));
        }
        return out;
    }

    private static List<LaminatingRecipe> buildBuiltinLaminatingFallback() {
        List<LaminatingRecipe> out = new ArrayList<>();
        for (SteelLaminatorLogic.LaminateRecipeSpec spec : SteelLaminatorLogic.getBuiltinRecipes()) {
            Optional<Item> base = resolveItem(spec.baseId());
            Optional<Item> layer = resolveItem(spec.layerId());
            Optional<Item> result = resolveItem(spec.outputId());
            if (base.isEmpty() || layer.isEmpty() || result.isEmpty()) {
                continue;
            }
            out.add(new LaminatingRecipe(
                    Ingredient.of(base.get()),
                    Ingredient.of(layer.get()),
                    spec.fluidCostMb(),
                    new ItemStackTemplate(result.get(), spec.outputCount()),
                    spec.pressTimeTicks(),
                    spec.experience(),
                    spec.id()
            ));
        }
        return out;
    }

    private static Optional<Item> resolveItem(String fullId) {
        if (fullId == null || fullId.isEmpty()) {
            return Optional.empty();
        }
        Identifier id = Identifier.tryParse(fullId);
        if (id == null) {
            return Optional.empty();
        }
        return BuiltInRegistries.ITEM.getOptional(id).filter(item -> item != Items.AIR);
    }
}
