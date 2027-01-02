package com.latexcraft.v3.weapon.tactical;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.ModIds;
import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v3.weapon.tactical.OmegaBossTarget.Category;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import java.util.regex.Pattern;
import java.util.stream.Stream;
import javax.imageio.ImageIO;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.fml.loading.FMLLoader;
import net.neoforged.neoforge.registries.DeferredHolder;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Comprehensive verification suite for Wave 2 V3 Tactical Shields, Mobility Gear, and the Omega
 * Boss Locator Compass ({@link ModTacticalGearV3}):
 * <ol>
 *   <li>{@code v3_ferro_polymer_riot_shield}</li>
 *   <li>{@code v3_prismatic_barrier_aegis}</li>
 *   <li>{@code v3_elastomer_grappling_hook} (+ {@code v3_elastomer_grapple_hook} entity)</li>
 *   <li>{@code v3_omega_boss_locator_compass} (15 Wave 2 Boss Mega-Arenas, Cathedrals &amp; Dungeons)</li>
 * </ol>
 */
class TacticalGearV3Test {

    private static final Set<Double> VALID_MC_ROTATIONS = Set.of(-45.0, -22.5, 0.0, 22.5, 45.0);

    private static final List<String> REQUIRED_DISPLAY_SLOTS = List.of(
            "gui",
            "ground",
            "fixed",
            "head",
            "thirdperson_righthand",
            "thirdperson_lefthand",
            "firstperson_righthand",
            "firstperson_lefthand"
    );

    private static final List<String> EXPECTED_BOSS_ARENAS = List.of(
            "v3_boss_arena_caldera_crucible",
            "v3_boss_arena_fanatic_basilica",
            "v3_boss_arena_abyssal_maw",
            "v3_boss_arena_titan_foundry",
            "v3_boss_arena_prismatic_sanctum",
            "v3_boss_arena_brood_nexus"
    );

    private static final List<String> EXPECTED_CATHEDRALS = List.of(
            "v3_str_col_cathedral_grand_basilica",
            "v3_str_col_cathedral_crimson_abbey",
            "v3_str_col_cathedral_obsidian_pantheon"
    );

    private static final List<String> EXPECTED_DUNGEONS = List.of(
            "v3_str_dung_fanatic_catacombs",
            "v3_str_dung_flooded_biolum_vault",
            "v3_str_dung_molten_crucible_mines",
            "v3_str_dung_abyssal_geode_prison",
            "v3_str_dung_containment_sublevel9",
            "v3_str_dung_deep_elastomer_reliquary"
    );

    private static final Pattern BARE_PERCENT_PATTERN = Pattern.compile("%(?![%s])");

    private static Path moduleRoot;
    private static Path mainRes;
    private static Path tacticalJavaDir;
    private static Path fragmentPath;

    @BeforeAll
    static void locateRoots() {
        Path cursor = Path.of("").toAbsolutePath().normalize();
        while (cursor != null && !Files.isRegularFile(cursor.resolve("build.gradle"))) {
            cursor = cursor.getParent();
        }
        assertNotNull(cursor, "Could not locate latexcraft module root");
        moduleRoot = cursor;
        mainRes = moduleRoot.resolve(Path.of("src", "main", "resources"));
        tacticalJavaDir = moduleRoot.resolve(
                Path.of("src", "main", "java", "com", "latexcraft", "v3", "weapon", "tactical")
        );
        fragmentPath = moduleRoot.resolve(Path.of("tools", "v3_fragments", "lc2_wpn_tools_shields.json"));
    }

    @Test
    void deferredRegistersExposeExactFourItemsAndGrappleEntityWithoutIdCollisions() throws Exception {
        assertEquals(4, TacticalGearIds.REGISTERED_ITEM_IDS.size());
        assertEquals(1, TacticalGearIds.REGISTERED_ENTITY_IDS.size());
        assertEquals(4, new HashSet<>(TacticalGearIds.REGISTERED_ITEM_IDS).size());

        Set<String> v1Ids = new HashSet<>(ModIds.ALL_CANONICAL_IDS);
        Set<String> v2Ids = new HashSet<>(ModIdsV2.ALL_V2_ITEM_IDS);
        for (String id : TacticalGearIds.REGISTERED_ITEM_IDS) {
            assertTrue(TacticalGearIds.isValidPath(id), "Invalid item path: " + id);
            assertFalse(v1Ids.contains(id), "Collision with v1 ID: " + id);
            assertFalse(v2Ids.contains(id), "Collision with v2 ID: " + id);
        }

        // Verify bootstrap module static method contracts via reflection (bootstrap-free)
        assertNotNull(ModTacticalGearV3.class.getMethod("register", IEventBus.class));
        assertNotNull(ModTacticalGearV3.class.getMethod("registerGameEvents", IEventBus.class));

        // Inspect live DeferredRegister entries when NeoForge FML test harness is active
        if (FMLLoader.getCurrentOrNull() != null) {
            Set<String> registeredItems = new HashSet<>();
            for (DeferredHolder<?, ?> h : ModTacticalGearV3.ITEMS.getEntries()) {
                registeredItems.add(h.getId().getPath());
            }
            assertEquals(Set.copyOf(TacticalGearIds.REGISTERED_ITEM_IDS), registeredItems);
            assertEquals(4, registeredItems.size());

            Set<String> registeredEntities = new HashSet<>();
            for (DeferredHolder<?, ?> h : ModTacticalGearV3.ENTITY_TYPES.getEntries()) {
                registeredEntities.add(h.getId().getPath());
            }
            assertEquals(Set.copyOf(TacticalGearIds.REGISTERED_ENTITY_IDS), registeredEntities);
            assertEquals(1, registeredEntities.size());

            // Null bus must be safe no-op
            ModTacticalGearV3.register(null);
            ModTacticalGearV3.registerGameEvents(null);
        }
    }

    @Test
    void omegaBossLocatorCoversAllSixBossArenasThreeCathedralsAndSixDungeons() {
        assertEquals(15, OmegaBossTarget.values().length);

        List<String> bossIds = OmegaBossTarget.byCategory(Category.BOSS_ARENA).stream()
                .map(OmegaBossTarget::structureId).toList();
        List<String> cathIds = OmegaBossTarget.byCategory(Category.FANATIC_CATHEDRAL).stream()
                .map(OmegaBossTarget::structureId).toList();
        List<String> dungIds = OmegaBossTarget.byCategory(Category.UNDERGROUND_DUNGEON).stream()
                .map(OmegaBossTarget::structureId).toList();

        assertEquals(EXPECTED_BOSS_ARENAS, bossIds);
        assertEquals(EXPECTED_CATHEDRALS, cathIds);
        assertEquals(EXPECTED_DUNGEONS, dungIds);

        Set<String> uniqueIds = new HashSet<>();
        for (OmegaBossTarget target : OmegaBossTarget.values()) {
            assertTrue(uniqueIds.add(target.structureId()), "Duplicate target ID: " + target.structureId());
            assertEquals("latexcraft:" + target.structureId(), target.structureKey().identifier().toString());
            assertTrue(target.nameKey().startsWith("compass.latexcraft.v3_omega_target."));
        }

        // Safe wrap-around indexing & cycling
        assertEquals(OmegaBossTarget.CALDERA_CRUCIBLE, OmegaBossTarget.byIndex(0));
        assertEquals(OmegaBossTarget.CALDERA_CRUCIBLE, OmegaBossTarget.byIndex(15));
        assertEquals(OmegaBossTarget.DEEP_ELASTOMER_RELIQUARY, OmegaBossTarget.byIndex(-1));
        assertEquals(1, TacticalGearMath.cycleTargetIndex(0, 15));
        assertEquals(0, TacticalGearMath.cycleTargetIndex(14, 15));
    }

    @Test
    void pureJavaShieldPrismaticGrappleAndFallCushionMathHoldInvariants() {
        // 1. Riot Shield knockback reflection
        TacticalGearMath.Vec3d kb = TacticalGearMath.computeShieldKnockback(
                3.0, 4.0,
                TacticalGearMath.RIOT_SHIELD_KNOCKBACK_HORIZONTAL,
                TacticalGearMath.RIOT_SHIELD_KNOCKBACK_VERTICAL
        );
        assertEquals(0.6 * TacticalGearMath.RIOT_SHIELD_KNOCKBACK_HORIZONTAL, kb.x(), 1e-6);
        assertEquals(0.8 * TacticalGearMath.RIOT_SHIELD_KNOCKBACK_HORIZONTAL, kb.z(), 1e-6);
        assertEquals(TacticalGearMath.RIOT_SHIELD_KNOCKBACK_VERTICAL, kb.y(), 1e-6);

        TacticalGearMath.Vec3d zeroKb = TacticalGearMath.computeShieldKnockback(0.0, 0.0, 1.0, 0.3);
        assertEquals(0.0, zeroKb.x(), 1e-6);
        assertEquals(0.0, zeroKb.z(), 1e-6);
        assertTrue(Double.isFinite(zeroKb.y()));

        // 2. Prismatic Barrier Aegis minor Absorption restoration + cap + no downgrade
        assertEquals(2.0F, TacticalGearMath.computeRestoredAbsorption(0.0F, 4.0F, 2.0F, 4.0F), 1e-5F);
        assertEquals(4.0F, TacticalGearMath.computeRestoredAbsorption(2.0F, 4.0F, 2.0F, 4.0F), 1e-5F);
        assertEquals(4.0F, TacticalGearMath.computeRestoredAbsorption(3.5F, 4.0F, 2.0F, 4.0F), 1e-5F);
        // Never downgrades higher pre-existing Golden Apple absorption
        assertEquals(8.0F, TacticalGearMath.computeRestoredAbsorption(8.0F, 8.0F, 2.0F, 4.0F), 1e-5F);

        // Prismatic ring sampling
        for (int i = 0; i < TacticalGearMath.PRISMATIC_PULSE_POINTS; i++) {
            TacticalGearMath.Vec3d pt = TacticalGearMath.samplePrismaticRingPoint(
                    10.0, 64.0, -5.0, i, TacticalGearMath.PRISMATIC_PULSE_POINTS, TacticalGearMath.PRISMATIC_PULSE_RADIUS
            );
            double horiz = Math.hypot(pt.x() - 10.0, pt.z() + 5.0);
            assertEquals(TacticalGearMath.PRISMATIC_PULSE_RADIUS, horiz, 1e-5);
        }

        // 3. Elastomer Grappling Hook pull velocity & speed cap
        TacticalGearMath.Vec3d pull = TacticalGearMath.computeGrapplePullVelocity(
                0.0, 64.0, 0.0,
                30.0, 80.0, 0.0,
                0.0, 0.0, 0.0
        );
        assertTrue(pull.x() > 0.3 && pull.y() > 0.2, "Grapple must pull upward and forward across chasms");
        double pullMag = Math.sqrt(pull.x() * pull.x() + pull.y() * pull.y() + pull.z() * pull.z());
        assertTrue(pullMag <= TacticalGearMath.GRAPPLE_MAX_PULL_SPEED + 1e-6);

        TacticalGearMath.Vec3d vault = TacticalGearMath.computeGrappleVaultBoost(0.4, 0.1, -0.2);
        assertTrue(vault.y() >= TacticalGearMath.GRAPPLE_VAULT_UPWARD_BOOST - 1e-6);

        // 4. Fall-damage cushioning
        assertEquals(0.0, TacticalGearMath.computeCushionedFallDistance(20.0, true), 1e-6);
        assertEquals(0.0F, TacticalGearMath.computeCushionedFallMultiplier(1.0F, 24.0, true, true), 1e-6F);
        assertEquals(6.0, TacticalGearMath.computeCushionedFallDistance(30.0, true), 1e-6);
        assertEquals(
                TacticalGearMath.GRAPPLE_CUSHION_RESIDUAL_MULTIPLIER,
                TacticalGearMath.computeCushionedFallMultiplier(1.0F, 30.0, true, true),
                1e-6F
        );
        assertEquals(
                TacticalGearMath.GRAPPLE_PASSIVE_HOLD_MULTIPLIER,
                TacticalGearMath.computeCushionedFallMultiplier(1.0F, 12.0, false, true),
                1e-6F
        );

        // 5. Guiding beam sampling
        TacticalGearMath.Vec3d beamEnd = TacticalGearMath.sampleGuidingBeamPoint(
                0.0, 64.0, 0.0, 120.0, 0.0,
                TacticalGearMath.OMEGA_COMPASS_BEAM_STEPS - 1,
                TacticalGearMath.OMEGA_COMPASS_BEAM_STEPS,
                TacticalGearMath.OMEGA_COMPASS_BEAM_LENGTH_BLOCKS
        );
        assertEquals(TacticalGearMath.OMEGA_COMPASS_BEAM_LENGTH_BLOCKS, beamEnd.x(), 1e-5);
        assertEquals(0.0, beamEnd.z(), 1e-5);
    }

    @Test
    void commonSourcesAreDedicatedServerSafeAndUseExpectedMc264Apis() throws IOException {
        List<Path> commonFiles;
        try (Stream<Path> walk = Files.list(tacticalJavaDir)) {
            commonFiles = walk
                    .filter(Files::isRegularFile)
                    .filter(p -> p.getFileName().toString().endsWith(".java"))
                    .sorted()
                    .toList();
        }
        assertTrue(commonFiles.size() >= 9, "Expected >= 9 common tactical Java files, got " + commonFiles.size());
        for (Path f : commonFiles) {
            String src = Files.readString(f, StandardCharsets.UTF_8);
            assertFalse(src.contains("net.minecraft.client"), f.getFileName() + " must not reference client classes");
            assertFalse(src.contains("com.mojang.blaze3d"), f.getFileName() + " must not reference blaze3d");
        }

        String riotSrc = Files.readString(tacticalJavaDir.resolve("FerroPolymerRiotShieldItem.java"), StandardCharsets.UTF_8);
        assertTrue(riotSrc.contains("DataComponents.BLOCKS_ATTACKS"));
        assertTrue(riotSrc.contains("ModEffectsV2.applyBlackGooCoating("));
        assertTrue(riotSrc.contains("GooImmunityHelper.hasGooImmunity("));

        String aegisSrc = Files.readString(tacticalJavaDir.resolve("PrismaticBarrierAegisItem.java"), StandardCharsets.UTF_8);
        assertTrue(aegisSrc.contains("DataComponents.BLOCKS_ATTACKS"));
        assertTrue(aegisSrc.contains("MobEffects.ABSORPTION"));
        assertTrue(aegisSrc.contains("setAbsorptionAmount("));

        String compassSrc = Files.readString(tacticalJavaDir.resolve("OmegaBossLocatorCompassItem.java"), StandardCharsets.UTF_8);
        assertTrue(compassSrc.contains("findNearestMapStructure("));
        assertTrue(compassSrc.contains("ModDimensionV2.LATEX_DIMENSION_KEY"));
        assertTrue(compassSrc.contains("sendOverlayMessage("));
    }

    @Test
    void mc264ItemsModelsAndBlissSafeTexturesPassStrictAudit() throws IOException {
        // 1. MC 26.4 items/*.json
        for (String shieldId : TacticalGearIds.SHIELD_ITEM_IDS) {
            JsonObject def = readJsonNoBom(mainRes.resolve(Path.of("assets", "latexcraft", "items", shieldId + ".json")));
            JsonObject model = def.getAsJsonObject("model");
            assertEquals("minecraft:condition", model.get("type").getAsString());
            assertEquals("minecraft:using_item", model.get("property").getAsString());
            assertEquals("latexcraft:item/" + shieldId, model.getAsJsonObject("on_false").get("model").getAsString());
            assertEquals("latexcraft:item/" + shieldId + "_blocking", model.getAsJsonObject("on_true").get("model").getAsString());
        }
        for (String simpleId : List.of(
                TacticalGearIds.ELASTOMER_GRAPPLING_HOOK,
                TacticalGearIds.OMEGA_BOSS_LOCATOR_COMPASS
        )) {
            JsonObject def = readJsonNoBom(mainRes.resolve(Path.of("assets", "latexcraft", "items", simpleId + ".json")));
            JsonObject model = def.getAsJsonObject("model");
            assertEquals("minecraft:model", model.get("type").getAsString());
            assertEquals("latexcraft:item/" + simpleId, model.get("model").getAsString());
        }

        // 2. Sculpted 3D models (zero AABB overlap, zero Z-fighting, 8 display slots)
        Path modelDir = mainRes.resolve(Path.of("assets", "latexcraft", "models", "item"));
        for (String id : TacticalGearIds.REGISTERED_ITEM_IDS) {
            verify3dModel(id, modelDir.resolve(id + ".json"), true);
        }
        for (String shieldId : TacticalGearIds.SHIELD_ITEM_IDS) {
            verify3dModel(shieldId + "_blocking", modelDir.resolve(shieldId + "_blocking.json"), false);
        }

        // 3. Textures (64x64, zero transparent RGB leaks, Bliss anti-bloom <= 235)
        Path texDir = mainRes.resolve(Path.of("assets", "latexcraft", "textures", "item"));
        for (String id : TacticalGearIds.REGISTERED_ITEM_IDS) {
            Path png = texDir.resolve(id + ".png");
            assertTrue(Files.isRegularFile(png), "Missing item texture: " + png);
            BufferedImage img = ImageIO.read(png.toFile());
            assertNotNull(img);
            assertEquals(64, img.getWidth());
            assertEquals(64, img.getHeight());
            for (int y = 0; y < 64; y++) {
                for (int x = 0; x < 64; x++) {
                    int argb = img.getRGB(x, y);
                    int a = (argb >>> 24) & 0xFF;
                    int r = (argb >>> 16) & 0xFF;
                    int g = (argb >>> 8) & 0xFF;
                    int b = argb & 0xFF;
                    if (a == 0) {
                        assertEquals(0, argb & 0x00FFFFFF, id + " transparent RGB leak at (" + x + "," + y + ")");
                    }
                    assertTrue(r <= 235 && g <= 235 && b <= 235, id + " Bliss bloom cap exceeded");
                }
            }
        }
    }

    @Test
    void survivalRecipesAndFragmentMeetStrictV3SchemaAndEnItParity() throws IOException {
        // 1. Survival recipes
        Path recipeDir = mainRes.resolve(Path.of("data", "latexcraft", "recipe"));
        for (String id : TacticalGearIds.REGISTERED_ITEM_IDS) {
            JsonObject rc = readJsonNoBom(recipeDir.resolve(id + ".json"));
            assertEquals("minecraft:crafting_shaped", rc.get("type").getAsString());
            assertEquals("latexcraft:" + id, rc.getAsJsonObject("result").get("id").getAsString());
            for (var entry : rc.getAsJsonObject("key").entrySet()) {
                assertTrue(entry.getValue().isJsonPrimitive() && entry.getValue().getAsJsonPrimitive().isString(),
                        id + " recipe key must use flat MC 26.4 string ingredient");
            }
        }

        // 2. Fragment lc2_wpn_tools_shields.json
        JsonObject frag = readJsonNoBom(fragmentPath);
        assertEquals(1, frag.get("schema_version").getAsInt());
        assertEquals("lc2-wpn-tools-shields", frag.get("worker").getAsString());

        JsonObject boot = frag.getAsJsonArray("bootstrap_modules").get(0).getAsJsonObject();
        assertEquals("com.latexcraft.v3.weapon.tactical.ModTacticalGearV3", boot.get("class").getAsString());
        assertEquals("register", boot.get("method").getAsString());
        assertEquals("registerGameEvents", boot.get("game_events_method").getAsString());

        JsonObject cli = frag.getAsJsonArray("client_modules").get(0).getAsJsonObject();
        assertEquals("com.latexcraft.v3.weapon.tactical.client.ModTacticalGearClientV3", cli.get("class").getAsString());
        assertEquals("initClient", cli.get("method").getAsString());

        JsonObject en = frag.getAsJsonObject("lang_en");
        JsonObject it = frag.getAsJsonObject("lang_it");
        assertEquals(en.keySet(), it.keySet(), "EN/IT lang key parity mismatch");

        for (String id : TacticalGearIds.REGISTERED_ITEM_IDS) {
            assertTrue(en.has("item.latexcraft." + id), "Missing item lang key: " + id);
        }
        assertTrue(en.has("entity.latexcraft." + TacticalGearIds.ELASTOMER_GRAPPLE_HOOK_ENTITY));
        for (OmegaBossTarget target : OmegaBossTarget.values()) {
            assertTrue(en.has(target.nameKey()), "Missing EN compass target lang key: " + target.nameKey());
        }
        for (Category cat : Category.values()) {
            assertTrue(en.has(cat.langKey()), "Missing EN compass category lang key: " + cat.langKey());
        }

        for (String key : en.keySet()) {
            String enVal = en.get(key).getAsString();
            String itVal = it.get(key).getAsString();
            assertFalse(enVal.isBlank(), "Blank EN value: " + key);
            assertFalse(itVal.isBlank(), "Blank IT value: " + key);
            assertFalse(enVal.equals(itVal), "Italian entry identical to English: " + key);
            assertFalse(itVal.contains("Latex"), "Italian entry must use 'Lattice', not 'Latex': " + key);
            assertFalse(BARE_PERCENT_PATTERN.matcher(enVal).find(), "Unescaped % in EN: " + key);
            assertFalse(BARE_PERCENT_PATTERN.matcher(itVal).find(), "Unescaped % in IT: " + key);
            assertEquals(countToken(enVal, "%s"), countToken(itVal, "%s"), "Placeholder mismatch for " + key);
        }
    }

    // -------------------------------------------------------------------------
    // Helpers
    // -------------------------------------------------------------------------

    private static int countToken(String text, String token) {
        int count = 0;
        int idx = 0;
        while ((idx = text.indexOf(token, idx)) >= 0) {
            count++;
            idx += token.length();
        }
        return count;
    }

    private static void verify3dModel(String name, Path path, boolean requireElements) throws IOException {
        JsonObject model = readJsonNoBom(path);
        JsonObject display = model.getAsJsonObject("display");
        assertNotNull(display, name + " missing display calibration");
        for (String slot : REQUIRED_DISPLAY_SLOTS) {
            assertTrue(display.has(slot), name + " missing display slot: " + slot);
        }
        if (!requireElements) {
            assertTrue(model.has("parent"), name + " blocking variant must inherit base model");
            return;
        }

        JsonObject textures = model.getAsJsonObject("textures");
        JsonArray elements = model.getAsJsonArray("elements");
        assertNotNull(textures);
        assertNotNull(elements);
        assertTrue(elements.size() >= 10 && elements.size() <= 36, name + " element count out of [10..36]");

        List<double[]> unrotFrom = new ArrayList<>();
        List<double[]> unrotTo = new ArrayList<>();
        List<JsonObject> unrotElems = new ArrayList<>();
        for (JsonElement raw : elements) {
            JsonObject el = raw.getAsJsonObject();
            double[] f = readVec3(el.getAsJsonArray("from"));
            double[] t = readVec3(el.getAsJsonArray("to"));
            for (int a = 0; a < 3; a++) {
                assertTrue(f[a] >= 0.0 && f[a] < t[a] && t[a] <= 16.0, name + " bounds out of [0..16]");
            }
            if (el.has("rotation")) {
                double ang = el.getAsJsonObject("rotation").get("angle").getAsDouble();
                assertTrue(VALID_MC_ROTATIONS.contains(ang), name + " invalid rotation: " + ang);
            } else {
                unrotFrom.add(f);
                unrotTo.add(t);
                unrotElems.add(el);
            }
            for (var fe : el.getAsJsonObject("faces").entrySet()) {
                String ref = fe.getValue().getAsJsonObject().get("texture").getAsString();
                assertTrue(ref.startsWith("#") && textures.has(ref.substring(1)), name + " bad texture ref " + ref);
            }
        }

        for (int i = 0; i < unrotElems.size(); i++) {
            for (int j = i + 1; j < unrotElems.size(); j++) {
                double ox = Math.min(unrotTo.get(i)[0], unrotTo.get(j)[0]) - Math.max(unrotFrom.get(i)[0], unrotFrom.get(j)[0]);
                double oy = Math.min(unrotTo.get(i)[1], unrotTo.get(j)[1]) - Math.max(unrotFrom.get(i)[1], unrotFrom.get(j)[1]);
                double oz = Math.min(unrotTo.get(i)[2], unrotTo.get(j)[2]) - Math.max(unrotFrom.get(i)[2], unrotFrom.get(j)[2]);
                assertFalse(ox > 1e-4 && oy > 1e-4 && oz > 1e-4, name + " AABB overlap (" + i + "," + j + ")");
            }
        }

        List<FaceQuad> quads = collectFaceQuads(unrotElems, unrotFrom, unrotTo);
        for (int i = 0; i < quads.size(); i++) {
            FaceQuad a = quads.get(i);
            for (int j = i + 1; j < quads.size(); j++) {
                FaceQuad b = quads.get(j);
                if (a.elemIdx == b.elemIdx || a.axis != b.axis) {
                    continue;
                }
                if (Math.abs(a.coord - b.coord) <= 0.05) {
                    double o1 = Math.min(a.max1, b.max1) - Math.max(a.min1, b.min1);
                    double o2 = Math.min(a.max2, b.max2) - Math.max(a.min2, b.min2);
                    assertFalse(o1 > 1e-4 && o2 > 1e-4, name + " coplanar Z-fighting");
                }
            }
        }
    }

    private static double[] readVec3(JsonArray arr) {
        return new double[]{arr.get(0).getAsDouble(), arr.get(1).getAsDouble(), arr.get(2).getAsDouble()};
    }

    private record FaceQuad(int elemIdx, int axis, double coord,
                            double min1, double max1, double min2, double max2) {}

    private static List<FaceQuad> collectFaceQuads(
            List<JsonObject> elems,
            List<double[]> froms,
            List<double[]> tos
    ) {
        List<FaceQuad> out = new ArrayList<>();
        for (int i = 0; i < elems.size(); i++) {
            double[] f = froms.get(i);
            double[] t = tos.get(i);
            for (String face : elems.get(i).getAsJsonObject("faces").keySet()) {
                int axis = switch (face) {
                    case "west", "east" -> 0;
                    case "down", "up" -> 1;
                    default -> 2;
                };
                boolean maxSide = face.equals("east") || face.equals("up") || face.equals("south");
                double coord = maxSide ? t[axis] : f[axis];
                int a1 = (axis == 0) ? 1 : 0;
                int a2 = (axis == 2) ? 1 : 2;
                out.add(new FaceQuad(i, axis, coord, f[a1], t[a1], f[a2], t[a2]));
            }
        }
        return out;
    }

    private static JsonObject readJsonNoBom(Path path) throws IOException {
        assertTrue(Files.isRegularFile(path), "Missing file: " + path);
        byte[] bytes = Files.readAllBytes(path);
        assertFalse(bytes.length >= 3
                        && bytes[0] == (byte) 0xEF
                        && bytes[1] == (byte) 0xBB
                        && bytes[2] == (byte) 0xBF,
                "UTF-8 BOM detected in " + path);
        return JsonParser.parseString(new String(bytes, StandardCharsets.UTF_8)).getAsJsonObject();
    }
}
