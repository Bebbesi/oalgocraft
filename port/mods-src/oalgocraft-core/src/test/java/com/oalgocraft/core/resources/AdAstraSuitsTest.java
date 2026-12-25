package com.oalgocraft.core.resources;

import static org.junit.jupiter.api.Assertions.assertEquals;

import java.util.TreeSet;
import net.minecraft.world.item.equipment.ArmorType;
import org.junit.jupiter.api.Test;

final class AdAstraSuitsTest {
    @Test
    void namesAllSuitItems() {
        var names = new TreeSet<String>();
        AdAstraSuits.MATERIALS.forEach((name, material) ->
                material.defense().keySet().forEach(type -> names.add(AdAstraSuits.item(name, type))));
        assertEquals("[jet_suit, jet_suit_boots, jet_suit_helmet, jet_suit_pants, netherite_space_boots, "
                + "netherite_space_helmet, netherite_space_pants, netherite_space_suit, space_boots, space_helmet, "
                + "space_pants, space_suit]", names.toString());
    }

    @Test
    void keepsTheProtectionOfTheOriginalMod() {
        assertEquals(15, protection("space"));
        assertEquals(21, protection("netherite_space"));
        assertEquals(24, protection("jet_suit"));
        assertEquals(6, AdAstraSuits.MATERIALS.get("space").defense().get(ArmorType.CHESTPLATE));
    }

    private static int protection(String material) {
        return AdAstraSuits.MATERIALS.get(material).defense().values().stream().mapToInt(Integer::intValue).sum();
    }
}
