package com.oalgocraft.client.render;

import com.oalgocraft.client.mixin.OalgoClientMixinPlugin;
import java.lang.reflect.Field;
import java.util.List;
import java.util.Map;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.client.model.geom.builders.LayerDefinition;
import net.minecraft.client.model.geom.builders.MaterialDefinition;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.*;

final class PillagerEngineerGeometryTest {

    @Test
    void createBodyLayerHasAllSixBonesChildItemAndFourteenCubes() throws Exception {
        LayerDefinition layer = PillagerEngineerGeometry.createBodyLayer();
        assertNotNull(layer);

        MaterialDefinition material = readField(layer, MaterialDefinition.class);
        assertNotNull(material, "LayerDefinition must carry MaterialDefinition");
        int[] dims = readIntFields(material);
        assertEquals(2, dims.length, "MaterialDefinition should expose texture width and height");
        assertEquals(128, dims[0], "Texture width must be 128");
        assertEquals(128, dims[1], "Texture height must be 128");

        ModelPart root = layer.bakeRoot();
        Map<String, Integer> expectedCubes = Map.of(
                "head", 3,
                "body", 2,
                "right_arm", 3,
                "left_arm", 2,
                "right_leg", 2,
                "left_leg", 2);

        int totalCubes = 0;
        for (Map.Entry<String, Integer> entry : expectedCubes.entrySet()) {
            assertTrue(root.hasChild(entry.getKey()), "Missing top-level bone: " + entry.getKey());
            ModelPart part = root.getChild(entry.getKey());
            int cubes = cubeCount(part);
            assertEquals(entry.getValue(), cubes, "Unexpected cube count for bone " + entry.getKey());
            totalCubes += cubes;
        }
        assertEquals(14, totalCubes, "Total cube count across all 6 bones must be 14");

        ModelPart rightArm = root.getChild("right_arm");
        assertTrue(rightArm.hasChild("item"), "right_arm must include child bone 'item'");
        ModelPart item = rightArm.getChild("item");
        assertEquals(0, cubeCount(item), "item attachment bone must have 0 cubes");
        assertEquals(-2.5F, item.x, 1e-6F);
        assertEquals(9.5F, item.y, 1e-6F);
        assertEquals(-1.0F, item.z, 1e-6F);

        assertEquals(0.0F, root.getChild("head").y, 1e-6F);
        assertEquals(24.0F, root.getChild("body").y, 1e-6F);
        assertEquals(-4.0F, rightArm.x, 1e-6F);
        assertEquals(1.0F, rightArm.y, 1e-6F);
        assertEquals(4.0F, root.getChild("left_arm").x, 1e-6F);
        assertEquals(1.0F, root.getChild("left_arm").y, 1e-6F);
        assertEquals(-2.0F, root.getChild("right_leg").x, 1e-6F);
        assertEquals(12.0F, root.getChild("right_leg").y, 1e-6F);
        assertEquals(2.0F, root.getChild("left_leg").x, 1e-6F);
        assertEquals(12.0F, root.getChild("left_leg").y, 1e-6F);
    }

    @Test
    void mixinPluginGuardsPillagerEngineerMixinByTargetClassExistence() {
        String target = "com.example.cr_aero_structures.client.model.PillagerEngineerModel";
        String mixin = "com.oalgocraft.client.mixin.PillagerEngineerModelMixin";
        assertTrue(OalgoClientMixinPlugin.shouldApplyMixin(target, mixin, target::equals));
        assertFalse(OalgoClientMixinPlugin.shouldApplyMixin(target, mixin, name -> false));
        OalgoClientMixinPlugin plugin = new OalgoClientMixinPlugin();
        assertFalse(plugin.shouldApplyMixin(target, mixin));
    }

    private static int cubeCount(ModelPart part) throws Exception {
        for (Field f : ModelPart.class.getDeclaredFields()) {
            if (List.class.isAssignableFrom(f.getType())) {
                f.setAccessible(true);
                List<?> list = (List<?>) f.get(part);
                return list.size();
            }
        }
        throw new AssertionError("Could not locate cubes list field on ModelPart");
    }

    private static <T> T readField(Object obj, Class<T> fieldType) throws Exception {
        for (Field f : obj.getClass().getDeclaredFields()) {
            if (fieldType.isAssignableFrom(f.getType())) {
                f.setAccessible(true);
                return fieldType.cast(f.get(obj));
            }
        }
        return null;
    }

    private static int[] readIntFields(Object obj) throws Exception {
        int[] vals = new int[2];
        int idx = 0;
        for (Field f : obj.getClass().getDeclaredFields()) {
            if (f.getType() == int.class && idx < vals.length) {
                f.setAccessible(true);
                vals[idx++] = f.getInt(obj);
            }
        }
        return vals;
    }
}
