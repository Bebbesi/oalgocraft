package com.oalgocraft.core.rules;

import org.junit.jupiter.api.Test;

import java.nio.file.Files;
import java.nio.file.Path;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.assertTrue;

final class ItemAgesBookTest {
    private static final String RULES_JSON = """
            {
              "ages": [
                {"id": 1, "name": "Primitive Age"},
                {"id": 2, "name": "Stone Age"},
                {"id": 4, "name": "Bronze Age"},
                {"id": 7, "name": "Renaissance Age"},
                {"id": 8, "name": "Industrial Age"},
                {"id": 9, "name": "Electrical Age"},
                {"id": 13, "name": "Divine Age"},
                {"id": 16, "name": "Age of Singularity"}
              ],
              "fallback_age": 16,
              "exempt_items": ["ftbquests:book"],
              "namespaces": {
                "minecraft": 1,
                "nourished": 1,
                "patchouli": 1,
                "alexsmobs": 2,
                "productivebees": 4,
                "ars_nouveau": 7,
                "modonomicon": 7,
                "pneumaticcraft": 8,
                "enderio": 9,
                "occultism": 13
              }
            }
            """;

    private final AgeRules rules = AgeRules.parse(RULES_JSON);

    @Test
    void modonomiconNourishedGuideResolvesToAgeOneWhileOccultismStaysLocked() {
        int nourishedAge = ItemAges.resolveStackAge(
                rules, "modonomicon:modonomicon", "nourished:nourished_guide", () -> 7);
        assertEquals(1, nourishedAge, "Nourished guide must resolve via nourished namespace (Age 1), not modonomicon (Age 7)");

        int occultismAge = ItemAges.resolveStackAge(
                rules, "modonomicon:modonomicon", "occultism:dictionary_of_spirits", () -> 7);
        assertEquals(13, occultismAge, "Occultism guide must resolve via occultism namespace (Age 13)");

        // Generic modonomicon without a book_id component keeps the container item's Age (7).
        int genericAge = ItemAges.resolveStackAge(rules, "modonomicon:modonomicon", null, () -> 7);
        assertEquals(7, genericAge);
    }

    @Test
    void patchouliGuideBookResolvesByTargetModAndUsesFallbackForUnmappedMods() {
        assertEquals(4, ItemAges.resolveStackAge(
                rules, "patchouli:guide_book", "productivebees:guide", () -> 1));
        assertEquals(8, ItemAges.resolveStackAge(
                rules, "patchouli:guide_book", "pneumaticcraft:book", () -> 1));
        assertEquals(9, ItemAges.resolveStackAge(
                rules, "patchouli:guide_book", "enderio:guide", () -> 1));
        // Unmapped mod book must use fallback_age (16), NOT mob-spawn namespaceAge (1).
        assertEquals(16, ItemAges.resolveStackAge(
                rules, "patchouli:guide_book", "buildinggadgets2:buildinggadgets2book", () -> 1));
        // Generic patchouli book without component falls back to patchouli container Age (1).
        assertEquals(1, ItemAges.resolveStackAge(rules, "patchouli:guide_book", "", () -> 1));
    }

    @Test
    void normalItemsAreUntouchedAndComponentBooksGetDistinctJeiKeys() {
        Object baseKey = new Object();
        assertEquals(2, ItemAges.resolveStackAge(
                rules, "alexsmobs:animal_dictionary", "nourished:nourished_guide", () -> 2));
        assertSame(baseKey, ItemAges.visibilityKeyFor(baseKey, "alexsmobs:animal_dictionary", "nourished:nourished_guide"));
        assertSame(baseKey, ItemAges.visibilityKeyFor(baseKey, "modonomicon:modonomicon", null));

        Object nourishedKey = ItemAges.visibilityKeyFor(baseKey, "modonomicon:modonomicon", "nourished:nourished_guide");
        Object occultismKey = ItemAges.visibilityKeyFor(baseKey, "modonomicon:modonomicon", "occultism:dictionary_of_spirits");
        Object enderioKey = ItemAges.visibilityKeyFor(baseKey, "patchouli:guide_book", "enderio:guide");
        Object pncKey = ItemAges.visibilityKeyFor(baseKey, "patchouli:guide_book", "pneumaticcraft:book");

        assertNotEquals(nourishedKey, occultismKey);
        assertNotEquals(enderioKey, pncKey);
        assertFalse(ItemAges.isComponentBookItem("ars_nouveau:worn_notebook"));
        assertTrue(ItemAges.isComponentBookItem("modonomicon:modonomicon"));
        assertTrue(ItemAges.isComponentBookItem("patchouli:guide_book"));
    }

    @Test
    void shippedAgesJsonKeepsNourishedGuideAtAgeOneAndLocksLaterBooks() throws Exception {
        Path p = Path.of("..", "..", "..", "config", "oalgocraft", "ages.json");
        if (!Files.isRegularFile(p)) return;
        AgeRules shipped = AgeRules.parse(Files.readString(p));

        assertEquals(1, shipped.resolveBook("nourished:nourished_guide").age());
        assertEquals(9, shipped.resolveBook("enderio:guide").age());
        assertEquals(9, shipped.resolveBook("buildinggadgets2:buildinggadgets2book").age());
        assertEquals(13, shipped.resolveBook("occultism:dictionary_of_spirits").age());
        assertEquals(16, shipped.resolveBook("unmapped_test_mod:guide").age());
    }
}
