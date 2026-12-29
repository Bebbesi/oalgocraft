package com.latexcraft;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.junit.jupiter.api.Assumptions.assumeTrue;

import com.latexcraft.client.fbx.FbxFluffMaskMath;
import com.latexcraft.client.fbx.FbxFluffMaskMath.PartAction;
import com.latexcraft.client.fbx.FbxFluffMaskMath.PartFluffPlan;
import com.latexcraft.client.fbx.FbxRetargeter.BoneRole;
import com.latexcraft.config.LatexClientConfig;
import java.io.IOException;
import java.lang.reflect.InvocationHandler;
import java.lang.reflect.Method;
import java.lang.reflect.Proxy;
import java.net.URL;
import java.net.URLClassLoader;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Arrays;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;

/**
 * Unit and live {@code Callie.fbx} tests for outfit-driven elbow &amp; leg/calf fluff hiding.
 */
class FbxFluffMaskTest {

    @Test
    void outfitHideMaskCoversExactUncoveredVsCoveredCombinations() {
        // Uncovered or non-covering wearables -> HIDE_NONE
        assertEquals(FbxFluffMaskMath.HIDE_NONE,
                FbxFluffMaskMath.computeHideMask(false, false, false, false, false, false));

        // Elbow-only triggers: catsuit chest or gloves
        assertEquals(FbxFluffMaskMath.HIDE_ELBOW_FLUFF,
                FbxFluffMaskMath.computeHideMask(true, false, false, false, false, false));
        assertEquals(FbxFluffMaskMath.HIDE_ELBOW_FLUFF,
                FbxFluffMaskMath.computeHideMask(false, false, true, false, false, false));

        // Leg-only triggers: catsuit legs, boots, rs legs, or rs boots
        assertEquals(FbxFluffMaskMath.HIDE_LEG_FLUFF,
                FbxFluffMaskMath.computeHideMask(false, true, false, false, false, false));
        assertEquals(FbxFluffMaskMath.HIDE_LEG_FLUFF,
                FbxFluffMaskMath.computeHideMask(false, false, false, true, false, false));
        assertEquals(FbxFluffMaskMath.HIDE_LEG_FLUFF,
                FbxFluffMaskMath.computeHideMask(false, false, false, false, true, false));
        assertEquals(FbxFluffMaskMath.HIDE_LEG_FLUFF,
                FbxFluffMaskMath.computeHideMask(false, false, false, false, false, true));

        // Both triggers
        assertEquals(FbxFluffMaskMath.HIDE_BOTH,
                FbxFluffMaskMath.computeHideMask(true, true, false, false, false, false));
        assertEquals(FbxFluffMaskMath.HIDE_BOTH,
                FbxFluffMaskMath.computeHideMask(false, false, true, true, false, false));
        assertEquals(FbxFluffMaskMath.HIDE_BOTH,
                FbxFluffMaskMath.computeHideMask(false, false, true, false, true, true));
    }

    @Test
    void syntheticRigClassifiesFluffAndRejectsArmBanglesAndFullBody() {
        int[] roleToBone = new int[BoneRole.values().length];
        Arrays.fill(roleToBone, -1);
        roleToBone[BoneRole.CHEST.ordinal()] = 1;
        roleToBone[BoneRole.LEFT_UPPER_ARM.ordinal()] = 2;
        roleToBone[BoneRole.LEFT_LOWER_ARM.ordinal()] = 3;
        roleToBone[BoneRole.LEFT_LOWER_LEG.ordinal()] = 4;

        // 1. Combined elbow (16 verts) + leg (16 verts)
        short[] combinedIdx = new short[32 * 4];
        for (int v = 0; v < 16; v++) {
            combinedIdx[v * 4] = 3;
        }
        for (int v = 16; v < 32; v++) {
            combinedIdx[v * 4] = 4;
        }
        int[] combinedQuads = {
                0, 1, 2, 3,
                4, 5, 6, 7,
                16, 17, 18, 19,
                20, 21, 22, 23
        };
        PartFluffPlan combined = FbxFluffMaskMath.analyzePart(roleToBone, combinedIdx, 0, 32, combinedQuads);
        assertTrue(combined.isFluffPart());
        assertTrue(combined.hasElbow());
        assertTrue(combined.hasLeg());
        assertEquals(PartAction.PASS_THROUGH, combined.actionForMask(FbxFluffMaskMath.HIDE_NONE));
        assertEquals(PartAction.FILTERED_QUADS, combined.actionForMask(FbxFluffMaskMath.HIDE_ELBOW_FLUFF));
        assertEquals(PartAction.FILTERED_QUADS, combined.actionForMask(FbxFluffMaskMath.HIDE_LEG_FLUFF));
        assertEquals(PartAction.HIDE_ALL, combined.actionForMask(FbxFluffMaskMath.HIDE_BOTH));
        assertEquals(8, combined.quadsForMask(FbxFluffMaskMath.HIDE_ELBOW_FLUFF).length);
        assertEquals(8, combined.quadsForMask(FbxFluffMaskMath.HIDE_LEG_FLUFF).length);
        assertNull(combined.quadsForMask(FbxFluffMaskMath.HIDE_BOTH));

        // 2. Elbow-only fluff -> HIDE_ALL when HIDE_ELBOW_FLUFF, PASS_THROUGH when HIDE_LEG_FLUFF
        short[] elbowIdx = new short[20 * 4];
        for (int v = 0; v < 20; v++) {
            elbowIdx[v * 4] = 3;
        }
        int[] elbowQuads = {0, 1, 2, 3, 4, 5, 6, 7};
        PartFluffPlan elbowOnly = FbxFluffMaskMath.analyzePart(roleToBone, elbowIdx, 0, 20, elbowQuads);
        assertTrue(elbowOnly.hasElbow());
        assertFalse(elbowOnly.hasLeg());
        assertEquals(PartAction.HIDE_ALL, elbowOnly.actionForMask(FbxFluffMaskMath.HIDE_ELBOW_FLUFF));
        assertEquals(PartAction.PASS_THROUGH, elbowOnly.actionForMask(FbxFluffMaskMath.HIDE_LEG_FLUFF));

        // 3. Leg-only fluff
        short[] legIdx = new short[20 * 4];
        for (int v = 0; v < 20; v++) {
            legIdx[v * 4] = 4;
        }
        PartFluffPlan legOnly = FbxFluffMaskMath.analyzePart(roleToBone, legIdx, 0, 20, elbowQuads);
        assertFalse(legOnly.hasElbow());
        assertTrue(legOnly.hasLeg());
        assertEquals(PartAction.PASS_THROUGH, legOnly.actionForMask(FbxFluffMaskMath.HIDE_ELBOW_FLUFF));
        assertEquals(PartAction.HIDE_ALL, legOnly.actionForMask(FbxFluffMaskMath.HIDE_LEG_FLUFF));

        // 4. Arm bangles (100% UPPER_ARM) -> must NOT match
        short[] bangleIdx = new short[20 * 4];
        for (int v = 0; v < 20; v++) {
            bangleIdx[v * 4] = 2;
        }
        assertFalse(FbxFluffMaskMath.analyzePart(roleToBone, bangleIdx, 0, 20, elbowQuads).isFluffPart());

        // 5. Full-body mesh containing CHEST -> must NOT match
        short[] bodyIdx = new short[20 * 4];
        for (int v = 0; v < 19; v++) {
            bodyIdx[v * 4] = 3;
        }
        bodyIdx[19 * 4] = 1;
        assertFalse(FbxFluffMaskMath.analyzePart(roleToBone, bodyIdx, 0, 20, elbowQuads).isFluffPart());
    }

    private static Path findProjectRoot() {
        Path dir = Path.of("").toAbsolutePath().normalize();
        for (int i = 0; i < 6 && dir != null; i++) {
            if (Files.isRegularFile(dir.resolve("settings.gradle"))) {
                return dir;
            }
            dir = dir.getParent();
        }
        return Path.of("").toAbsolutePath().normalize();
    }

    @Test
    void liveCallieFbxMatchesOnlyExtraFluffPartWithZeroFalsePositives() throws Exception {
        Path root = findProjectRoot();
        Path callieFbx = root.resolve(Path.of("blender_work", "ref", "Callie.fbx"));
        Path callieJson = root.resolve(Path.of("blender_work", "ref", "Callie.json"));
        Path fbxSkinsJar = root.resolve(Path.of("libs", "fbxskins-1.3.0.jar"));
        assumeTrue(Files.isRegularFile(callieFbx), "Skipping live Callie.fbx fixture test (fixture not present)");
        assumeTrue(Files.isRegularFile(callieJson), "Skipping live Callie.json fixture test (fixture not present)");
        assumeTrue(Files.isRegularFile(fbxSkinsJar), "Skipping live fbxskins jar test (jar not present)");

        byte[] bytes = Files.readAllBytes(callieFbx);
        try (URLClassLoader loader = new URLClassLoader(
                new URL[]{fbxSkinsJar.toUri().toURL()},
                FbxFluffMaskTest.class.getClassLoader()
        )) {
            Class<?> msCls = loader.loadClass("dev.fbxskins.model.ModelSettings");
            Class<?> bakerCls = loader.loadClass("dev.fbxskins.model.SkinBaker");
            Class<?> imagesCls = loader.loadClass("dev.fbxskins.model.SkinBaker$Images");
            Class<?> resultCls = loader.loadClass("dev.fbxskins.model.SkinBaker$Result");
            Class<?> modelCls = loader.loadClass("dev.fbxskins.model.SkinModel");
            Class<?> partCls = loader.loadClass("dev.fbxskins.model.SkinModel$Part");
            Class<?> roleCls = loader.loadClass("dev.fbxskins.model.Role");

            Object loaded = msCls.getMethod("load", Path.class).invoke(null, callieJson);
            Object effective = msCls.getMethod("effective").invoke(loaded);

            InvocationHandler handler = (proxy, method, args) -> switch (method.getName()) {
                case "guessable" -> List.of();
                case "model" -> "Callie";
                case "encodePng" -> new byte[0];
                case "cache" -> Map.of();
                default -> null;
            };
            Object noImages = Proxy.newProxyInstance(loader, new Class<?>[]{imagesCls}, handler);

            Method bake = bakerCls.getMethod("bake", byte[].class, msCls, imagesCls, int.class);
            Object result = bake.invoke(null, bytes, effective, noImages, 1024);
            Object model = resultCls.getMethod("model").invoke(result);

            short[] boneIndices = (short[]) modelCls.getField("boneIndices").get(model);
            @SuppressWarnings("unchecked")
            List<Object> parts = (List<Object>) modelCls.getField("parts").get(model);
            Method boneMethod = modelCls.getMethod("bone", roleCls);

            int[] roleToBone = new int[BoneRole.values().length];
            Arrays.fill(roleToBone, -1);
            for (BoneRole br : BoneRole.values()) {
                try {
                    @SuppressWarnings({"unchecked", "rawtypes"})
                    Object roleConst = Enum.valueOf((Class<Enum>) roleCls, br.name());
                    roleToBone[br.ordinal()] = (int) boneMethod.invoke(model, roleConst);
                } catch (IllegalArgumentException ignored) {
                }
            }

            Method firstVertexM = partCls.getMethod("firstVertex");
            Method vertexCountM = partCls.getMethod("vertexCount");
            Method quadsM = partCls.getMethod("quads");

            int matchedParts = 0;
            int matchedIndex = -1;
            PartFluffPlan matchedPlan = null;
            int matchedTotalQuads = 0;
            for (int i = 0; i < parts.size(); i++) {
                Object p = parts.get(i);
                int firstVertex = (int) firstVertexM.invoke(p);
                int vertexCount = (int) vertexCountM.invoke(p);
                int[] quads = (int[]) quadsM.invoke(p);
                PartFluffPlan plan = FbxFluffMaskMath.analyzePart(
                        roleToBone, boneIndices, firstVertex, vertexCount, quads
                );
                if (plan.isFluffPart()) {
                    matchedParts++;
                    matchedIndex = i;
                    matchedPlan = plan;
                    matchedTotalQuads = quads.length;
                }
            }

            assertEquals(1, matchedParts, "Exactly ONE Callie part (Body_ExtraFluff) must match");
            assertEquals(6, matchedIndex, "Callie Body_ExtraFluff is expected at baked part index 6");
            assertNotNull(matchedPlan);
            assertTrue(matchedPlan.hasElbow());
            assertTrue(matchedPlan.hasLeg());
            assertTrue(matchedPlan.quadsWithoutElbow().length > 0);
            assertTrue(matchedPlan.quadsWithoutLeg().length > 0);
            assertEquals(matchedTotalQuads,
                    matchedPlan.quadsWithoutElbow().length + matchedPlan.quadsWithoutLeg().length);
            assertEquals(PartAction.HIDE_ALL, matchedPlan.actionForMask(FbxFluffMaskMath.HIDE_BOTH));
        }
    }

    @Test
    void clientConfigAutoHideAvatarFluffToggleAndReset() {
        try {
            LatexClientConfig.resetAll();
            assertTrue(LatexClientConfig.autoHideAvatarFluff());
            LatexClientConfig.setAutoHideAvatarFluff(false);
            assertFalse(LatexClientConfig.autoHideAvatarFluff());
            LatexClientConfig.resetAll();
            assertTrue(LatexClientConfig.autoHideAvatarFluff());
        } finally {
            LatexClientConfig.resetAll();
        }
    }
}
