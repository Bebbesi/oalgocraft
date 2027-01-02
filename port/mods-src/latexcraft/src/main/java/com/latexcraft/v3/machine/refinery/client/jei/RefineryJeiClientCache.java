package com.latexcraft.v3.machine.refinery.client.jei;

import com.latexcraft.v3.machine.refinery.AutoclaveRecipe;
import com.latexcraft.v3.machine.refinery.CentrifugeRecipe;
import com.latexcraft.v3.machine.refinery.CuringAutoclaveLogic;
import com.latexcraft.v3.machine.refinery.PolymerCentrifugeLogic;
import com.latexcraft.v3.machine.refinery.RefineryIds;
import com.latexcraft.v3.machine.refinery.RefineryMachinesV3;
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
 * Client-only cache of synced NeoForge 26.4 {@link RecipeMap} entries for the Polymer Centrifuge
 * and Pressurized Curing Autoclave JEI categories. Contains ZERO {@code mezz.jei.*} imports.
 */
@EventBusSubscriber(modid = RefineryIds.MOD_ID, value = Dist.CLIENT)
public final class RefineryJeiClientCache {
    private static volatile RecipeMap syncedRecipes = RecipeMap.EMPTY;

    private RefineryJeiClientCache() {}

    @SubscribeEvent(priority = EventPriority.HIGHEST)
    public static void onRecipesReceived(RecipesReceivedEvent event) {
        RecipeMap map = event.getRecipeMap();
        syncedRecipes = map != null ? map : RecipeMap.EMPTY;
    }

    @SubscribeEvent
    public static void onClientLogout(ClientPlayerNetworkEvent.LoggingOut event) {
        syncedRecipes = RecipeMap.EMPTY;
    }

    public static List<CentrifugeRecipe> getCentrifugeRecipes() {
        List<CentrifugeRecipe> collected = collectCentrifuge(syncedRecipes);
        if (collected.isEmpty()) {
            Minecraft mc = Minecraft.getInstance();
            MinecraftServer server = mc != null ? mc.getSingleplayerServer() : null;
            if (server != null) {
                collected = collectCentrifuge(server.getRecipeManager().recipeMap());
            }
        }
        if (collected.isEmpty()) {
            collected = buildCentrifugeFallbacks();
        }
        collected.sort(Comparator
                .comparing((CentrifugeRecipe r) -> BuiltInRegistries.ITEM.getKey(r.primaryOutput().item().value()).toString())
                .thenComparingInt(CentrifugeRecipe::processTime));
        return List.copyOf(collected);
    }

    public static List<AutoclaveRecipe> getAutoclaveRecipes() {
        List<AutoclaveRecipe> collected = collectAutoclave(syncedRecipes);
        if (collected.isEmpty()) {
            Minecraft mc = Minecraft.getInstance();
            MinecraftServer server = mc != null ? mc.getSingleplayerServer() : null;
            if (server != null) {
                collected = collectAutoclave(server.getRecipeManager().recipeMap());
            }
        }
        if (collected.isEmpty()) {
            collected = buildAutoclaveFallbacks();
        }
        collected.sort(Comparator
                .comparing((AutoclaveRecipe r) -> BuiltInRegistries.ITEM.getKey(r.result().item().value()).toString())
                .thenComparingInt(AutoclaveRecipe::requiredPressure));
        return List.copyOf(collected);
    }

    private static List<CentrifugeRecipe> collectCentrifuge(RecipeMap map) {
        if (map == null || !RefineryMachinesV3.CENTRIFUGING_RECIPE_TYPE.isBound()) {
            return new ArrayList<>();
        }
        List<CentrifugeRecipe> list = new ArrayList<>();
        for (RecipeHolder<CentrifugeRecipe> holder : map.byType(RefineryMachinesV3.CENTRIFUGING_RECIPE_TYPE.get())) {
            if (holder != null && holder.value() != null) {
                list.add(holder.value());
            }
        }
        return list;
    }

    private static List<AutoclaveRecipe> collectAutoclave(RecipeMap map) {
        if (map == null || !RefineryMachinesV3.AUTOCLAVING_RECIPE_TYPE.isBound()) {
            return new ArrayList<>();
        }
        List<AutoclaveRecipe> list = new ArrayList<>();
        for (RecipeHolder<AutoclaveRecipe> holder : map.byType(RefineryMachinesV3.AUTOCLAVING_RECIPE_TYPE.get())) {
            if (holder != null && holder.value() != null) {
                list.add(holder.value());
            }
        }
        return list;
    }

    private static List<CentrifugeRecipe> buildCentrifugeFallbacks() {
        List<CentrifugeRecipe> list = new ArrayList<>();
        for (PolymerCentrifugeLogic.BuiltinRecipeSpec spec : PolymerCentrifugeLogic.getBuiltinFallbacks()) {
            Optional<Item> primaryOut = resolveItem(spec.primaryOutputId());
            if (primaryOut.isEmpty()) {
                continue;
            }
            Optional<Ingredient> input = Optional.empty();
            if (spec.consumesItem()) {
                Optional<Item> inItem = resolveItem(spec.inputItemId());
                if (inItem.isEmpty()) {
                    continue;
                }
                input = Optional.of(Ingredient.of(inItem.get()));
            }
            Optional<ItemStackTemplate> byproduct = spec.hasByproduct()
                    ? resolveItem(spec.byproductOutputId()).map(i -> new ItemStackTemplate(i, spec.byproductCount()))
                    : Optional.empty();

            list.add(new CentrifugeRecipe(
                    input,
                    Math.max(1, spec.inputCount()),
                    spec.inputFluidSpec(),
                    spec.inputFluidMb(),
                    new ItemStackTemplate(primaryOut.get(), spec.primaryCount()),
                    byproduct,
                    spec.byproductChance(),
                    spec.outputFluidId(),
                    spec.outputFluidMb(),
                    spec.processTimeTicks(),
                    spec.fePerTick(),
                    spec.experience(),
                    spec.id()
            ));
        }
        return list;
    }

    private static List<AutoclaveRecipe> buildAutoclaveFallbacks() {
        List<AutoclaveRecipe> list = new ArrayList<>();
        for (CuringAutoclaveLogic.BuiltinRecipeSpec spec : CuringAutoclaveLogic.getBuiltinFallbacks()) {
            Optional<Item> primary = resolveItem(spec.primaryId());
            Optional<Item> result = resolveItem(spec.outputId());
            if (primary.isEmpty() || result.isEmpty()) {
                continue;
            }
            Optional<Ingredient> reagent = Optional.empty();
            if (spec.consumesReagent()) {
                Optional<Item> regItem = resolveItem(spec.reagentId());
                if (regItem.isEmpty()) {
                    continue;
                }
                reagent = Optional.of(Ingredient.of(regItem.get()));
            }
            list.add(new AutoclaveRecipe(
                    Ingredient.of(primary.get()),
                    reagent,
                    spec.fluidSpec(),
                    spec.fluidMb(),
                    spec.requiredPressureKpa(),
                    new ItemStackTemplate(result.get(), spec.outputCount()),
                    spec.curingTimeTicks(),
                    spec.fePerTick(),
                    spec.experience(),
                    spec.preserveComponents(),
                    spec.id()
            ));
        }
        return list;
    }

    private static Optional<Item> resolveItem(String fullId) {
        if (fullId == null || fullId.isBlank()) {
            return Optional.empty();
        }
        Identifier id = Identifier.tryParse(fullId);
        if (id == null) {
            return Optional.empty();
        }
        return BuiltInRegistries.ITEM.getOptional(id).filter(item -> item != Items.AIR);
    }
}
