package com.latexcraft.v2;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.junit.jupiter.api.Assertions.fail;

import com.latexcraft.v2.relic.SovereignArmorMath;
import com.latexcraft.v2.relic.SovereignSummonAltarBlock;
import com.latexcraft.v2.relic.SovereignSummonAltarBlock.SummonDecision;
import java.io.ByteArrayInputStream;
import java.io.DataInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Set;
import java.util.regex.Pattern;
import java.util.stream.Stream;
import org.junit.jupiter.api.Test;

/**
 * Wave v1.0.64 Zero-GC, Thread-Safety, Chunk/Height/Border Guard, &amp; Dedicated-Server Isolation
 * Regression Audit across ALL 44 Wave v1.0.63 Java classes:
 * <ul>
 *   <li>{@code com.latexcraft.v2.mob.v5.*} (Boss 5 Empress, Boss 6 Colossus, 4 V5 predators, 6 models, 7 renderers/layers)</li>
 *   <li>{@code com.latexcraft.v2.alchemy.*} (6 dimension elixirs &amp; delicacies)</li>
 *   <li>{@code com.latexcraft.v2.relic.*V5*} + {@code SovereignSummonAltarBlock}, {@code BossCatalystItem}, {@code SovereignAbyssalArmorItem}, {@code SovereignArmorMath}</li>
 *   <li>{@code com.latexcraft.v2.decor.ModGrandArchV5} &amp; {@code GlowingGooGlassTankBlock}</li>
 * </ul>
 */
final class Wave63PerfAndSafetyAuditTest {

    private static final Path MODULE_ROOT = findModuleRoot();
    private static final Path V2_JAVA_ROOT =
            MODULE_ROOT.resolve(Path.of("src", "main", "java", "com", "latexcraft", "v2"));

    private static final List<String> V5_BOSS_ENTITIES = List.of(
            "mob/v5/boss/AbyssalObsidianEmpressEntity.java",
            "mob/v5/boss/VulcanizedTitanColossusEntity.java"
    );

    private static final List<String> V5_REGULAR_ENTITIES = List.of(
            "mob/v5/abyss/AbyssalAnglerLeviathanEntity.java",
            "mob/v5/abyss/CoralMimicCrabEntity.java",
            "mob/v5/hunter/ObsidianSkyWyvernEntity.java",
            "mob/v5/hunter/AmethystMimicSentinelEntity.java"
    );

    private static final List<String> V5_MODELS = List.of(
            "mob/v5/boss/client/AbyssalObsidianEmpressModel.java",
            "mob/v5/boss/client/VulcanizedTitanColossusModel.java",
            "mob/v5/abyss/client/AbyssalAnglerLeviathanModel.java",
            "mob/v5/abyss/client/CoralMimicCrabModel.java",
            "mob/v5/hunter/client/ObsidianSkyWyvernModel.java",
            "mob/v5/hunter/client/AmethystMimicSentinelModel.java"
    );

    private static final List<String> V5_RENDERERS_AND_LAYERS = List.of(
            "mob/v5/boss/client/AbyssalObsidianEmpressEmissiveLayer.java",
            "mob/v5/boss/client/AbyssalObsidianEmpressRenderer.java",
            "mob/v5/boss/client/VulcanizedTitanColossusRenderer.java",
            "mob/v5/abyss/client/AbyssalAnglerLeviathanRenderer.java",
            "mob/v5/abyss/client/CoralMimicCrabRenderer.java",
            "mob/v5/hunter/client/ObsidianSkyWyvernRenderer.java",
            "mob/v5/hunter/client/AmethystMimicSentinelRenderer.java"
    );

    private static final List<String> V5_EMISSIVE_LAYER_BINARY_NAMES = List.of(
            "com.latexcraft.v2.mob.v5.boss.client.AbyssalObsidianEmpressEmissiveLayer",
            "com.latexcraft.v2.mob.v5.boss.client.VulcanizedTitanColossusRenderer$ColossusEmissiveLayer",
            "com.latexcraft.v2.mob.v5.abyss.client.AbyssalAnglerLeviathanRenderer$AbyssalAnglerEmissiveLayer",
            "com.latexcraft.v2.mob.v5.abyss.client.CoralMimicCrabRenderer$CoralMimicCrabEmissiveLayer",
            "com.latexcraft.v2.mob.v5.hunter.client.ObsidianSkyWyvernRenderer$WyvernEmissiveLayer",
            "com.latexcraft.v2.mob.v5.hunter.client.AmethystMimicSentinelRenderer$SentinelEmissiveLayer"
    );

    private static final List<String> V5_STATIC_REGISTRARS = List.of(
            "alchemy/ModLatexAlchemyV5.java",
            "relic/ModSovereignArmorV5.java",
            "relic/ModBossTrophiesV5.java",
            "relic/ModBossAltarsV5.java",
            "decor/ModGrandArchV5.java"
    );

    private static final List<String> AUDITED_WAVE63_RELS = List.of(
            "alchemy/LatexAlchemyItem.java",
            "alchemy/LatexAlchemyMath.java",
            "alchemy/LatexAlchemyType.java",
            "alchemy/ModLatexAlchemyV5.java",
            "decor/GlowingGooGlassTankBlock.java",
            "decor/ModGrandArchV5.java",
            "mob/v5/ModEntitiesV5.java",
            "mob/v5/client/ModEntityRenderersV5.java",
            "mob/v5/abyss/AbyssalAnglerLeviathanEntity.java",
            "mob/v5/abyss/CoralMimicCrabEntity.java",
            "mob/v5/abyss/client/AbyssalAnglerLeviathanModel.java",
            "mob/v5/abyss/client/AbyssalAnglerLeviathanRenderer.java",
            "mob/v5/abyss/client/AbyssalAnglerLeviathanRenderState.java",
            "mob/v5/abyss/client/CoralMimicCrabModel.java",
            "mob/v5/abyss/client/CoralMimicCrabRenderer.java",
            "mob/v5/abyss/client/CoralMimicCrabRenderState.java",
            "mob/v5/boss/AbyssalObsidianEmpressEntity.java",
            "mob/v5/boss/AbyssalObsidianEmpressMath.java",
            "mob/v5/boss/VulcanizedTitanColossusEntity.java",
            "mob/v5/boss/VulcanizedTitanColossusMath.java",
            "mob/v5/boss/client/AbyssalObsidianEmpressEmissiveLayer.java",
            "mob/v5/boss/client/AbyssalObsidianEmpressModel.java",
            "mob/v5/boss/client/AbyssalObsidianEmpressRenderer.java",
            "mob/v5/boss/client/AbyssalObsidianEmpressRenderState.java",
            "mob/v5/boss/client/VulcanizedTitanColossusModel.java",
            "mob/v5/boss/client/VulcanizedTitanColossusRenderer.java",
            "mob/v5/boss/client/VulcanizedTitanColossusRenderState.java",
            "mob/v5/hunter/AmethystMimicSentinelEntity.java",
            "mob/v5/hunter/ObsidianSkyWyvernEntity.java",
            "mob/v5/hunter/client/AmethystMimicSentinelModel.java",
            "mob/v5/hunter/client/AmethystMimicSentinelRenderer.java",
            "mob/v5/hunter/client/AmethystMimicSentinelRenderState.java",
            "mob/v5/hunter/client/ObsidianSkyWyvernModel.java",
            "mob/v5/hunter/client/ObsidianSkyWyvernRenderer.java",
            "mob/v5/hunter/client/ObsidianSkyWyvernRenderState.java",
            "relic/BossCatalystItem.java",
            "relic/ModBossAltarsV5.java",
            "relic/ModBossTrophiesV5.java",
            "relic/ModSovereignArmorV5.java",
            "relic/RelicPedestalV5Block.java",
            "relic/RelicPedestalV5BlockItem.java",
            "relic/SovereignAbyssalArmorItem.java",
            "relic/SovereignArmorMath.java",
            "relic/SovereignSummonAltarBlock.java"
    );

    private static final Pattern FORBIDDEN_MODEL_ANIM_ALLOC = Pattern.compile(
            "\\bnew\\s+[A-Z]|\\.stream\\s*\\(|\\bList\\.of\\s*\\(|\\bString\\.format\\s*\\(|\\bIdentifier\\."
    );

    private static final Pattern STATIC_LEAK_CACHE_PATTERN = Pattern.compile(
            "static\\s+(?:final\\s+)?(?:Map|HashMap|ConcurrentHashMap|WeakHashMap|Set|HashSet|List|ArrayList|Deque|Queue)\\s*<[^>]*(?:Entity|Player|Level|Chunk)[^>]*>\\s+[A-Za-z_][A-Za-z0-9_]*\\s*[=;]"
    );

    @Test
    void bothV5BossesEnforceZeroGcBossBarCleanupBlinkBorderSafetyAndParticleGuards() throws IOException {
        for (String rel : V5_BOSS_ENTITIES) {
            String src = readV2(rel);

            // 1. Ghost-free boss-bar lifecycle & disconnect pruning
            assertTrue(src.contains("public void startSeenByPlayer(ServerPlayer"), rel + " missing startSeenByPlayer");
            assertTrue(src.contains("public void stopSeenByPlayer(ServerPlayer"), rel + " missing stopSeenByPlayer");
            assertTrue(src.contains("public void remove(Entity.RemovalReason"), rel + " missing remove(RemovalReason)");
            assertTrue(src.contains("public void die(DamageSource"), rel + " missing die(DamageSource)");

            String clearBarBody = extractMethodBody(src, "private void clearBossBar(");
            assertTrue(clearBarBody.contains("removeAllPlayers()"), rel + " clearBossBar must call removeAllPlayers()");
            assertTrue(clearBarBody.contains("setVisible(false)"), rel + " clearBossBar must hide boss bar");
            assertTrue(clearBarBody.contains("stalePlayersScratch.clear()"),
                    rel + " clearBossBar must clear stalePlayersScratch");

            assertTrue(extractMethodBody(src, "public void die(DamageSource").contains("clearBossBar()"),
                    rel + " die() must clearBossBar()");
            assertTrue(extractMethodBody(src, "public void remove(Entity.RemovalReason").contains("clearBossBar()"),
                    rel + " remove() must clearBossBar()");

            String pruneBody = extractMethodBody(src, "private void pruneStaleBossBarPlayers(");
            assertFalse(pruneBody.contains("new ArrayList"),
                    rel + " pruneStaleBossBarPlayers must reuse stalePlayersScratch");
            assertTrue(pruneBody.contains("player.hasDisconnected()"),
                    rel + " pruneStaleBossBarPlayers must evict disconnected players");
            assertTrue(pruneBody.contains("stalePlayersScratch.clear()"),
                    rel + " pruneStaleBossBarPlayers must clear scratch list after removal");

            // 2. Zero hot-path Vec3 churn
            assertFalse(src.contains("new Vec3("), rel + " must avoid Vec3 allocations");
            assertFalse(src.contains(".subtract("), rel + " must use scalar math instead of Vec3.subtract");
            assertFalse(src.contains(".scale("), rel + " must use scalar math instead of Vec3.scale");
        }

        // Boss 5: AbyssalObsidianEmpress blink-step height, border, loaded-chunk, solid-floor & 4-block headroom
        String empressSrc = readV2("mob/v5/boss/AbyssalObsidianEmpressEntity.java");
        String blinkColBody = extractMethodBody(empressSrc, "private boolean isSafeBlinkColumn(");
        assertTrue(blinkColBody.contains("level.isOutsideBuildHeight(by - 1)")
                        && blinkColBody.contains("level.isOutsideBuildHeight(by)")
                        && blinkColBody.contains("level.isOutsideBuildHeight(by + 3)"),
                "Empress isSafeBlinkColumn must guard build height across floor and full 3.3F hitbox");
        assertTrue(blinkColBody.contains("level.getWorldBorder().isWithinBounds(this.scratchBlinkPos)"),
                "Empress isSafeBlinkColumn must enforce WorldBorder bounds");
        assertTrue(blinkColBody.contains("level.isLoaded(this.scratchBlinkPos)"),
                "Empress isSafeBlinkColumn must verify loaded chunk before reading blocks");
        assertTrue(blinkColBody.contains("floor.getCollisionShape(level, this.scratchBlinkPos).isEmpty()"),
                "Empress isSafeBlinkColumn must verify solid supporting floor");
        assertTrue(blinkColBody.contains("dy < 4"),
                "Empress isSafeBlinkColumn must verify 4 vertical blocks of clearance for 3.30F hitbox");

        // Boss 6: VulcanizedTitanColossus nearby-player guards on server particle bursts
        String colossusSrc = readV2("mob/v5/boss/VulcanizedTitanColossusEntity.java");
        for (String methodSig : List.of(
                "private void enterMeltdownPhase(",
                "private void executeFissureSlamImpact(",
                "public boolean doHurtTarget(",
                "public void die(DamageSource",
                "private void spawnFissureTelegraph(",
                "private void spawnRingParticles("
        )) {
            String body = extractMethodBody(colossusSrc, methodSig);
            assertTrue(body.contains("hasNearbyAlivePlayer("),
                    "VulcanizedTitanColossusEntity " + methodSig + " must guard server particles with hasNearbyAlivePlayer");
        }

        // Zero wild spawn placements for Boss 5 & Boss 6 in ModEntitiesV5
        String entitiesV5 = readV2("mob/v5/ModEntitiesV5.java");
        String placementsBody = extractMethodBody(entitiesV5, "public static void registerSpawnPlacements(");
        assertFalse(placementsBody.contains("ABYSSAL_OBSIDIAN_EMPRESS"),
                "Boss 5 must have ZERO wild spawn placements");
        assertFalse(placementsBody.contains("VULCANIZED_TITAN_COLOSSUS"),
                "Boss 6 must have ZERO wild spawn placements");
    }

    @Test
    void allFourV5PredatorsEnforceSpawnChunkHeightBorderSafetyAndZeroGcPatrol() throws IOException {
        for (String rel : V5_REGULAR_ENTITIES) {
            String src = readV2(rel);
            assertFalse(src.contains("new Vec3("), rel + " must not allocate per-tick Vec3");
            assertFalse(src.contains(".subtract("), rel + " must use scalar math instead of Vec3.subtract");
            assertFalse(src.contains(".scale("), rel + " must use scalar math instead of Vec3.scale");
            assertFalse(src.contains("pos.below(") || src.contains("pos.above("),
                    rel + " spawn rules must reuse ThreadLocal SPAWN_CHECK_POS");
            assertTrue(src.contains("SPAWN_CHECK_POS"), rel + " missing ThreadLocal SPAWN_CHECK_POS");
        }

        // Spawn rules chunk/height/border guards for all 4 regular V5 predators
        String anglerSpawn = extractMethodBody(readV2("mob/v5/abyss/AbyssalAnglerLeviathanEntity.java"),
                "public static boolean checkAnglerSpawnRules(");
        assertTrue(anglerSpawn.contains("level.isOutsideBuildHeight(pos)")
                        && anglerSpawn.contains("level.getWorldBorder().isWithinBounds(pos)")
                        && anglerSpawn.contains("level.isOutsideBuildHeight(checkPos)"),
                "AbyssalAnglerLeviathanEntity.checkAnglerSpawnRules must guard height, border, and offset probes");

        String crabSpawn = extractMethodBody(readV2("mob/v5/abyss/CoralMimicCrabEntity.java"),
                "public static boolean checkCoralCrabSpawnRules(");
        assertTrue(crabSpawn.contains("level.isOutsideBuildHeight(pos)")
                        && crabSpawn.contains("level.getWorldBorder().isWithinBounds(pos)")
                        && crabSpawn.contains("level.isOutsideBuildHeight(checkPos)"),
                "CoralMimicCrabEntity.checkCoralCrabSpawnRules must guard height, border, and floor probe");

        String wyvernSrc = readV2("mob/v5/hunter/ObsidianSkyWyvernEntity.java");
        String wyvernSpawn = extractMethodBody(wyvernSrc, "public static boolean checkWyvernSpawnRules(");
        assertTrue(wyvernSpawn.contains("pos == null")
                        && wyvernSpawn.contains("level.isOutsideBuildHeight(pos)")
                        && wyvernSpawn.contains("level.getWorldBorder().isWithinBounds(pos)")
                        && wyvernSpawn.contains("level.isOutsideBuildHeight(cursor)"),
                "ObsidianSkyWyvernEntity.checkWyvernSpawnRules must guard null, height, border, and +2 probe");
        String wyvernGround = extractMethodBody(wyvernSrc, "private double sampleGroundHeightBelow(");
        assertTrue(wyvernGround.contains("lvl.isOutsideBuildHeight(this.groundProbePos)")
                        && wyvernGround.contains("lvl.isLoaded(this.groundProbePos)"),
                "ObsidianSkyWyvernEntity.sampleGroundHeightBelow must clamp/guard build height & loaded chunk");

        String sentinelSrc = readV2("mob/v5/hunter/AmethystMimicSentinelEntity.java");
        String sentinelSpawn = extractMethodBody(sentinelSrc, "public static boolean checkCaveSentinelSpawnRules(");
        assertTrue(sentinelSpawn.contains("pos == null")
                        && sentinelSpawn.contains("level.isOutsideBuildHeight(pos)")
                        && sentinelSpawn.contains("level.getWorldBorder().isWithinBounds(pos)")
                        && sentinelSpawn.contains("level.isOutsideBuildHeight(cursor)"),
                "AmethystMimicSentinelEntity.checkCaveSentinelSpawnRules must guard null, height, border, and +1 probe");
        String sentinelGround = extractMethodBody(sentinelSrc, "private double sampleGroundHeightBelow(");
        assertTrue(sentinelGround.contains("lvl.isOutsideBuildHeight(this.groundProbePos)")
                        && sentinelGround.contains("lvl.isLoaded(this.groundProbePos)"),
                "AmethystMimicSentinelEntity.sampleGroundHeightBelow must clamp/guard build height & loaded chunk");

        // Liquid probes guard build height + loaded chunk
        for (String aquaticRel : List.of(
                "mob/v5/abyss/AbyssalAnglerLeviathanEntity.java",
                "mob/v5/abyss/CoralMimicCrabEntity.java"
        )) {
            String liquidBody = extractMethodBody(readV2(aquaticRel), "public boolean isInAnyLiquid(");
            assertTrue(liquidBody.contains("lvl.isOutsideBuildHeight(this.probePos)")
                            && liquidBody.contains("lvl.isLoaded(this.probePos)"),
                    aquaticRel + ".isInAnyLiquid must guard build height and chunk load status");
        }

        // Flying patrol goals clamp waypoints safely inside WorldBorder
        for (String flierRel : List.of(
                "mob/v5/abyss/AbyssalAnglerLeviathanEntity.java",
                "mob/v5/hunter/ObsidianSkyWyvernEntity.java",
                "mob/v5/hunter/AmethystMimicSentinelEntity.java"
        )) {
            String src = readV2(flierRel);
            assertTrue(src.contains("WorldBorder border =") && src.contains("border.getCenterX()"),
                    flierRel + " flying patrol must safely clamp waypoints inside WorldBorder (including shrunken borders)");
        }
    }

    @Test
    void allSixV5ModelsAndRenderersAreZeroAllocInBytecodeAndCacheEmissiveRenderTypes() throws IOException {
        assertEquals(6, V5_MODELS.size());
        assertEquals(7, V5_RENDERERS_AND_LAYERS.size());
        assertEquals(6, V5_EMISSIVE_LAYER_BINARY_NAMES.size());

        // 1. Source + JVMS bytecode verification: 0 heap allocations in setupAnim for all 6 V5 models
        for (String rel : V5_MODELS) {
            String src = readV2(rel);
            int idx = src.indexOf("void setupAnim(");
            assertTrue(idx >= 0, rel + " missing setupAnim");
            String body = extractMethodBodyFromIndex(src, idx);
            assertFalse(FORBIDDEN_MODEL_ANIM_ALLOC.matcher(body).find(),
                    rel + ".setupAnim must have 0 source-level allocations");

            String binaryName = "com.latexcraft.v2." + rel.substring(0, rel.length() - 5).replace('/', '.');
            byte[] bytes = loadClassBytesByName(binaryName);
            List<String> allocs = findAllocationOpcodesInMethods(bytes, Set.of("setupAnim"));
            assertTrue(allocs.isEmpty(),
                    binaryName + ".setupAnim must have 0 JVMS allocation opcodes, found: " + allocs);
        }

        // 2. Source + JVMS bytecode verification: 0 RenderTypes.eyes(...) or alloc opcodes in renderType()
        for (String rel : V5_RENDERERS_AND_LAYERS) {
            String src = readV2(rel);
            int idx = src.indexOf("public RenderType renderType()");
            if (idx >= 0) {
                String body = extractMethodBodyFromIndex(src, idx);
                assertFalse(body.contains("RenderTypes.eyes("),
                        rel + ".renderType() must return cached RenderType, not call RenderTypes.eyes per frame");
            }
        }
        for (String layerBinaryName : V5_EMISSIVE_LAYER_BINARY_NAMES) {
            byte[] bytes = loadClassBytesByName(layerBinaryName);
            List<String> allocs = findAllocationOpcodesInMethods(bytes, Set.of("renderType"));
            assertTrue(allocs.isEmpty(),
                    layerBinaryName + ".renderType() must have 0 JVMS allocation opcodes, found: " + allocs);
        }
    }

    @Test
    void alchemySovereignArmorTrophiesAltarsAndGrandArchEnforceZeroGcThreadSafetyAndZeroLeaks() throws IOException {
        // 1. Thread-safe volatile publication across all 5 Wave v1.0.63 standalone registrars
        for (String rel : V5_STATIC_REGISTRARS) {
            String src = readV2(rel);
            assertTrue(src.contains("private static volatile "),
                    rel + " must publish cached registered holder bundle via private static volatile");
        }

        // 2. SovereignAbyssalArmorItem: single-slot chestplate throttle + zero-alloc inventoryTick/countEquippedPieces
        String armorSrc = readV2("relic/SovereignAbyssalArmorItem.java");
        String armorTickBody = extractMethodBody(armorSrc, "public void inventoryTick(");
        assertTrue(armorTickBody.contains("ArmorType.CHESTPLATE") && armorTickBody.contains("EquipmentSlot.CHEST"),
                "SovereignAbyssalArmorItem.inventoryTick must execute once per set on CHEST slot");
        assertTrue(armorTickBody.contains("SovereignArmorMath.shouldTickPassive("),
                "SovereignAbyssalArmorItem.inventoryTick must throttle via SovereignArmorMath.shouldTickPassive");

        byte[] armorBytes = loadClassBytesByName("com.latexcraft.v2.relic.SovereignAbyssalArmorItem");
        List<String> armorHotAllocs = findAllocationOpcodesInMethods(
                armorBytes, Set.of("inventoryTick", "countEquippedPieces"));
        assertTrue(armorHotAllocs.isEmpty(),
                "SovereignAbyssalArmorItem.inventoryTick/countEquippedPieces must have 0 allocation opcodes, found: "
                        + armorHotAllocs);

        // Steady-state armor math stress check
        int fired = 0;
        for (int t = 0; t < 2_000; t++) {
            if (SovereignArmorMath.shouldTickPassive(t, 17)) {
                fired++;
            }
        }
        assertEquals(100, fired, "20-tick armor passive throttle must fire exactly 100 times in 2,000 ticks");

        // 3. LatexAlchemyItem: pre-allocated static dust maps, safe optional sound lookup, server-side guard
        String alchemySrc = readV2("alchemy/LatexAlchemyItem.java");
        assertTrue(alchemySrc.contains("EnumMap<LatexAlchemyType, DustParticleOptions> PRIMARY_DUST"),
                "LatexAlchemyItem must cache static DustParticleOptions per alchemy type");
        String finishBody = extractMethodBody(alchemySrc, "public ItemStack finishUsingItem(");
        assertTrue(finishBody.contains("!level.isClientSide()") && finishBody.contains("ServerLevel"),
                "LatexAlchemyItem.finishUsingItem must execute gameplay effects strictly server-side");
        String sfxBody = extractMethodBody(alchemySrc, "private static void playConsumeSfx(");
        assertTrue(sfxBody.contains("BuiltInRegistries.SOUND_EVENT.getOptional("),
                "LatexAlchemyItem.playConsumeSfx must resolve optional v5 sound safely with fallback");

        // 4. ModBossTrophiesV5: lazy cached fanfare particles
        String trophySrc = readV2("relic/ModBossTrophiesV5.java");
        String fanfareBody = extractMethodBody(trophySrc, "private static void spawnFanfareHalo(");
        assertFalse(fanfareBody.contains("new DustParticleOptions("),
                "BossTrophyV5Item.spawnFanfareHalo must reuse TrophyV5Particles cache");

        // 5. Zero-allocation bytecode verification on animateTick across all 3 Wave v1.0.63 particle blocks
        for (String blockBinaryName : List.of(
                "com.latexcraft.v2.decor.GlowingGooGlassTankBlock",
                "com.latexcraft.v2.relic.RelicPedestalV5Block",
                "com.latexcraft.v2.relic.SovereignSummonAltarBlock"
        )) {
            byte[] blockBytes = loadClassBytesByName(blockBinaryName);
            List<String> allocs = findAllocationOpcodesInMethods(blockBytes, Set.of("animateTick"));
            assertTrue(allocs.isEmpty(),
                    blockBinaryName + ".animateTick must have 0 JVMS allocation opcodes, found: " + allocs);
        }

        // 6. SovereignSummonAltarBlock thread-safety, lock release in finally, bounded map & pure-Java guard checks
        String altarSrc = readV2("relic/SovereignSummonAltarBlock.java");
        assertTrue(altarSrc.contains("ConcurrentHashMap<String, Long> ALTAR_LAST_SUMMON_TICK")
                        && altarSrc.contains("ConcurrentHashMap.newKeySet()"),
                "SovereignSummonAltarBlock must use ConcurrentHashMap for cooldowns and in-flight lock");
        assertTrue(altarSrc.contains("MAX_TRACKED_ALTARS") && altarSrc.contains("clearRuntimeState()"),
                "SovereignSummonAltarBlock must bound tracked altar map and expose clearRuntimeState()");
        String altarUseBody = extractMethodBody(altarSrc, "protected InteractionResult useItemOn(");
        assertTrue(altarUseBody.contains("finally {") && altarUseBody.contains("SUMMONS_IN_FLIGHT.remove(altarKey)"),
                "SovereignSummonAltarBlock.useItemOn must always release SUMMONS_IN_FLIGHT in finally");
        assertTrue(altarUseBody.contains("BuiltInRegistries.ENTITY_TYPE.getOptional("),
                "SovereignSummonAltarBlock must safely lookup boss entity types via getOptional");

        SovereignSummonAltarBlock.clearRuntimeState();
        assertEquals(SummonDecision.BLOCKED_WRONG_DIMENSION,
                SovereignSummonAltarBlock.evaluateSummonAttempt(false, false, false, -1L, 0L));
        assertEquals(SummonDecision.BLOCKED_IN_FLIGHT,
                SovereignSummonAltarBlock.evaluateSummonAttempt(true, true, false, -1L, 0L));
        assertEquals(SummonDecision.BLOCKED_ACTIVE_BOSS,
                SovereignSummonAltarBlock.evaluateSummonAttempt(true, false, true, -1L, 0L));
        assertEquals(SummonDecision.BLOCKED_COOLDOWN,
                SovereignSummonAltarBlock.evaluateSummonAttempt(true, false, false, 500L, 1699L));
        assertEquals(SummonDecision.ALLOW,
                SovereignSummonAltarBlock.evaluateSummonAttempt(true, false, false, 500L, 1700L));
        assertEquals(0L, SovereignSummonAltarBlock.computeRemainingCooldownSeconds(500L, 1700L));
        assertEquals(0L, SovereignSummonAltarBlock.computeRemainingCooldownSeconds(500L, 400L));
    }

    @Test
    void all44Wave63ClassesEnforceDedicatedServerSideSafetyZeroStaticLeakCachesAndJava25Compat() throws IOException {
        assertEquals(44, AUDITED_WAVE63_RELS.size(), "Canonical Wave v1.0.63 audit scope must cover all 44 classes");

        // Also walk mob/v5 & alchemy dynamically so any future additions remain guarded
        List<Path> dynamicPaths = new ArrayList<>();
        for (Path dir : List.of(V2_JAVA_ROOT.resolve(Path.of("mob", "v5")), V2_JAVA_ROOT.resolve("alchemy"))) {
            try (Stream<Path> walk = Files.walk(dir)) {
                walk.filter(Files::isRegularFile)
                        .filter(p -> p.toString().endsWith(".java"))
                        .forEach(dynamicPaths::add);
            }
        }
        assertTrue(dynamicPaths.size() >= 33, "Expected >=33 Java classes under mob/v5 & alchemy");

        for (String rel : AUDITED_WAVE63_RELS) {
            Path file = V2_JAVA_ROOT.resolve(rel);
            assertTrue(Files.isRegularFile(file), "Missing Wave v1.0.63 audited file: " + rel);
            String src = Files.readString(file, StandardCharsets.UTF_8);

            // 1. Zero static mutable Entity/Player/Level/Chunk leak caches
            assertFalse(STATIC_LEAK_CACHE_PATTERN.matcher(src).find(),
                    "Potential static Entity/Player/Level/Chunk leak cache in " + rel);

            // 2. Compiled classfile major version <= 69 (Java 25 LTS) & strict .client isolation
            String binaryName = "com.latexcraft.v2." + rel.substring(0, rel.length() - 5).replace('/', '.');
            byte[] classBytes = loadClassBytesByName(binaryName);
            int major = readClassMajorVersion(classBytes);
            assertTrue(major > 0 && major <= 69,
                    binaryName + " compiled major version " + major + " exceeds Java 25 LTS (69)");

            boolean isClientPackage = rel.contains("/client/");
            if (!isClientPackage) {
                assertFalse(src.contains("import net.minecraft.client."),
                        "Dedicated-server violation (client import outside .client) in " + rel);
                assertFalse(classConstantPoolContains(classBytes, "net/minecraft/client/"),
                        "Dedicated-server bytecode violation (net/minecraft/client/ in constant pool) in " + binaryName);
            }
        }
    }

    // -------------------------------------------------------------------------
    // Helpers
    // -------------------------------------------------------------------------

    private static Path findModuleRoot() {
        Path cur = Path.of("").toAbsolutePath().normalize();
        while (cur != null) {
            if (Files.isDirectory(cur.resolve(Path.of("src", "main", "java", "com", "latexcraft")))) {
                return cur;
            }
            Path sub = cur.resolve(Path.of("port", "mods-src", "latexcraft"));
            if (Files.isDirectory(sub.resolve(Path.of("src", "main", "java", "com", "latexcraft")))) {
                return sub;
            }
            cur = cur.getParent();
        }
        throw new IllegalStateException("Cannot locate latexcraft module root from " + Path.of("").toAbsolutePath());
    }

    private static String readV2(String relPath) throws IOException {
        Path file = V2_JAVA_ROOT.resolve(relPath);
        assertTrue(Files.isRegularFile(file), "Missing audited Wave v1.0.63 file: " + file);
        return Files.readString(file, StandardCharsets.UTF_8);
    }

    private static String extractMethodBody(String source, String signaturePrefix) {
        int start = source.indexOf(signaturePrefix);
        assertTrue(start >= 0, "Could not locate method signature: " + signaturePrefix);
        return extractMethodBodyFromIndex(source, start);
    }

    private static String extractMethodBodyFromIndex(String source, int start) {
        int braceStart = source.indexOf('{', start);
        assertTrue(braceStart >= 0, "Missing opening brace for method at offset " + start);
        int depth = 0;
        boolean inLineComment = false;
        boolean inBlockComment = false;
        boolean inString = false;
        boolean inChar = false;
        for (int i = braceStart; i < source.length(); i++) {
            char c = source.charAt(i);
            char next = (i + 1 < source.length()) ? source.charAt(i + 1) : '\0';
            if (inLineComment) {
                if (c == '\n') {
                    inLineComment = false;
                }
                continue;
            }
            if (inBlockComment) {
                if (c == '*' && next == '/') {
                    inBlockComment = false;
                    i++;
                }
                continue;
            }
            if (inString) {
                if (c == '\\') {
                    i++;
                } else if (c == '"') {
                    inString = false;
                }
                continue;
            }
            if (inChar) {
                if (c == '\\') {
                    i++;
                } else if (c == '\'') {
                    inChar = false;
                }
                continue;
            }
            if (c == '/' && next == '/') {
                inLineComment = true;
                i++;
                continue;
            }
            if (c == '/' && next == '*') {
                inBlockComment = true;
                i++;
                continue;
            }
            if (c == '"') {
                inString = true;
                continue;
            }
            if (c == '\'') {
                inChar = true;
                continue;
            }
            if (c == '{') {
                depth++;
            } else if (c == '}') {
                depth--;
                if (depth == 0) {
                    return source.substring(braceStart, i + 1);
                }
            }
        }
        throw new IllegalStateException("Unbalanced braces starting at offset " + start);
    }

    private static byte[] loadClassBytesByName(String binaryName) throws IOException {
        String resourcePath = binaryName.replace('.', '/') + ".class";
        try (InputStream in = Wave63PerfAndSafetyAuditTest.class.getClassLoader().getResourceAsStream(resourcePath)) {
            assertNotNull(in, "Unable to read compiled bytecode for " + resourcePath);
            return in.readAllBytes();
        }
    }

    private static int readClassMajorVersion(byte[] classBytes) throws IOException {
        try (DataInputStream in = new DataInputStream(new ByteArrayInputStream(classBytes))) {
            assertEquals(0xCAFEBABE, in.readInt(), "Invalid classfile magic");
            in.readUnsignedShort(); // minor
            return in.readUnsignedShort(); // major
        }
    }

    private static boolean classConstantPoolContains(byte[] classBytes, String needle) throws IOException {
        try (DataInputStream in = new DataInputStream(new ByteArrayInputStream(classBytes))) {
            assertEquals(0xCAFEBABE, in.readInt(), "Invalid classfile magic");
            in.readUnsignedShort(); // minor
            in.readUnsignedShort(); // major
            int cpCount = in.readUnsignedShort();
            for (int i = 1; i < cpCount; i++) {
                int tag = in.readUnsignedByte();
                switch (tag) {
                    case 1 -> {
                        if (in.readUTF().contains(needle)) {
                            return true;
                        }
                    }
                    case 3, 4 -> in.skipBytes(4);
                    case 5, 6 -> {
                        in.skipBytes(8);
                        i++;
                    }
                    case 7, 8, 16, 19, 20 -> in.skipBytes(2);
                    case 9, 10, 11, 12, 17, 18 -> in.skipBytes(4);
                    case 15 -> in.skipBytes(3);
                    default -> fail("Unsupported constant pool tag " + tag);
                }
            }
        }
        return false;
    }

    private static List<String> findAllocationOpcodesInMethods(byte[] classBytes, Set<String> targetMethodNames)
            throws IOException {
        List<String> hits = new ArrayList<>();
        int matchedTargets = 0;
        try (DataInputStream in = new DataInputStream(new ByteArrayInputStream(classBytes))) {
            assertEquals(0xCAFEBABE, in.readInt(), "Invalid classfile magic");
            in.readUnsignedShort(); // minor
            in.readUnsignedShort(); // major
            int cpCount = in.readUnsignedShort();
            String[] utf8 = new String[cpCount];
            for (int i = 1; i < cpCount; i++) {
                int tag = in.readUnsignedByte();
                switch (tag) {
                    case 1 -> utf8[i] = in.readUTF();
                    case 3, 4 -> in.skipBytes(4);
                    case 5, 6 -> {
                        in.skipBytes(8);
                        i++;
                    }
                    case 7, 8, 16, 19, 20 -> in.skipBytes(2);
                    case 9, 10, 11, 12, 17, 18 -> in.skipBytes(4);
                    case 15 -> in.skipBytes(3);
                    default -> fail("Unsupported constant pool tag " + tag);
                }
            }
            in.readUnsignedShort(); // access_flags
            in.readUnsignedShort(); // this_class
            in.readUnsignedShort(); // super_class
            int ifCount = in.readUnsignedShort();
            in.skipBytes(ifCount * 2);

            int fieldCount = in.readUnsignedShort();
            for (int f = 0; f < fieldCount; f++) {
                in.skipBytes(6);
                int attrCount = in.readUnsignedShort();
                for (int a = 0; a < attrCount; a++) {
                    in.readUnsignedShort();
                    int len = in.readInt();
                    in.skipBytes(len);
                }
            }

            int methodCount = in.readUnsignedShort();
            for (int m = 0; m < methodCount; m++) {
                in.readUnsignedShort(); // access_flags
                String methodName = utf8[in.readUnsignedShort()];
                String methodDesc = utf8[in.readUnsignedShort()];
                int attrCount = in.readUnsignedShort();
                boolean shouldScan = targetMethodNames.contains(methodName);
                if (shouldScan) {
                    matchedTargets++;
                }
                for (int a = 0; a < attrCount; a++) {
                    String attrName = utf8[in.readUnsignedShort()];
                    int attrLen = in.readInt();
                    if ("Code".equals(attrName) && shouldScan) {
                        byte[] attrData = in.readNBytes(attrLen);
                        scanCodeForAllocations(methodName + methodDesc, attrData, hits);
                    } else {
                        in.skipBytes(attrLen);
                    }
                }
            }
        }
        assertTrue(matchedTargets >= targetMethodNames.size(),
                "Expected to find all target methods " + targetMethodNames + ", matched=" + matchedTargets);
        return hits;
    }

    private static void scanCodeForAllocations(String methodSig, byte[] codeAttr, List<String> hits) throws IOException {
        try (DataInputStream in = new DataInputStream(new ByteArrayInputStream(codeAttr))) {
            in.readUnsignedShort(); // max_stack
            in.readUnsignedShort(); // max_locals
            int codeLen = in.readInt();
            byte[] code = in.readNBytes(codeLen);

            int pc = 0;
            while (pc < code.length) {
                int op = code[pc] & 0xFF;
                switch (op) {
                    case 0xBB -> { // new
                        hits.add(methodSig + "@pc=" + pc + ":new");
                        pc += 3;
                    }
                    case 0xBC -> { // newarray
                        hits.add(methodSig + "@pc=" + pc + ":newarray");
                        pc += 2;
                    }
                    case 0xBD -> { // anewarray
                        hits.add(methodSig + "@pc=" + pc + ":anewarray");
                        pc += 3;
                    }
                    case 0xC5 -> { // multianewarray
                        hits.add(methodSig + "@pc=" + pc + ":multianewarray");
                        pc += 4;
                    }
                    case 0xAA -> { // tableswitch
                        int pad = (4 - ((pc + 1) & 3)) & 3;
                        int base = pc + 1 + pad;
                        int low = readIntBE(code, base + 4);
                        int high = readIntBE(code, base + 8);
                        pc = base + 12 + (high - low + 1) * 4;
                    }
                    case 0xAB -> { // lookupswitch
                        int pad = (4 - ((pc + 1) & 3)) & 3;
                        int base = pc + 1 + pad;
                        int npairs = readIntBE(code, base + 4);
                        pc = base + 8 + npairs * 8;
                    }
                    case 0xC4 -> { // wide
                        int wideOp = code[pc + 1] & 0xFF;
                        pc += (wideOp == 0x84) ? 6 : 4;
                    }
                    default -> pc += opcodeLength(op);
                }
            }
        }
    }

    private static int readIntBE(byte[] arr, int off) {
        return ((arr[off] & 0xFF) << 24)
                | ((arr[off + 1] & 0xFF) << 16)
                | ((arr[off + 2] & 0xFF) << 8)
                | (arr[off + 3] & 0xFF);
    }

    private static int opcodeLength(int op) {
        return switch (op) {
            case 0x10, 0x12, 0x15, 0x16, 0x17, 0x18, 0x19,
                 0x36, 0x37, 0x38, 0x39, 0x3A, 0xA9 -> 2;
            case 0x11, 0x13, 0x14, 0x84,
                 0x99, 0x9A, 0x9B, 0x9C, 0x9D, 0x9E, 0x9F, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5, 0xA6, 0xA7, 0xA8,
                 0xB2, 0xB3, 0xB4, 0xB5, 0xB6, 0xB7, 0xB8,
                 0xC0, 0xC1, 0xC6, 0xC7 -> 3;
            case 0xB9, 0xBA, 0xC8, 0xC9 -> 5;
            default -> 1;
        };
    }
}
