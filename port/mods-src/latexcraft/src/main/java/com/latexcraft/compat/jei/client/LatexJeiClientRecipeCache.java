package com.latexcraft.compat.jei.client;

import com.latexcraft.ModIds;
import com.latexcraft.compat.ifcompat.IndustrialForegoingCompat;
import com.latexcraft.machine.MachineRegistry;
import com.latexcraft.machine.VulcanizerLogic;
import com.latexcraft.machine.VulcanizerRecipe;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Optional;
import net.minecraft.client.Minecraft;
import net.minecraft.core.Holder;
import net.minecraft.core.HolderSet;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.Identifier;
import net.minecraft.server.MinecraftServer;
import net.minecraft.tags.ItemTags;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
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
 * Client-only cache of synced NeoForge 26.4 {@link RecipeMap} data for JEI recipe registration.
 *
 * <p>Subscribes at {@link EventPriority#HIGHEST} so the snapshot is populated before JEI's
 * {@code StartEventObserver} runs at {@code LOWEST}, and clears on disconnect to avoid leaking
 * world state across sessions. Deliberately contains ZERO {@code mezz.jei.*} imports.
 */
@EventBusSubscriber(modid = ModIds.MOD_ID, value = Dist.CLIENT)
public final class LatexJeiClientRecipeCache {
    private static volatile RecipeMap syncedRecipes = RecipeMap.EMPTY;

    private LatexJeiClientRecipeCache() {}

    @SubscribeEvent(priority = EventPriority.HIGHEST)
    public static void onRecipesReceived(RecipesReceivedEvent event) {
        RecipeMap map = event.getRecipeMap();
        syncedRecipes = map != null ? map : RecipeMap.EMPTY;
    }

    @SubscribeEvent
    public static void onClientLogout(ClientPlayerNetworkEvent.LoggingOut event) {
        syncedRecipes = RecipeMap.EMPTY;
    }

    /**
     * Returns all {@link VulcanizerRecipe} instances currently synced to the client, falling back
     * to the integrated server's {@link RecipeMap} or built-in {@link VulcanizerLogic} specs if
     * JEI initializes prior to network recipe sync.
     */
    public static List<VulcanizerRecipe> getVulcanizerRecipes() {
        List<VulcanizerRecipe> collected = collectFromRecipeMap(syncedRecipes);

        if (collected.isEmpty()) {
            Minecraft mc = Minecraft.getInstance();
            MinecraftServer integrated = mc != null ? mc.getSingleplayerServer() : null;
            if (integrated != null) {
                collected = collectFromRecipeMap(integrated.getRecipeManager().recipeMap());
            }
        }

        if (collected.isEmpty()) {
            collected = buildBuiltinFallbackRecipes();
        }

        collected.sort(Comparator
                .comparing((VulcanizerRecipe r) -> BuiltInRegistries.ITEM.getKey(r.result().item().value()).toString())
                .thenComparing(Comparator.comparingInt(VulcanizerRecipe::fluidAmount).reversed())
                .thenComparingInt(VulcanizerRecipe::cookingTime));
        return List.copyOf(collected);
    }

    /**
     * Resolves all item stacks tagged {@code #minecraft:logs} for {@link com.latexcraft.compat.jei.LatexTapRecipeCategory},
     * falling back to vanilla logs if tags have not yet bound.
     */
    public static List<ItemStack> getAllLogStacks() {
        List<ItemStack> logs = new ArrayList<>();

        Minecraft mc = Minecraft.getInstance();
        if (mc != null && mc.level != null) {
            Optional<HolderSet.Named<Item>> levelTag = mc.level.registryAccess()
                    .lookup(Registries.ITEM)
                    .flatMap(reg -> reg.get(ItemTags.LOGS));
            if (levelTag.isPresent()) {
                for (Holder<Item> holder : levelTag.get()) {
                    logs.add(new ItemStack(holder.value()));
                }
            }
        }

        if (logs.isEmpty()) {
            for (Holder<Item> holder : BuiltInRegistries.ITEM.getTagOrEmpty(ItemTags.LOGS)) {
                logs.add(new ItemStack(holder.value()));
            }
        }

        if (logs.isEmpty()) {
            logs.add(new ItemStack(Items.OAK_LOG));
            logs.add(new ItemStack(Items.SPRUCE_LOG));
            logs.add(new ItemStack(Items.BIRCH_LOG));
            logs.add(new ItemStack(Items.JUNGLE_LOG));
            logs.add(new ItemStack(Items.ACACIA_LOG));
            logs.add(new ItemStack(Items.DARK_OAK_LOG));
            logs.add(new ItemStack(Items.MANGROVE_LOG));
            logs.add(new ItemStack(Items.CHERRY_LOG));
            logs.add(new ItemStack(Items.PALE_OAK_LOG));
        }

        return List.copyOf(logs);
    }

    private static List<VulcanizerRecipe> collectFromRecipeMap(RecipeMap map) {
        if (map == null || !MachineRegistry.VULCANIZER_RECIPE_TYPE.isBound()) {
            return new ArrayList<>();
        }
        List<VulcanizerRecipe> list = new ArrayList<>();
        for (RecipeHolder<VulcanizerRecipe> holder : map.byType(MachineRegistry.VULCANIZER_RECIPE_TYPE.get())) {
            if (holder != null && holder.value() != null) {
                list.add(holder.value());
            }
        }
        return list;
    }

    private static List<VulcanizerRecipe> buildBuiltinFallbackRecipes() {
        boolean ifLoaded = IndustrialForegoingCompat.isLoaded();
        List<VulcanizerRecipe> list = new ArrayList<>();

        for (VulcanizerLogic.RecipeSpec spec : VulcanizerLogic.getBuiltinRecipes()) {
            if (spec.requiresIfCompat() && !ifLoaded) {
                continue;
            }

            Optional<Item> outItem = resolveItem(spec.outputId());
            if (outItem.isEmpty()) {
                continue;
            }

            Optional<Ingredient> primary = Optional.empty();
            if (spec.consumesPrimary()) {
                Optional<Item> primaryItem = resolveItem(spec.requiredPrimaryId());
                if (primaryItem.isEmpty()) {
                    continue;
                }
                primary = Optional.of(Ingredient.of(primaryItem.get()));
            }

            Optional<Ingredient> catalyst = Optional.empty();
            if (spec.consumesCatalyst()) {
                List<Item> catalystItems = new ArrayList<>();
                for (String catId : spec.allowedCatalystIds()) {
                    resolveItem(catId).ifPresent(catalystItems::add);
                }
                if (catalystItems.isEmpty()) {
                    continue;
                }
                catalyst = Optional.of(Ingredient.of(catalystItems.toArray(Item[]::new)));
            }

            list.add(new VulcanizerRecipe(
                    primary,
                    catalyst,
                    spec.fluidCostMb(),
                    new ItemStackTemplate(outItem.get(), spec.outputCount()),
                    spec.cookTimeTicks(),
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
