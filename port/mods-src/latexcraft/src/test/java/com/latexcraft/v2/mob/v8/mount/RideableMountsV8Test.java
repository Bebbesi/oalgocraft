package com.latexcraft.v2.mob.v8.mount;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.ModIds;
import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.mob.v8.mount.client.AbyssalMantaMountModel;
import com.latexcraft.v2.mob.v8.mount.client.AbyssalMantaMountRenderState;
import com.latexcraft.v2.mob.v8.mount.client.ObsidianVelvetSteedModel;
import com.latexcraft.v2.mob.v8.mount.client.ObsidianVelvetSteedRenderState;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import javax.imageio.ImageIO;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.world.entity.PlayerRideable;
import net.minecraft.world.entity.PlayerRideableJumping;
import net.minecraft.world.phys.Vec3;
import net.neoforged.neoforge.registries.DeferredRegister;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone Wave {@code v1.0.66} (V8) verification suite for {@link ModMountsV8}:
 * <ul>
 *   <li>Both rideable mounts ({@code obsidian_velvet_steed} 44 HP, {@code abyssal_manta_mount}
 *       40 HP) and both summon items ({@code velvet_bridle_whistle}, {@code abyssal_manta_lure}).</li>
 *   <li>True zero-GC cached riding input LUTs, charged jump curves, liquid-latex stride speed
 *       multipliers, cliff-glide descent physics, banking/pitch clamps, and server-side safety.</li>
 *   <li>Both articulated {@code EntityModel}s: {@code bakeRoot()}, 200-tick sweeps, NaN/Inf
 *       resilience, non-overlapping {@code 128x128} Box UV verification, and zero per-frame allocs.</li>
 *   <li>All 4 {@code 128x128} entity PNGs + 2 {@code 32x32} item PNGs: Bliss cap {@code <= 232}
 *       and zero transparent RGB leaks.</li>
 *   <li>Both native MC 26.4 singular entity loot tables, both Age 9+ crafting recipes,
 *       {@code _v66_mounts_spawns.json}, and 100% EN/IT parity {@code _v66_mounts_lang.json}.</li>
 * </ul>
 */
final class RideableMountsV8Test {

    private static final Pattern FORBIDDEN_ANIM_ALLOC = Pattern.compile(
            "\\bnew\\s+[A-Z]|\\.stream\\s*\\(|\\bList\\.of\\s*\\(|\\bString\\.format\\s*\\(|\\bIdentifier\\."
    );

    private static final Pattern BOX_UV_PATTERN = Pattern.compile(
            "\\.texOffs\\(\\s*(\\d+)\\s*,\\s*(\\d+)\\s*\\)\\.addBox\\([^,]+,[^,]+,[^,]+,\\s*([0-9.]+)F?\\s*,\\s*([0-9.]+)F?\\s*,\\s*([0-9.]+)F?"
    );

    private static Path javaRoot;
    private static Path assetsRoot;
    private static Path dataRoot;
    private static Path fragmentsRoot;

    @BeforeAll
    static void locateRoots() {
        Path p = Path.of("").toAbsolutePath();
        while (p != null && !Files.isDirectory(p.resolve("src/main/resources/assets/latexcraft"))) {
            p = p.getParent();
        }
        assertNotNull(p, "Could not locate latexcraft module root");
        javaRoot = p.resolve("src/main/java/com/latexcraft/v2/mob/v8/mount");
        assetsRoot = p.resolve("src/main/resources/assets/latexcraft");
        dataRoot = p.resolve("src/main/resources/data/latexcraft");
        fragmentsRoot = p.resolve("src/test/resources/_fragments");
    }

    @Test
    void standaloneRegistrationContractAndMountInterfacesAreValid() {
        assertEquals(List.of("obsidian_velvet_steed", "abyssal_manta_mount"), ModMountsV8.REGISTERED_ENTITY_IDS);
        assertEquals(List.of("velvet_bridle_whistle", "abyssal_manta_lure"), ModMountsV8.REGISTERED_ITEM_IDS);

        assertEquals(44.0, ObsidianVelvetSteedEntity.MAX_HEALTH);
        assertEquals(40.0, AbyssalMantaMountEntity.MAX_HEALTH);
        assertEquals(0.0, AbyssalMantaMountEntity.FALL_DAMAGE_MULTIPLIER);
        assertTrue(PlayerRideableJumping.class.isAssignableFrom(ObsidianVelvetSteedEntity.class));
        assertTrue(PlayerRideable.class.isAssignableFrom(AbyssalMantaMountEntity.class));

        // Zero collisions with v1 canonical IDs or existing v2 items
        Set<String> v1Ids = new HashSet<>(ModIds.ALL_CANONICAL_IDS);
        Set<String> v2Items = new HashSet<>(ModIdsV2.ALL_V2_ITEM_IDS);
        for (String id : ModMountsV8.REGISTERED_ITEM_IDS) {
            assertTrue(ModIds.isValidPath(id), "Invalid mount item ID: " + id);
            assertFalse(v1Ids.contains(id), "Collision with v1 ID: " + id);
            assertTrue(v2Items.contains(id), "Mount item ID must be wired into ModIdsV2: " + id);
        }

        // Standalone DeferredRegister wiring works identically to ModMobsV7Canopy/Depth
        DeferredRegister.Entities entities = DeferredRegister.createEntities(ModIdsV2.MOD_ID);
        DeferredRegister.Items items = DeferredRegister.createItems(ModIdsV2.MOD_ID);
        ModMountsV8.RegisteredMountsV8 reg = ModMountsV8.register(entities);
        ModMountsV8.RegisteredMountItemsV8 regItems = ModMountsV8.registerItems(items);
        var eggs = ModMountsV8.registerSpawnEggs(items, reg);

        assertNotNull(reg);
        assertNotNull(regItems);
        assertSame(reg, ModMountsV8.getRegistered());
        assertSame(regItems, ModMountsV8.getRegisteredItems());
        assertEquals(2, reg.asList().size());
        assertEquals(2, regItems.asList().size());
        assertEquals(2, eggs.size());
        assertEquals("latexcraft:obsidian_velvet_steed", reg.obsidianVelvetSteed().getId().toString());
        assertEquals("latexcraft:abyssal_manta_mount", reg.abyssalMantaMount().getId().toString());
        assertEquals("latexcraft:velvet_bridle_whistle", regItems.velvetBridleWhistle().getId().toString());
        assertEquals("latexcraft:abyssal_manta_lure", regItems.abyssalMantaLure().getId().toString());
    }

    @Test
    void zeroGcRidingPhysicsMathHandlesSteeringJumpGlideBankingAndNanDefense() {
        // Cached Vec3 reference identity proves 0 bytes/tick GC allocation on WASD input
        Vec3 steedFwdA = MountPhysicsV8Math.resolveSteedRiddenInput(0.0F, 1.0F);
        Vec3 steedFwdB = MountPhysicsV8Math.resolveSteedRiddenInput(0.0F, 1.0F);
        assertSame(steedFwdA, steedFwdB, "Steed WASD input must return cached Vec3 instance");
        assertEquals(1.0, steedFwdA.z, 1e-6);
        assertSame(Vec3.ZERO, MountPhysicsV8Math.resolveSteedRiddenInput(Float.NaN, Float.POSITIVE_INFINITY));

        Vec3 steedRev = MountPhysicsV8Math.resolveSteedRiddenInput(0.0F, -1.0F);
        assertTrue(steedRev.z < 0.0 && steedRev.z > -0.6, "Reverse speed should be moderated");

        Vec3 mantaSwimA = MountPhysicsV8Math.resolveMantaAquaticInput(0.0F, 1.0F, -35.0F, false, false);
        Vec3 mantaSwimB = MountPhysicsV8Math.resolveMantaAquaticInput(0.0F, 1.0F, -35.0F, false, false);
        assertSame(mantaSwimA, mantaSwimB, "Manta 3D aquatic input must return cached Vec3 instance");
        assertTrue(mantaSwimA.y > 0.0 && mantaSwimA.z > 0.0, "Looking upward while swimming forward ascends");

        Vec3 mantaDive = MountPhysicsV8Math.resolveMantaAquaticInput(0.0F, 1.0F, 40.0F, false, false);
        assertTrue(mantaDive.y < 0.0, "Looking downward while swimming forward dives");

        Vec3 mantaGlide = MountPhysicsV8Math.resolveMantaGlideInput(0.5F, 0.0F);
        assertTrue(mantaGlide.z >= 0.25, "Glide sustains gentle forward airspeed");

        // Jump scale & speed multipliers
        assertEquals(0.40F, MountPhysicsV8Math.computeSteedJumpScale(0), 1e-5F);
        assertEquals(1.00F, MountPhysicsV8Math.computeSteedJumpScale(90), 1e-5F);
        assertEquals(1.00F, MountPhysicsV8Math.computeSteedJumpScale(100), 1e-5F);
        double maxJumpVy = MountPhysicsV8Math.computeSteedJumpVelocity(1.0F, ObsidianVelvetSteedEntity.JUMP_STRENGTH, 0.0F);
        assertEquals(0.92, maxJumpVy, 1e-6);

        float walkSpd = MountPhysicsV8Math.computeSteedRiddenSpeed(0.36, false, false);
        float sprintSpd = MountPhysicsV8Math.computeSteedRiddenSpeed(0.36, true, false);
        float latexSprintSpd = MountPhysicsV8Math.computeSteedRiddenSpeed(0.36, true, true);
        assertTrue(sprintSpd > walkSpd && latexSprintSpd > sprintSpd);

        // Smooth cliff-glide vertical speed clamping & dive steepening
        double flareVy = MountPhysicsV8Math.computeMantaGlideVerticalVelocity(-0.35, 0.0F, true, true);
        double levelVy = MountPhysicsV8Math.computeMantaGlideVerticalVelocity(-0.08, 0.0F, false, false);
        double diveVy = MountPhysicsV8Math.computeMantaGlideVerticalVelocity(-0.20, 50.0F, false, true);
        assertTrue(flareVy > -0.35, "Flaring arrests rapid freefall smoothly");
        assertTrue(levelVy >= -0.09 && levelVy < 0.0, "Level glide maintains gentle terminal descent");
        assertTrue(diveVy < levelVy, "Steep downward pitch increases dive rate");
        assertTrue(Double.isFinite(MountPhysicsV8Math.computeMantaGlideVerticalVelocity(Double.NaN, Float.NaN, true, true)));

        // Smooth yaw wrapping across 180/-180 seam & bank/pitch clamps
        float wrapped = MountPhysicsV8Math.computeSmoothYawStep(175.0F, -175.0F, 0.5F);
        assertEquals(180.0F, Math.abs(wrapped), 0.01F);
        assertEquals(0.0F, MountPhysicsV8Math.computeMantaBankRoll(Float.NaN, 10.0F, 0.0F));
        assertTrue(Math.abs(MountPhysicsV8Math.computeMantaBankRoll(0.0F, 90.0F, -1.0F)) <= MountPhysicsV8Math.MAX_BANK_ROLL);
        assertTrue(Math.abs(MountPhysicsV8Math.computeMantaPitchTilt(85.0F)) <= MountPhysicsV8Math.MAX_PITCH_TILT);

        // Patrol altitude clamp & summon offset
        assertEquals(66.5, MountPhysicsV8Math.clampPatrolAltitude(90.0, 64.0, 0.0, 256.0), 1e-6);
        assertEquals(60.5, MountPhysicsV8Math.clampPatrolAltitude(40.0, 64.0, 0.0, 256.0), 1e-6);
        assertEquals(2.4, MountPhysicsV8Math.computeSummonOffsetZ(0.0F, 2.4), 1e-4);
        assertEquals(0.0, MountPhysicsV8Math.computeSummonOffsetX(0.0F, 2.4), 1e-4);
        assertEquals(8, MountPhysicsV8Math.DISMOUNT_OFFSETS.length);
    }

    @Test
    void dedicatedServerSafetyZeroGcGuardsAndCachedEmissiveLayersPassStrictAudit() throws IOException {
        for (String rel : List.of(
                "ModMountsV8.java",
                "MountPhysicsV8Math.java",
                "MountSummonItem.java",
                "ObsidianVelvetSteedEntity.java",
                "AbyssalMantaMountEntity.java"
        )) {
            String src = readUtf8NoBom(javaRoot.resolve(rel));
            assertFalse(src.contains("import net.minecraft.client."), rel + " must stay strictly dedicated-server safe");
        }

        // Entity hot-path zero-GC + chunk/height/border guard audit
        for (String rel : List.of("ObsidianVelvetSteedEntity.java", "AbyssalMantaMountEntity.java")) {
            String src = readUtf8NoBom(javaRoot.resolve(rel));
            assertFalse(src.contains("new Vec3("), rel + " must not allocate Vec3 per tick");
            assertFalse(src.contains("new BlockPos("), rel + " must reuse MutableBlockPos");
            assertFalse(src.contains(".subtract("), rel + " must use scalar math instead of Vec3.subtract");
            assertFalse(src.contains(".scale("), rel + " must use scalar math instead of Vec3.scale");
            assertFalse(src.contains(".stream("), rel + " must avoid stream allocations");
            assertFalse(src.contains("pos.below(") || src.contains("pos.above("),
                    rel + " spawn rules must reuse ThreadLocal SPAWN_CHECK_POS");
            assertTrue(src.contains("SPAWN_CHECK_POS"), rel + " missing ThreadLocal SPAWN_CHECK_POS");
            assertTrue(src.contains("level.isOutsideBuildHeight("), rel + " missing build height guard");
            assertTrue(src.contains("getWorldBorder().isWithinBounds("), rel + " missing WorldBorder guard");
            assertTrue(src.contains("hasChunk("), rel + " missing chunk-load guard");
            assertTrue(src.contains("makeStuckInBlock("), rel + " missing V2 liquid sticky-drag immunity");
        }

        // Steed specific liquid-latex surface stride check
        String steedSrc = readUtf8NoBom(javaRoot.resolve("ObsidianVelvetSteedEntity.java"));
        assertTrue(steedSrc.contains("public boolean canStandOnFluid("), "Steed must override canStandOnFluid");
        assertTrue(steedSrc.contains("floatOnLatexLiquid()"), "Steed must float cleanly over V2 latex surfaces");

        // Renderers: constructor-cached RenderTypes.eyes
        for (String rel : List.of(
                "client/ObsidianVelvetSteedRenderer.java",
                "client/AbyssalMantaMountRenderer.java"
        )) {
            String src = readUtf8NoBom(javaRoot.resolve(rel));
            assertTrue(src.contains("RenderTypes.eyes(EMISSIVE_TEXTURE)"), rel + " must cache RenderTypes.eyes");
            assertTrue(src.contains("private final RenderType cachedRenderType;"), rel + " must cache RenderType field");
        }

        // Client models: ZERO allocations inside setupAnim & ZERO Box UV overlaps
        for (String rel : List.of(
                "client/ObsidianVelvetSteedModel.java",
                "client/AbyssalMantaMountModel.java"
        )) {
            String src = readUtf8NoBom(javaRoot.resolve(rel));
            int idx = src.indexOf("public void setupAnim(");
            assertTrue(idx > 0, rel + " missing setupAnim");
            assertFalse(FORBIDDEN_ANIM_ALLOC.matcher(src.substring(idx)).find(),
                    rel + " setupAnim contains forbidden allocation");
            verifyNonOverlappingBoxUv128(rel, src);
        }
    }

    @Test
    void bothArticulatedModelsBakeCleanlyAndSurvive200TickAndNanInfSweeps() {
        ModelPart steedRoot = ObsidianVelvetSteedModel.createBodyLayer().bakeRoot();
        ObsidianVelvetSteedModel steedModel = new ObsidianVelvetSteedModel(steedRoot);
        ObsidianVelvetSteedRenderState steedState = new ObsidianVelvetSteedRenderState();
        for (int t = 0; t <= 200; t++) {
            steedState.ageInTicks = t;
            steedState.walkAnimationPos = t * 0.65F;
            steedState.walkAnimationSpeed = (t < 100) ? 0.9F : 1.25F;
            steedState.sprinting = (t >= 100);
            steedState.stridingLatex = (t % 3 == 0);
            steedState.ridden = (t >= 40);
            steedState.rearAnim = (t >= 140 && t <= 160) ? (160 - t) / 20.0F : 0.0F;
            steedState.yRot = (t % 90) - 45.0F;
            steedState.xRot = (t % 40) - 20.0F;
            steedModel.setupAnim(steedState);
            assertFinitePartTree(steedRoot);
        }
        steedState.ageInTicks = Float.NaN;
        steedState.walkAnimationPos = Float.POSITIVE_INFINITY;
        steedState.walkAnimationSpeed = Float.NEGATIVE_INFINITY;
        steedState.rearAnim = Float.NaN;
        steedState.yRot = Float.NaN;
        steedState.xRot = Float.POSITIVE_INFINITY;
        steedModel.setupAnim(steedState);
        assertFinitePartTree(steedRoot);

        ModelPart mantaRoot = AbyssalMantaMountModel.createBodyLayer().bakeRoot();
        AbyssalMantaMountModel mantaModel = new AbyssalMantaMountModel(mantaRoot);
        AbyssalMantaMountRenderState mantaState = new AbyssalMantaMountRenderState();
        for (int t = 0; t <= 200; t++) {
            mantaState.ageInTicks = t;
            mantaState.inLiquid = (t < 80);
            mantaState.gliding = (t >= 80 && t < 160);
            mantaState.sprinting = (t % 2 == 0);
            mantaState.ridden = true;
            mantaState.bankRoll = ((t % 40) - 20) * 0.025F;
            mantaState.pitchTilt = ((t % 30) - 15) * 0.03F;
            mantaModel.setupAnim(mantaState);
            assertFinitePartTree(mantaRoot);
        }
        mantaState.ageInTicks = Float.NaN;
        mantaState.bankRoll = Float.POSITIVE_INFINITY;
        mantaState.pitchTilt = Float.NEGATIVE_INFINITY;
        mantaModel.setupAnim(mantaState);
        assertFinitePartTree(mantaRoot);
    }

    @Test
    void entityTexturesAndItemIconsPassBlissCapAndZeroTransparentRgbLeakChecks() throws IOException {
        Path entityTexDir = assetsRoot.resolve("textures/entity/v8");
        for (String id : ModMountsV8.REGISTERED_ENTITY_IDS) {
            BufferedImage diff = ImageIO.read(entityTexDir.resolve(id + ".png").toFile());
            BufferedImage emis = ImageIO.read(entityTexDir.resolve(id + "_emissive.png").toFile());
            assertNotNull(diff, "Missing diffuse texture for " + id);
            assertNotNull(emis, "Missing emissive texture for " + id);
            assertEquals(128, diff.getWidth());
            assertEquals(128, diff.getHeight());
            assertEquals(128, emis.getWidth());
            assertEquals(128, emis.getHeight());

            auditTextureBlissSafe(id + ".png", diff, 1500);
            auditTextureBlissSafe(id + "_emissive.png", emis, 250);
        }

        Path itemTexDir = assetsRoot.resolve("textures/item");
        for (String itemId : ModMountsV8.REGISTERED_ITEM_IDS) {
            BufferedImage icon = ImageIO.read(itemTexDir.resolve(itemId + ".png").toFile());
            assertNotNull(icon, "Missing item icon: " + itemId);
            assertEquals(32, icon.getWidth());
            assertEquals(32, icon.getHeight());
            auditTextureBlissSafe(itemId + ".png", icon, 150);

            // MC 26.4 items/<id>.json + models/item/<id>.json
            JsonObject itemDef = parseJsonNoBom(assetsRoot.resolve("items/" + itemId + ".json"));
            JsonObject modelObj = itemDef.getAsJsonObject("model");
            assertEquals("minecraft:model", modelObj.get("type").getAsString());
            assertEquals("latexcraft:item/" + itemId, modelObj.get("model").getAsString());

            JsonObject itemModel = parseJsonNoBom(assetsRoot.resolve("models/item/" + itemId + ".json"));
            assertEquals("minecraft:item/generated", itemModel.get("parent").getAsString());
            assertEquals("latexcraft:item/" + itemId,
                    itemModel.getAsJsonObject("textures").get("layer0").getAsString());
        }
    }

    @Test
    void lootTablesRecipesSpawnsAndLangFragmentPassMc264SchemaAndEnItParity() throws IOException {
        // 1. Singular MC 26.4 entity loot tables
        for (String id : ModMountsV8.REGISTERED_ENTITY_IDS) {
            String raw = readUtf8NoBom(dataRoot.resolve("loot_table/entities/" + id + ".json"));
            assertFalse(raw.contains("\"conditions\"") || raw.contains("\"functions\""),
                    id + " entity loot table must use singular MC 26.4 condition/modifier");
            assertFalse(raw.contains("latex_tree_seeds"), id + " must never drop latex_tree_seeds");
            JsonObject loot = JsonParser.parseString(raw).getAsJsonObject();
            assertEquals("minecraft:entity", loot.get("type").getAsString());
            assertEquals("latexcraft:entities/" + id, loot.get("random_sequence").getAsString());
            assertTrue(loot.getAsJsonArray("pools").size() >= 2);
        }

        // 2. Age 9+ shaped recipes for whistle & lure
        for (String itemId : ModMountsV8.REGISTERED_ITEM_IDS) {
            JsonObject recipe = parseJsonNoBom(dataRoot.resolve("recipe/" + itemId + ".json"));
            assertEquals("minecraft:crafting_shaped", recipe.get("type").getAsString());
            assertEquals("latexcraft:" + itemId, recipe.getAsJsonObject("result").get("id").getAsString());
            assertEquals(1, recipe.getAsJsonObject("result").get("count").getAsInt());
            assertEquals(3, recipe.getAsJsonArray("pattern").size());
        }

        // 3. _v66_mounts_spawns.json
        JsonObject sp = parseJsonNoBom(fragmentsRoot.resolve("_v66_mounts_spawns.json"));
        JsonObject biomes = sp.getAsJsonObject("biomes");
        assertTrue(biomes.size() >= 6, "Expected mount spawns across >= 6 Latex Dimension biomes");
        Set<String> seenSpecies = new LinkedHashSet<>();
        for (String biomeId : biomes.keySet()) {
            assertTrue(biomeId.startsWith("latexcraft:"));
            String slug = biomeId.substring("latexcraft:".length());
            assertTrue(Files.isRegularFile(dataRoot.resolve("worldgen/biome/" + slug + ".json")),
                    "Unknown biome in _v66_mounts_spawns.json: " + biomeId);
            JsonObject bObj = biomes.getAsJsonObject(biomeId);
            JsonObject byCat = bObj.getAsJsonObject("spawns_by_category");
            JsonObject costs = bObj.getAsJsonObject("spawn_costs");
            for (String cat : byCat.keySet()) {
                for (JsonElement el : byCat.getAsJsonArray(cat)) {
                    String type = el.getAsJsonObject().get("type").getAsString();
                    seenSpecies.add(type);
                    assertTrue(costs.has(type), biomeId + " missing spawn_costs for " + type);
                }
            }
        }
        assertEquals(Set.of("latexcraft:obsidian_velvet_steed", "latexcraft:abyssal_manta_mount"), seenSpecies);

        // 4. _v66_mounts_lang.json — 100% EN/IT parity, natural Italian, 0 bare %, 0 shared collisions
        JsonObject lang = parseJsonNoBom(fragmentsRoot.resolve("_v66_mounts_lang.json"));
        JsonObject en = lang.getAsJsonObject("en_us");
        JsonObject it = lang.getAsJsonObject("it_it");
        assertNotNull(en);
        assertNotNull(it);
        assertEquals(en.keySet(), it.keySet(), "100% EN/IT key parity required");
        assertEquals(14, en.size());

        JsonObject existingEn = parseJsonNoBom(assetsRoot.resolve("lang/en_us.json"));
        JsonObject existingIt = parseJsonNoBom(assetsRoot.resolve("lang/it_it.json"));
        for (String key : en.keySet()) {
            assertTrue(existingEn.has(key), "Mount lang key must be folded into en_us.json: " + key);
            assertTrue(existingIt.has(key), "Mount lang key must be folded into it_it.json: " + key);
            String enVal = en.get(key).getAsString();
            String itVal = it.get(key).getAsString();
            assertFalse(enVal.isBlank(), "Blank EN value: " + key);
            assertFalse(itVal.isBlank(), "Blank IT value: " + key);
            assertNotEquals(enVal, itVal, "IT must be localized, not identical to EN: " + key);
            assertFalse(enVal.matches(".*(?<!%)%(?!%|s|d|\\d+\\$[sd]).*"), "Bare % in EN: " + key);
            assertFalse(itVal.matches(".*(?<!%)%(?!%|s|d|\\d+\\$[sd]).*"), "Bare % in IT: " + key);
        }
    }

    private static void verifyNonOverlappingBoxUv128(String name, String src) {
        boolean[][] used = new boolean[128][128];
        Matcher m = BOX_UV_PATTERN.matcher(src);
        int boxes = 0;
        while (m.find()) {
            boxes++;
            int u = Integer.parseInt(m.group(1));
            int v = Integer.parseInt(m.group(2));
            int w = (int) Math.ceil(Double.parseDouble(m.group(3)));
            int h = (int) Math.ceil(Double.parseDouble(m.group(4)));
            int d = (int) Math.ceil(Double.parseDouble(m.group(5)));
            int uvW = 2 * d + 2 * w;
            int uvH = d + h;
            assertTrue(u >= 0 && v >= 0 && u + uvW <= 128 && v + uvH <= 128,
                    name + " box #" + boxes + " UV out of 128x128 bounds: (" + u + "," + v + ") " + uvW + "x" + uvH);
            for (int y = v; y < v + uvH; y++) {
                for (int x = u; x < u + uvW; x++) {
                    assertFalse(used[y][x], name + " overlapping UV pixel at (" + x + "," + y + ") on box #" + boxes);
                    used[y][x] = true;
                }
            }
        }
        assertTrue(boxes >= 20, name + " expected >= 20 articulated boxes, found " + boxes);
    }

    private static void auditTextureBlissSafe(String label, BufferedImage img, int minLitPixels) {
        int lit = 0;
        int maxRgb = 0;
        for (int y = 0; y < img.getHeight(); y++) {
            for (int x = 0; x < img.getWidth(); x++) {
                int argb = img.getRGB(x, y);
                int a = (argb >>> 24) & 0xFF;
                int r = (argb >>> 16) & 0xFF;
                int g = (argb >>> 8) & 0xFF;
                int b = argb & 0xFF;
                if (a == 0) {
                    assertEquals(0, r | g | b, label + " transparent RGB leak at (" + x + "," + y + ")");
                } else {
                    lit++;
                    int mx = Math.max(r, Math.max(g, b));
                    if (mx > maxRgb) {
                        maxRgb = mx;
                    }
                }
            }
        }
        assertTrue(lit >= minLitPixels, label + " too sparse: " + lit + " < " + minLitPixels);
        assertTrue(maxRgb <= 232, label + " exceeds Bliss-safe cap 232: " + maxRgb);
    }

    private static void assertFinitePartTree(ModelPart part) {
        assertTrue(Float.isFinite(part.x) && Float.isFinite(part.y) && Float.isFinite(part.z),
                "Non-finite ModelPart offset");
        assertTrue(Float.isFinite(part.xRot) && Float.isFinite(part.yRot) && Float.isFinite(part.zRot),
                "Non-finite ModelPart rotation");
        part.getAllParts().forEach(p -> {
            assertTrue(Float.isFinite(p.x) && Float.isFinite(p.y) && Float.isFinite(p.z));
            assertTrue(Float.isFinite(p.xRot) && Float.isFinite(p.yRot) && Float.isFinite(p.zRot));
        });
    }

    private static String readUtf8NoBom(Path path) throws IOException {
        byte[] bytes = Files.readAllBytes(path);
        assertFalse(bytes.length >= 3
                        && (bytes[0] & 0xFF) == 0xEF
                        && (bytes[1] & 0xFF) == 0xBB
                        && (bytes[2] & 0xFF) == 0xBF,
                "UTF-8 BOM detected in " + path);
        return new String(bytes, StandardCharsets.UTF_8);
    }

    private static JsonObject parseJsonNoBom(Path path) throws IOException {
        return JsonParser.parseString(readUtf8NoBom(path)).getAsJsonObject();
    }
}
