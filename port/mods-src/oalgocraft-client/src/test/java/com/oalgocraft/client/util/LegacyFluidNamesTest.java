package com.oalgocraft.client.util;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.lang.classfile.ClassFile;
import java.lang.classfile.ClassModel;
import java.util.Map;
import org.junit.jupiter.api.Test;

class LegacyFluidNamesTest {
    private static final Map<String, String> NAMES = Map.of(
            "fluid_type.immersiveengineering.creosote", "Creosote Oil",
            "fluid_type.delightful.eggnog_type", "Eggnog",
            "fluid.enderio.dew", "Dew");

    @Test
    void usesTheOldKeyOnlyWhenTheNewOneIsMissing() {
        assertEquals("Creosote Oil", LegacyFluidNames.find(NAMES, "fluid.immersiveengineering.creosote"));
        assertEquals("Eggnog", LegacyFluidNames.find(NAMES, "fluid.delightful.eggnog"));
        assertNull(LegacyFluidNames.find(NAMES, "fluid.enderio.dew"));
        assertNull(LegacyFluidNames.find(NAMES, "fluid.mod.unknown"));
        assertNull(LegacyFluidNames.find(NAMES, "item.mod.thing"));
    }

    @Test
    void legacyFluidNamesMixinCachesResolutionsInConcurrentHashMap() throws Exception {
        try (var in = getClass().getResourceAsStream("/com/oalgocraft/client/mixin/LegacyFluidNamesMixin.class")) {
            assertNotNull(in, "Missing compiled LegacyFluidNamesMixin");
            ClassModel cm = ClassFile.of().parse(in.readAllBytes());
            boolean hasCacheField = cm.fields().stream()
                    .anyMatch(f -> f.fieldName().stringValue().equals("oalgocraft$legacyFluidCache")
                            && f.fieldType().stringValue().equals("Ljava/util/concurrent/ConcurrentHashMap;"));
            assertTrue(hasCacheField, "LegacyFluidNamesMixin must cache resolved legacy fluid names in a ConcurrentHashMap");
        }
    }
}
