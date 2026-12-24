package com.oalgocraft.core.resources;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.world.item.BowItem;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.Items;
import net.minecraft.world.item.enchantment.Repairable;
import org.junit.jupiter.api.Test;

final class LegacyRepairItemsTest {
    @Test
    void everyMaterialIsAValidId() {
        LegacyRepairItems.MATERIALS.values().forEach(material -> Identifier.parse(material.replaceFirst("^#", "")));
    }

    @Test
    void otherItemsHaveNoMaterial() {
        assertNull(LegacyRepairItems.material(Item.class));
        assertNull(LegacyRepairItems.material(BowItem.class));
    }

    @Test
    void resolvesAnItem() {
        var items = LegacyRepairItems.resolve("minecraft:paper", BuiltInRegistries.ITEM).orElseThrow();
        assertEquals(1, items.size());
        assertEquals(Items.PAPER, items.get(0).value());
        assertEquals(items, new Repairable(items).items());
    }

    @Test
    void missingMaterialsAreSkipped() {
        assertTrue(LegacyRepairItems.resolve("jeg:repair_kit", BuiltInRegistries.ITEM).isEmpty());
        assertTrue(LegacyRepairItems.resolve("#aether:no_such_tag", BuiltInRegistries.ITEM).isEmpty());
    }
}
