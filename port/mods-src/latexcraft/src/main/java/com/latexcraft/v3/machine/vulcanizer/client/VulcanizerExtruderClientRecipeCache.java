package com.latexcraft.v3.machine.vulcanizer.client;

import com.latexcraft.v3.machine.vulcanizer.IndustrialVulcanizerLogic;
import com.latexcraft.v3.machine.vulcanizer.IndustrialVulcanizerRecipe;
import com.latexcraft.v3.machine.vulcanizer.ModVulcanizerExtruderV3;
import com.latexcraft.v3.machine.vulcanizer.PolymerExtruderLogic;
import com.latexcraft.v3.machine.vulcanizer.PolymerExtruderRecipe;
import com.latexcraft.v3.machine.vulcanizer.VulcanizerExtruderIds;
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
 * Client-only cache of synced NeoForge 26.4 {@link RecipeMap} data for the V3 Industrial
 * Vulcanizer and High-Pressure Polymer Extruder.
 *
 * <p>Deliberately contains ZERO {@code mezz.jei.*} imports so JEI remains 100% soft-optional.
 */
@EventBusSubscriber(modid = VulcanizerExtruderIds.MOD_ID, value = Dist.CLIENT)
public final class VulcanizerExtruderClientRecipeCache {
    private static volatile RecipeMap syncedRecipes = RecipeMap.EMPTY;

    private VulcanizerExtruderClientRecipeCache() {}

    @SubscribeEvent(priority = EventPriority.HIGHEST)
    public static void onRecipesReceived(RecipesReceivedEvent event) {
        RecipeMap map = event.getRecipeMap();
        syncedRecipes = map != null ? map : RecipeMap.EMPTY;
    }

    @SubscribeEvent
    public static void onClientLogout(ClientPlayerNetworkEvent.LoggingOut event) {
        syncedRecipes = RecipeMap.EMPTY;
    }

    public static List<IndustrialVulcanizerRecipe> getIndustrialVulcanizerRecipes() {
        List<IndustrialVulcanizerRecipe> collected = collectIndustrialVulcanizing(syncedRecipes);
        if (collected.isEmpty()) {
            Minecraft mc = Minecraft.getInstance();
            MinecraftServer integrated = mc != null ? mc.getSingleplayerServer() : null;
            if (integrated != null) {
                collected = collectIndustrialVulcanizing(integrated.getRecipeManager().recipeMap());
            }
        }
        if (collected.isEmpty()) {
            collected = buildBuiltinIndustrialVulcanizing();
        }
        collected.sort(Comparator
                .comparing((IndustrialVulcanizerRecipe r) -> BuiltInRegistries.ITEM.getKey(r.result().item().value()).toString())
                .thenComparingInt(IndustrialVulcanizerRecipe::minHeat));
        return List.copyOf(collected);
    }

    public static List<PolymerExtruderRecipe> getPolymerExtruderRecipes() {
        List<PolymerExtruderRecipe> collected = collectExtruding(syncedRecipes);
        if (collected.isEmpty()) {
            Minecraft mc = Minecraft.getInstance();
            MinecraftServer integrated = mc != null ? mc.getSingleplayerServer() : null;
            if (integrated != null) {
                collected = collectExtruding(integrated.getRecipeManager().recipeMap());
            }
        }
        if (collected.isEmpty()) {
            collected = buildBuiltinExtruding();
        }
        collected.sort(Comparator
                .comparing((PolymerExtruderRecipe r) -> BuiltInRegistries.ITEM.getKey(r.result().item().value()).toString())
                .thenComparingInt(PolymerExtruderRecipe::minPressure));
        return List.copyOf(collected);
    }

    private static List<IndustrialVulcanizerRecipe> collectIndustrialVulcanizing(RecipeMap map) {
        if (map == null || !ModVulcanizerExtruderV3.INDUSTRIAL_VULCANIZING_RECIPE_TYPE.isBound()) {
            return new ArrayList<>();
        }
        List<IndustrialVulcanizerRecipe> list = new ArrayList<>();
        for (RecipeHolder<IndustrialVulcanizerRecipe> holder :
                map.byType(ModVulcanizerExtruderV3.INDUSTRIAL_VULCANIZING_RECIPE_TYPE.get())) {
            if (holder != null && holder.value() != null) {
                list.add(holder.value());
            }
        }
        return list;
    }

    private static List<PolymerExtruderRecipe> collectExtruding(RecipeMap map) {
        if (map == null || !ModVulcanizerExtruderV3.EXTRUDING_RECIPE_TYPE.isBound()) {
            return new ArrayList<>();
        }
        List<PolymerExtruderRecipe> list = new ArrayList<>();
        for (RecipeHolder<PolymerExtruderRecipe> holder :
                map.byType(ModVulcanizerExtruderV3.EXTRUDING_RECIPE_TYPE.get())) {
            if (holder != null && holder.value() != null) {
                list.add(holder.value());
            }
        }
        return list;
    }

    private static List<IndustrialVulcanizerRecipe> buildBuiltinIndustrialVulcanizing() {
        List<IndustrialVulcanizerRecipe> list = new ArrayList<>();
        for (IndustrialVulcanizerLogic.RecipeSpec spec : IndustrialVulcanizerLogic.getBuiltinRecipes()) {
            Optional<Item> outItem = resolveItem(spec.outputId());
            if (outItem.isEmpty()) {
                continue;
            }
            Optional<Ingredient> primary = Optional.empty();
            if (spec.consumesPrimary()) {
                Optional<Item> pItem = resolveItem(spec.requiredPrimaryId());
                if (pItem.isEmpty()) {
                    continue;
                }
                primary = Optional.of(Ingredient.of(pItem.get()));
            }
            Optional<Ingredient> catalyst = Optional.empty();
            if (spec.consumesCatalyst()) {
                List<Item> catItems = new ArrayList<>();
                for (String catId : spec.allowedCatalystIds()) {
                    resolveItem(catId).ifPresent(catItems::add);
                }
                if (catItems.isEmpty()) {
                    continue;
                }
                catalyst = Optional.of(Ingredient.of(catItems.toArray(Item[]::new)));
            }
            Optional<ItemStackTemplate> byproduct = Optional.empty();
            if (spec.byproductId() != null && spec.byproductCount() > 0) {
                Optional<Item> bpItem = resolveItem(spec.byproductId());
                if (bpItem.isPresent()) {
                    byproduct = Optional.of(new ItemStackTemplate(bpItem.get(), spec.byproductCount()));
                }
            }
            list.add(new IndustrialVulcanizerRecipe(
                    primary,
                    catalyst,
                    spec.fluidRequirement(),
                    spec.fluidCostMb(),
                    spec.minHeat(),
                    new ItemStackTemplate(outItem.get(), spec.outputCount()),
                    byproduct,
                    spec.byproductChance(),
                    spec.cookTimeTicks(),
                    spec.fePerTick(),
                    spec.experience(),
                    spec.id()
            ));
        }
        return list;
    }

    private static List<PolymerExtruderRecipe> buildBuiltinExtruding() {
        List<PolymerExtruderRecipe> list = new ArrayList<>();
        for (PolymerExtruderLogic.RecipeSpec spec : PolymerExtruderLogic.getBuiltinRecipes()) {
            Optional<Item> outItem = resolveItem(spec.outputId());
            Optional<Item> polyItem = resolveItem(spec.requiredPolymerId());
            if (outItem.isEmpty() || polyItem.isEmpty()) {
                continue;
            }
            Optional<Ingredient> core = Optional.empty();
            if (spec.consumesCore()) {
                List<Item> coreItems = new ArrayList<>();
                for (String coreId : spec.allowedCoreIds()) {
                    resolveItem(coreId).ifPresent(coreItems::add);
                }
                if (coreItems.isEmpty()) {
                    continue;
                }
                core = Optional.of(Ingredient.of(coreItems.toArray(Item[]::new)));
            }
            Optional<ItemStackTemplate> byproduct = Optional.empty();
            if (spec.byproductId() != null && spec.byproductCount() > 0) {
                Optional<Item> bpItem = resolveItem(spec.byproductId());
                if (bpItem.isPresent()) {
                    byproduct = Optional.of(new ItemStackTemplate(bpItem.get(), spec.byproductCount()));
                }
            }
            list.add(new PolymerExtruderRecipe(
                    Ingredient.of(polyItem.get()),
                    core,
                    spec.minPressure(),
                    new ItemStackTemplate(outItem.get(), spec.outputCount()),
                    byproduct,
                    spec.byproductChance(),
                    spec.extrusionTimeTicks(),
                    spec.fePerTick(),
                    spec.experience(),
                    spec.id()
            ));
        }
        return list;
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
