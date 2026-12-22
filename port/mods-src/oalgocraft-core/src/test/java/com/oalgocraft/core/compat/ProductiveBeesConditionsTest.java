package com.oalgocraft.core.compat;

import com.google.gson.JsonObject;
import java.util.Map;
import net.minecraft.resources.Identifier;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertDoesNotThrow;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertSame;

class ProductiveBeesConditionsTest {
    @Test
    void indexesBeesByFullIdAndByNameWithoutTheirFolder() {
        JsonObject amber = new JsonObject();
        JsonObject dragonsteel = new JsonObject();

        Map<String, JsonObject> indexed = ProductiveBeesConditions.index(Map.of(
                Identifier.parse("productivebees:amber"), amber,
                Identifier.parse("productivebees:compat/iceandfire/fire_dragonsteel"), dragonsteel));

        assertEquals(3, indexed.size());
        assertSame(amber, indexed.get("productivebees:amber"));
        assertSame(dragonsteel, indexed.get("productivebees:fire_dragonsteel"));
        assertSame(dragonsteel, indexed.get("productivebees:compat/iceandfire/fire_dragonsteel"));
    }

    @Test
    void keepsTheNamespaceOfBeesAddedByOtherPacks() {
        JsonObject bee = new JsonObject();
        assertSame(bee, ProductiveBeesConditions.index(Map.of(Identifier.parse("oalgocraft:age/relic"), bee))
                .get("oalgocraft:relic"));
    }

    @Test
    void doesNothingWithoutProductiveBees() {
        assertDoesNotThrow(() -> ProductiveBeesConditions.refresh(null));
    }
}
