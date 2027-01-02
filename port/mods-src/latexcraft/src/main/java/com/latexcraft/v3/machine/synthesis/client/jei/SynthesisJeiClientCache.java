package com.latexcraft.v3.machine.synthesis.client.jei;

import com.latexcraft.v3.machine.synthesis.BioSynthesisRecipe;
import com.latexcraft.v3.machine.synthesis.BioSynthesizerLogic;
import com.latexcraft.v3.machine.synthesis.InfusionChamberLogic;
import com.latexcraft.v3.machine.synthesis.LatexInfusionRecipe;
import com.latexcraft.v3.machine.synthesis.ModSynthesisMachinesV3;
import com.latexcraft.v3.machine.synthesis.SynthesisIdsV3;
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
 * Client-only cache of synced NeoForge 26.4 {@link RecipeMap} snapshots for the V3 Synthesis
 * Machines JEI plugin. Zero {@code mezz.jei.*} imports.
 */
@EventBusSubscriber(modid = SynthesisIdsV3.MOD_ID, value = Dist.CLIENT)
public final class SynthesisJeiClientCache {
    private static volatile RecipeMap syncedRecipes = RecipeMap.EMPTY;

    private SynthesisJeiClientCache() {}

    @SubscribeEvent(priority = EventPriority.HIGHEST)
    public static void onRecipesReceived(RecipesReceivedEvent event) {
        RecipeMap map = event.getRecipeMap();
        syncedRecipes = map != null ? map : RecipeMap.EMPTY;
    }

    @SubscribeEvent
    public static void onClientLogout(ClientPlayerNetworkEvent.LoggingOut event) {
        syncedRecipes = RecipeMap.EMPTY;
    }

    public static List<BioSynthesisRecipe> getBioSynthesisRecipes() {
        List<BioSynthesisRecipe> list = collectBio(syncedRecipes);
        if (list.isEmpty()) {
            Minecraft mc = Minecraft.getInstance();
            MinecraftServer server = mc != null ? mc.getSingleplayerServer() : null;
            if (server != null) {
                list = collectBio(server.getRecipeManager().recipeMap());
            }
        }
        if (list.isEmpty()) {
            list = buildBioFallbacks();
        }
        list.sort(Comparator.comparing(
                r -> BuiltInRegistries.ITEM.getKey(r.result().item().value()).toString()));
        return List.copyOf(list);
    }

    public static List<LatexInfusionRecipe> getLatexInfusionRecipes() {
        List<LatexInfusionRecipe> list = collectInfusion(syncedRecipes);
        if (list.isEmpty()) {
            Minecraft mc = Minecraft.getInstance();
            MinecraftServer server = mc != null ? mc.getSingleplayerServer() : null;
            if (server != null) {
                list = collectInfusion(server.getRecipeManager().recipeMap());
            }
        }
        if (list.isEmpty()) {
            list = buildInfusionFallbacks();
        }
        list.sort(Comparator
                .comparingInt(LatexInfusionRecipe::minPressure)
                .thenComparing(r -> BuiltInRegistries.ITEM.getKey(r.result().item().value()).toString()));
        return List.copyOf(list);
    }

    private static List<BioSynthesisRecipe> collectBio(RecipeMap map) {
        if (map == null || !ModSynthesisMachinesV3.BIO_SYNTHESIS_RECIPE_TYPE.isBound()) {
            return new ArrayList<>();
        }
        List<BioSynthesisRecipe> out = new ArrayList<>();
        for (RecipeHolder<BioSynthesisRecipe> h : map.byType(ModSynthesisMachinesV3.BIO_SYNTHESIS_RECIPE_TYPE.get())) {
            if (h != null && h.value() != null) {
                out.add(h.value());
            }
        }
        return out;
    }

    private static List<LatexInfusionRecipe> collectInfusion(RecipeMap map) {
        if (map == null || !ModSynthesisMachinesV3.LATEX_INFUSION_RECIPE_TYPE.isBound()) {
            return new ArrayList<>();
        }
        List<LatexInfusionRecipe> out = new ArrayList<>();
        for (RecipeHolder<LatexInfusionRecipe> h : map.byType(ModSynthesisMachinesV3.LATEX_INFUSION_RECIPE_TYPE.get())) {
            if (h != null && h.value() != null) {
                out.add(h.value());
            }
        }
        return out;
    }

    private static List<BioSynthesisRecipe> buildBioFallbacks() {
        List<BioSynthesisRecipe> list = new ArrayList<>();
        for (BioSynthesizerLogic.RecipeSpec spec : BioSynthesizerLogic.getBuiltinRecipes()) {
            Optional<Item> primary = resolveItem(spec.primaryId());
            Optional<Item> out = resolveItem(spec.outputId());
            if (primary.isEmpty() || out.isEmpty()) {
                continue;
            }
            Optional<Ingredient> secondary = Optional.empty();
            if (spec.requiresSecondary()) {
                Optional<Item> sec = resolveItem(spec.secondaryId());
                if (sec.isEmpty()) {
                    continue;
                }
                secondary = Optional.of(Ingredient.of(sec.get()));
            }
            Optional<ItemStackTemplate> byp = Optional.empty();
            if (spec.hasByproduct()) {
                byp = resolveItem(spec.byproductId())
                        .map(item -> new ItemStackTemplate(item, spec.byproductCount()));
            }
            list.add(new BioSynthesisRecipe(
                    Ingredient.of(primary.get()),
                    secondary,
                    spec.fluidCostMb(),
                    new ItemStackTemplate(out.get(), spec.outputCount()),
                    byp,
                    spec.byproductChance(),
                    spec.processingTimeTicks(),
                    spec.experience(),
                    spec.id()
            ));
        }
        return list;
    }

    private static List<LatexInfusionRecipe> buildInfusionFallbacks() {
        List<LatexInfusionRecipe> list = new ArrayList<>();
        for (InfusionChamberLogic.RecipeSpec spec : InfusionChamberLogic.getBuiltinRecipes()) {
            Optional<Item> base = resolveItem(spec.baseId());
            Optional<Item> core = resolveItem(spec.coreId());
            Optional<Item> out = resolveItem(spec.outputId());
            if (base.isEmpty() || core.isEmpty() || out.isEmpty()) {
                continue;
            }
            Optional<Ingredient> catalyst = Optional.empty();
            if (spec.requiresCatalyst()) {
                Optional<Item> cat = resolveItem(spec.catalystId());
                if (cat.isEmpty()) {
                    continue;
                }
                catalyst = Optional.of(Ingredient.of(cat.get()));
            }
            list.add(new LatexInfusionRecipe(
                    Ingredient.of(base.get()),
                    Ingredient.of(core.get()),
                    catalyst,
                    spec.fluidCostMb(),
                    spec.minPressureKpa(),
                    new ItemStackTemplate(out.get(), spec.outputCount()),
                    spec.processingTimeTicks(),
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
