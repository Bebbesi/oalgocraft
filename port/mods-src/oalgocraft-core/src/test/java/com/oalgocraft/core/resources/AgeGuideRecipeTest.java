package com.oalgocraft.core.resources;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.HashSet;
import java.util.Set;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

final class AgeGuideRecipeTest {
    @Test
    void ageGuideRecipeAvoidsAntiqueAtlasAndAetherBookCollisions() throws Exception {
        try (InputStream in = AgeGuideRecipeTest.class.getClassLoader()
                .getResourceAsStream("data/oalgocraft/recipe/age_guide.json")) {
            assertNotNull(in, "data/oalgocraft/recipe/age_guide.json missing from classpath");
            JsonObject root = JsonParser.parseReader(new InputStreamReader(in, StandardCharsets.UTF_8)).getAsJsonObject();
            assertEquals("minecraft:crafting_shapeless", root.get("type").getAsString());
            assertEquals("oalgocraft:age_guide", root.getAsJsonObject("result").get("id").getAsString());

            JsonArray ingredients = root.getAsJsonArray("ingredients");
            Set<String> items = new HashSet<>();
            for (JsonElement el : ingredients) {
                items.add(el.getAsString());
            }
            assertTrue(items.contains("minecraft:book"));
            assertFalse(items.contains("minecraft:compass"),
                    "book + compass collides with antiqueatlas:empty_antique_atlas");
            assertFalse(items.contains("minecraft:flint"),
                    "book + flint collides with aether:book_of_lore");
            assertEquals(Set.of("minecraft:book", "minecraft:stick"), items);
        }
    }
}
