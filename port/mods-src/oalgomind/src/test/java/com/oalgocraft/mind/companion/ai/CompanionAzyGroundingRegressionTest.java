package com.oalgocraft.mind.companion.ai;

import com.google.gson.JsonObject;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Set;
import java.util.stream.Stream;
import net.minecraft.core.Holder;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.crafting.Ingredient;
import net.minecraft.world.item.crafting.display.SlotDisplay;
import net.neoforged.neoforge.common.crafting.ICustomIngredient;
import net.neoforged.neoforge.common.crafting.IngredientType;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

/**
 * Regression tests for the Azy live grounding, crafting, schematic truthfulness, and modded-dimension mining fixes.
 */
class CompanionAzyGroundingRegressionTest {

    @Test
    void customIngredientDoesNotThrowUnsupportedOperationException() {
        ICustomIngredient custom = new ICustomIngredient() {
            @Override
            public boolean test(ItemStack stack) {
                return false;
            }

            @Override
            public Stream<Holder<Item>> items() {
                return Stream.empty();
            }

            @Override
            public boolean isSimple() {
                return false;
            }

            @Override
            public IngredientType<?> getType() {
                return null;
            }

            @Override
            public SlotDisplay display() {
                return SlotDisplay.Empty.INSTANCE;
            }
        };

        Ingredient ing = new Ingredient(custom);
        assertTrue(ing.isCustom(), "Ingredient backed by ICustomIngredient must report isCustom() == true");
        Map<String, Set<String>> dynamicTags = new LinkedHashMap<>();
        int[] altCounter = {0};

        // Previously threw UnsupportedOperationException: Cannot retrieve values from custom ingredient!
        String key = CompanionCraftingHelper.resolveIngredientKey(ing, dynamicTags, altCounter);
        assertEquals("", key);
    }

    @Test
    void buildCompletionOutcomeFailsWhenZeroBlocksPlacedDueToMissingMaterials() {
        Map<String, Integer> missing = new LinkedHashMap<>();
        missing.put("minecraft:oak_planks", 200);
        missing.put("minecraft:cobblestone", 155);

        CompanionTaskQueue.StepOutcome outcome = CompanionSchematicStudio.buildCompletionOutcome(
                "custom_house_oak_9x9", 0, 0, 355, 0, 0, 355, missing
        );

        assertTrue(outcome.done());
        assertFalse(outcome.success(), "Zero placed blocks with 355 missing MUST fail, not succeed");
        assertTrue(outcome.error().contains("MISSING_MATERIALS"));
        assertNotNull(outcome.resultJson());
        JsonObject r = outcome.resultJson();
        assertFalse(r.get("ok").getAsBoolean());
        assertEquals("MISSING_MATERIALS", r.get("code").getAsString());
        assertEquals(0, r.get("placed").getAsInt());
        assertEquals(355, r.get("skippedMissing").getAsInt());
        assertEquals(200, r.getAsJsonObject("missingMaterials").get("minecraft:oak_planks").getAsInt());
    }

    @Test
    void buildCompletionOutcomeSucceedsWhenBlocksPlacedOrAlreadyMatching() {
        CompanionTaskQueue.StepOutcome placedOk = CompanionSchematicStudio.buildCompletionOutcome(
                "cozy_cottage_7x7", 120, 5, 0, 0, 3, 125, Map.of()
        );
        assertTrue(placedOk.done());
        assertTrue(placedOk.success());
        assertEquals(120, placedOk.resultJson().get("placed").getAsInt());

        CompanionTaskQueue.StepOutcome alreadyBuilt = CompanionSchematicStudio.buildCompletionOutcome(
                "cozy_cottage_7x7", 0, 125, 0, 0, 0, 125, Map.of()
        );
        assertTrue(alreadyBuilt.done());
        assertTrue(alreadyBuilt.success(), "Already-matching schematic should still succeed");
    }

    @Test
    void stoneMiningQueryMatchesModdedStoneBlocksAndRejectsRedstoneOrUtilityBlocks() {
        // Vanilla & modded stone blocks in modded dimensions (e.g., latexcraft:latex_dimension)
        assertTrue(CompanionActionExecutor.matchesBlockQuery("minecraft:stone", false, false, Set.of(), "stone"));
        assertTrue(CompanionActionExecutor.matchesBlockQuery("minecraft:basalt", false, false, Set.of(), "pietra"));
        assertTrue(CompanionActionExecutor.matchesBlockQuery("minecraft:tuff", false, false, Set.of(), "roccia"));
        assertTrue(CompanionActionExecutor.matchesBlockQuery("minecraft:calcite", false, false, Set.of(), "stone"));
        assertTrue(CompanionActionExecutor.matchesBlockQuery("minecraft:blackstone", false, false, Set.of(), "stone"));
        assertTrue(CompanionActionExecutor.matchesBlockQuery("latexcraft:latex_stone", false, false, Set.of(), "stone"));
        assertTrue(CompanionActionExecutor.matchesBlockQuery("latexcraft:dark_rock", false, false, Set.of(), "roccia"));
        assertTrue(CompanionActionExecutor.matchesBlockQuery("create:crimsite_slate", false, false, Set.of(), "stone"));
        assertTrue(CompanionActionExecutor.matchesBlockQuery("modpack:white_marble", false, false, Set.of(), "pietra"));
        assertTrue(CompanionActionExecutor.matchesBlockQuery(
                "latexcraft:custom_mineral_block", false, false, Set.of("c:stones"), "stone"
        ));
        assertTrue(CompanionActionExecutor.matchesBlockQuery(
                "latexcraft:custom_base", false, false, Set.of("#minecraft:base_stone_overworld"), "roccia"
        ));

        // Must NOT match non-structural utility/ore blocks containing "stone"
        assertFalse(CompanionActionExecutor.matchesBlockQuery("minecraft:redstone_ore", false, true, Set.of(), "stone"));
        assertFalse(CompanionActionExecutor.matchesBlockQuery("minecraft:glowstone", false, false, Set.of(), "stone"));
        assertFalse(CompanionActionExecutor.matchesBlockQuery("minecraft:grindstone", false, false, Set.of(), "stone"));
        assertFalse(CompanionActionExecutor.matchesBlockQuery("minecraft:lodestone", false, false, Set.of(), "stone"));
    }
}
