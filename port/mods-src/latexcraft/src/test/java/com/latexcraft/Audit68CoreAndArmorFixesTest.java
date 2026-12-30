package com.latexcraft;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.latexcraft.combat.CombatSynergyMath;
import com.latexcraft.combat.LatexCombatSynergyHandler;
import com.latexcraft.item.armor.WearableHelper;
import com.latexcraft.item.dye.LatexTooltipHelper;
import com.latexcraft.v2.effect.RubberBoundEffect;
import com.latexcraft.v2.relic.BossRelicCharmMath;
import com.latexcraft.v2.relic.BossRelicCharmV7Math;
import com.latexcraft.v2.relic.PantheonV8Math;
import com.latexcraft.v2.relic.SovereignAbyssalArmorItem;
import java.io.IOException;
import java.lang.reflect.Method;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import net.minecraft.world.phys.Vec3;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.event.entity.living.MobEffectEvent;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone regression suite for Wave v1.0.68 Phase 2 fix branch
 * {@code fix68/core-effects-portal-armor}, covering all 11 core effect, portal safety, charm,
 * Sovereign armor, wearable synergy, Curios, and collar fixes.
 */
class Audit68CoreAndArmorFixesTest {

    private static Path javaRoot;

    @BeforeAll
    static void locateJavaRoot() {
        Path cur = Path.of("").toAbsolutePath().normalize();
        while (cur != null && !Files.isRegularFile(cur.resolve("build.gradle"))) {
            cur = cur.getParent();
        }
        assertNotNull(cur, "Could not locate latexcraft module root");
        javaRoot = cur.resolve(Path.of("src", "main", "java", "com", "latexcraft"));
        assertTrue(Files.isDirectory(javaRoot), "Missing java root: " + javaRoot);
    }

    @Test
    void item1EffectsUseSyncVelocityClearAnchorsOnServerStopAndCheckAddEffectReturn() throws IOException {
        // Direct RubberBoundEffect anchor map lifecycle check
        UUID entityId = UUID.randomUUID();
        Vec3 anchor = new Vec3(12.5, 64.0, -48.25);
        try {
            RubberBoundEffect.setAnchor(entityId, anchor);
            assertEquals(Optional.of(anchor), RubberBoundEffect.getAnchor(entityId));
            RubberBoundEffect.clearAllAnchors();
            assertTrue(RubberBoundEffect.getAnchor(entityId).isEmpty(),
                    "clearAllAnchors must clear all stored anchor coordinates");
        } finally {
            RubberBoundEffect.clearAllAnchors();
        }

        String boundSrc = readJava("v2/effect/RubberBoundEffect.java");
        assertTrue(boundSrc.contains("entity.syncVelocity = true;"),
                "RubberBoundEffect must sync velocity to players via syncVelocity = true");
        assertFalse(boundSrc.contains("needsSync"),
                "RubberBoundEffect must not use needsSync (omits self on ServerPlayer)");

        String cagedSrc = readJava("v2/effect/RubberCagedEffect.java");
        assertTrue(cagedSrc.contains("entity.syncVelocity = true;"),
                "RubberCagedEffect must sync velocity lock to players via syncVelocity = true");
        assertFalse(cagedSrc.contains("needsSync"),
                "RubberCagedEffect must not use needsSync (omits self on ServerPlayer)");

        String eventsSrc = readJava("v2/effect/EffectEventsV2.java");
        assertTrue(eventsSrc.contains("ServerStoppedEvent"),
                "EffectEventsV2 must hook ServerStoppedEvent");
        assertTrue(eventsSrc.contains("RubberBoundEffect.clearAllAnchors()"),
                "EffectEventsV2 must clear RubberBoundEffect anchors on server stop");

        String modEffectsSrc = readJava("v2/effect/ModEffectsV2.java");
        assertTrue(modEffectsSrc.contains("boolean applied = entity.addEffect("),
                "applyRubberBound must check entity.addEffect(...) boolean return");
        int addIdx = modEffectsSrc.indexOf("boolean applied = entity.addEffect(");
        int setIdx = modEffectsSrc.indexOf("RubberBoundEffect.setAnchor(", addIdx);
        int clearIdx = modEffectsSrc.indexOf("RubberBoundEffect.clearAnchor(", addIdx);
        assertTrue(addIdx > 0 && setIdx > addIdx && clearIdx > setIdx,
                "applyRubberBound must setAnchor only when applied and clearAnchor on rejection");
    }

    @Test
    void item2LuminousLotusTeaPreservesBeneficialWhiteGooAndRubberscreen() throws IOException {
        String alchemySrc = readJava("v2/alchemy/LatexAlchemyItem.java");
        int listStart = alchemySrc.indexOf("LATEX_CURED_EFFECT_IDS = List.of(");
        assertTrue(listStart > 0, "Missing LATEX_CURED_EFFECT_IDS declaration");
        int listEnd = alchemySrc.indexOf(");", listStart);
        String listBlock = alchemySrc.substring(listStart, listEnd);

        assertTrue(listBlock.contains("ModIdsV2.GOO_COATED_BLACK"), "Must still cure goo_coated_black");
        assertTrue(listBlock.contains("ModIdsV2.RUBBER_BOUND"), "Must still cure rubber_bound");
        assertTrue(listBlock.contains("ModIdsV2.RUBBER_CAGED"), "Must still cure rubber_caged");
        assertFalse(listBlock.contains("ModIdsV2.GOO_COATED_WHITE"),
                "Must NOT strip beneficial goo_coated_white buff");
        assertFalse(listBlock.contains("ModIdsV2.RUBBERSCREEN"),
                "Must NOT strip beneficial rubberscreen shield");
    }

    @Test
    void item3LatexPortalBlockRejectsFluidHeadroomAndLoads3x3SearchChunks() throws IOException {
        String portalSrc = readJava("v2/dimension/LatexPortalBlock.java");

        int headroomIdx = portalSrc.indexOf("private static boolean isHeadroomClear(");
        assertTrue(headroomIdx > 0);
        String headroomBody = portalSrc.substring(headroomIdx, portalSrc.indexOf("return true;", headroomIdx) + 16);
        assertTrue(headroomBody.contains("!state.getFluidState().isEmpty()"),
                "isHeadroomClear must reject water/lava/liquid latex fluids");

        int searchIdx = portalSrc.indexOf("private static Optional<BlockPos> findExistingPortal(");
        assertTrue(searchIdx > 0);
        int loopIdx = portalSrc.indexOf("for (int dx = -PORTAL_SEARCH_RADIUS", searchIdx);
        String preloadBlock = portalSrc.substring(searchIdx, loopIdx);
        assertTrue(preloadBlock.contains("(centerX - PORTAL_SEARCH_RADIUS) >> 4")
                        && preloadBlock.contains("(centerX + PORTAL_SEARCH_RADIUS) >> 4")
                        && preloadBlock.contains("(centerZ - PORTAL_SEARCH_RADIUS) >> 4")
                        && preloadBlock.contains("(centerZ + PORTAL_SEARCH_RADIUS) >> 4")
                        && preloadBlock.contains("level.getChunk(cx, cz)"),
                "findExistingPortal must load all intersecting chunks in +-PORTAL_SEARCH_RADIUS (max 3x3)");
    }

    @Test
    void item4ResonanceReturnShardAbortsWarpWhenRubberCaged() throws IOException {
        String shardSrc = readJava("v2/utility/ResonanceReturnShardItem.java");
        int cageIdx = shardSrc.indexOf("ModEffectsV2.isRubberCaged(serverPlayer)");
        int teleportIdx = shardSrc.indexOf("serverPlayer.teleportTo(");
        assertTrue(cageIdx > 0 && teleportIdx > cageIdx,
                "ResonanceReturnShardItem must check ModEffectsV2.isRubberCaged before teleportTo");
        assertTrue(shardSrc.contains("message.latexcraft.resonance_return_shard.caged"),
                "ResonanceReturnShardItem must notify caged player via overlay message");
    }

    @Test
    void item5BossRelicCharmMathUpgradesLowerAmplifierImmediately() {
        // Core bug fix: Speed I / Haste I with ample remaining duration MUST immediately upgrade to II
        assertTrue(BossRelicCharmMath.shouldRefreshEffect(200, 0, 1, 35),
                "Speed II / Haste II charm must upgrade active amplifier 0 even with 200t remaining");
        assertTrue(BossRelicCharmMath.shouldRefreshEffect(500, 1, 2, 35),
                "Higher target amplifier must always refresh");
        assertTrue(BossRelicCharmV7Math.shouldRefreshEffect(220, 0, 1, 35),
                "V7 charms (Behemoth Speed II / Matriarch Haste II) must inherit amplifier upgrade fix");
        assertTrue(PantheonV8Math.shouldRefreshEffect(220, 0, 1, 35),
                "V8 Pantheon charms (Archon Speed II) must inherit amplifier upgrade fix");

        // Must still protect stronger active amplifiers and skip steady-state equal-amplifier churn
        assertFalse(BossRelicCharmMath.shouldRefreshEffect(10, 1, 0, 35),
                "Must never overwrite stronger active amplifier");
        assertFalse(BossRelicCharmMath.shouldRefreshEffect(10, 2, 1, 35),
                "Must never overwrite stronger active amplifier");
        assertFalse(BossRelicCharmMath.shouldRefreshEffect(35, 1, 1, 35),
                "Equal amplifier at threshold must skip allocation");
        assertTrue(BossRelicCharmMath.shouldRefreshEffect(34, 1, 1, 35),
                "Equal amplifier below threshold must refresh");
        assertTrue(BossRelicCharmMath.shouldRefreshEffect(-1, -1, 0, 35),
                "Absent effect must always apply");
    }

    @Test
    void item6BossCharmEventsV7CleansUpHadalSwimModifierBeforeSpectatorReturn() throws IOException {
        String v7Src = readJava("v2/relic/BossCharmEventsV7.java");
        int tickIdx = v7Src.indexOf("private static void onEntityTick(");
        assertTrue(tickIdx > 0);
        int spectatorIdx = v7Src.indexOf("player.isSpectator()", tickIdx);
        int passiveIdx = v7Src.indexOf("BossRelicCharmV7Math.shouldTickPassive", tickIdx);
        assertTrue(spectatorIdx > tickIdx && passiveIdx > spectatorIdx);
        String spectatorBlock = v7Src.substring(spectatorIdx, passiveIdx);
        assertTrue(spectatorBlock.contains("removeHadalSwimModifier(player)"),
                "Spectator/dead early-return branch must strip HADAL_LATEX_SWIM_MODIFIER_ID before returning");
    }

    @Test
    void item7SovereignAbyssalArmorBlocksBlackGooAndRubberBoundProactively() throws Exception {
        Method regMethod = SovereignAbyssalArmorItem.class.getMethod("registerEvents", IEventBus.class);
        assertNotNull(regMethod);
        Method handler = SovereignAbyssalArmorItem.class.getDeclaredMethod(
                "onMobEffectApplicable", MobEffectEvent.Applicable.class);
        assertNotNull(handler);

        String sovereignSrc = readJava("v2/relic/SovereignAbyssalArmorItem.java");
        assertTrue(sovereignSrc.contains("MobEffectEvent.Applicable.Result.DO_NOT_APPLY"),
                "SovereignAbyssalArmorItem must cancel Black Goo / Rubber Bound with DO_NOT_APPLY");
        assertTrue(sovereignSrc.contains("SovereignArmorMath.isFullSet(countEquippedPieces(player))"));

        String effectEventsSrc = readJava("v2/effect/EffectEventsV2.java");
        assertTrue(effectEventsSrc.contains("SovereignAbyssalArmorItem.registerEvents(gameEventBus)"),
                "EffectEventsV2.register must wire SovereignAbyssalArmorItem's MobEffectEvent.Applicable listener");
    }

    @Test
    void item8SovereignArmorCuriosCatsuitAndTooltipSynergyParityAreUnified() throws IOException {
        // Pure-Java CombatSynergyMath includes all 4 Sovereign Abyssal armor pieces in distinct slots
        assertEquals(CombatSynergyMath.SLOT_BIT_HEAD,
                CombatSynergyMath.slotBitForInsulatingItemId("sovereign_abyssal_helmet"));
        assertEquals(CombatSynergyMath.SLOT_BIT_CHEST,
                CombatSynergyMath.slotBitForInsulatingItemId("latexcraft:sovereign_abyssal_chestplate"));
        assertEquals(CombatSynergyMath.SLOT_BIT_LEGS,
                CombatSynergyMath.slotBitForInsulatingItemId("sovereign_abyssal_leggings"));
        assertEquals(CombatSynergyMath.SLOT_BIT_FEET,
                CombatSynergyMath.slotBitForInsulatingItemId("latexcraft:sovereign_abyssal_boots"));

        assertEquals(4, CombatSynergyMath.countInsulatingPieces(List.of(
                "sovereign_abyssal_helmet",
                "sovereign_abyssal_chestplate",
                "sovereign_abyssal_leggings",
                "sovereign_abyssal_boots"
        )));
        assertTrue(CombatSynergyMath.hasRubberInsulationSetBonus(4));
        assertEquals(1, CombatSynergyMath.countInsulatingPieces(List.of(
                "sovereign_abyssal_chestplate",
                "latex_catsuit_chest",
                "rubber_steel_chestplate"
        )), "Same-slot chest pieces must deduplicate to 1 bit");

        // Null-entity safety across updated helpers
        assertFalse(WearableHelper.isWearingCatsuitChest(null));
        assertEquals(0, LatexCombatSynergyHandler.countEquippedInsulatingPieces(null));
        assertEquals(0, LatexTooltipHelper.countEquippedInsulationPieces(null));

        // Source contract checks for runtime entity/stack helpers
        String helperSrc = readJava("item/armor/WearableHelper.java");
        assertTrue(helperSrc.contains("item instanceof SovereignAbyssalArmorItem sa && sa.getArmorType() == ArmorType.BOOTS"),
                "WearableHelper.isGooImmuneStack must recognize SovereignAbyssalArmorItem boots");
        assertTrue(helperSrc.contains("CuriosCompat.hasCurioInSlot(entity, CuriosCompat.SLOT_BODY, IS_CATSUIT_CHEST)"),
                "WearableHelper must check Curios body slot for latex_catsuit_chest");

        String synergySrc = readJava("combat/LatexCombatSynergyHandler.java");
        assertTrue(synergySrc.contains("SovereignAbyssalArmorItem"),
                "LatexCombatSynergyHandler must count SovereignAbyssalArmorItem pieces");
        assertTrue(synergySrc.contains("WearableHelper.isWearingCatsuitChest(entity)"),
                "LatexCombatSynergyHandler must count Curios body catsuit chest");

        String tooltipSrc = readJava("item/dye/LatexTooltipHelper.java");
        assertTrue(tooltipSrc.contains("item instanceof SovereignAbyssalArmorItem"),
                "LatexTooltipHelper.isInsulationSetStack must include SovereignAbyssalArmorItem");
        assertTrue(tooltipSrc.contains("return LatexCombatSynergyHandler.countEquippedInsulatingPieces(entity);"),
                "LatexTooltipHelper.countEquippedInsulationPieces must delegate directly to LatexCombatSynergyHandler");
    }

    @Test
    void item9WearableEventsSyncsWaterSlideAndPreservesAnvilRenames() throws IOException {
        String wearableEventsSrc = readJava("item/armor/WearableEvents.java");
        assertTrue(wearableEventsSrc.contains("player.isLocalPlayer()"),
                "WearableEvents must mirror water-slide propulsion for the local client player");
        assertTrue(wearableEventsSrc.contains("entity.syncVelocity = true;"),
                "tickBootsWaterSlide must set syncVelocity = true on server");
        assertFalse(wearableEventsSrc.contains("needsSync = true"),
                "WearableEvents must use syncVelocity = true rather than needsSync = true");

        int anvilIdx = wearableEventsSrc.indexOf("private static void onAnvilUpdate(");
        assertTrue(anvilIdx > 0);
        String anvilBlock = wearableEventsSrc.substring(anvilIdx);
        assertTrue(anvilBlock.contains("DataComponents.CUSTOM_NAME"),
                "onAnvilUpdate must apply/clear DataComponents.CUSTOM_NAME");
        assertTrue(anvilBlock.contains("event.getName()"),
                "onAnvilUpdate must inspect event.getName()");
        int firstCall = anvilBlock.indexOf("applyAnvilRename(out, event.getName())");
        int secondCall = anvilBlock.indexOf("applyAnvilRename(out, event.getName())", firstCall + 1);
        assertTrue(firstCall > 0 && secondCall > firstCall,
                "Both gas-mask recharge and fallback armor repair branches must preserve custom renames");
    }

    @Test
    void item10CuriosCompatBridgeUsesScopedModifierIdsCanEquipGuardAndRegistersCatsuitChest() throws IOException {
        String bridgeSrc = readJava("compat/curios/CuriosCompatBridge.java");
        assertTrue(bridgeSrc.contains("WearableRegistry.LATEX_CATSUIT_CHEST.get()"),
                "CuriosCompatBridge must register LATEX_CATSUIT_CHEST in registerAllCurios");
        assertTrue(bridgeSrc.contains("public boolean canEquip(SlotContext slotContext, ItemStack stack)"),
                "CuriosCompatBridge must implement ICurioItem#canEquip to prevent duplicate armor+Curios equips");
        assertTrue(bridgeSrc.contains("hasSameItemInVanillaSlot("),
                "canEquip must guard against matching item already worn in vanilla slot");
        assertTrue(bridgeSrc.contains("CURIOS_HARNESS_TOUGHNESS_ID")
                        && bridgeSrc.contains("CURIOS_HARNESS_KNOCKBACK_ID")
                        && bridgeSrc.contains("CURIOS_GLOVES_ATTACK_SPEED_ID")
                        && bridgeSrc.contains("CURIOS_GLOVES_MINING_SPEED_ID")
                        && bridgeSrc.contains("CURIOS_BOOTS_WATER_MOVEMENT_ID")
                        && bridgeSrc.contains("CURIOS_HEELS_JUMP_ID"),
                "CuriosCompatBridge must use Curios-scoped AttributeModifier IDs");
        assertFalse(bridgeSrc.contains("LatexHarnessItem.TOUGHNESS_MODIFIER_ID")
                        || bridgeSrc.contains("LatexBootsItem.WATER_MOVEMENT_MODIFIER_ID")
                        || bridgeSrc.contains("LatexHeelsItem.JUMP_MODIFIER_ID"),
                "CuriosCompatBridge must not share vanilla armor AttributeModifier IDs");
    }

    @Test
    void item11CollarsAreRepairableEnchantableAndSnapWearHonorsActiveCollar() throws IOException {
        String leashRegSrc = readJava("leash/LeashRegistry.java");
        assertTrue(leashRegSrc.contains(".enchantable(ModArmorMaterials.LATEX_ENCHANTABILITY)"),
                "LATEX_COLLAR must be enchantable");
        assertTrue(leashRegSrc.contains(".repairable(ModArmorMaterials.REPAIRS_LATEX_ARMOR)"),
                "LATEX_COLLAR must be repairable with REPAIRS_LATEX_ARMOR");
        assertTrue(leashRegSrc.contains(".enchantable(ModArmorMaterials.RUBBER_STEEL_ENCHANTABILITY)"),
                "REINFORCED_COLLAR must be enchantable");
        assertTrue(leashRegSrc.contains(".repairable(ModArmorMaterials.REPAIRS_RUBBER_STEEL_ARMOR)"),
                "REINFORCED_COLLAR must be repairable with REPAIRS_RUBBER_STEEL_ARMOR");

        String tickSrc = readJava("leash/LeashTickHandler.java");
        int snapIdx = tickSrc.indexOf("private static void applySnapWearIfStandardCollar(");
        assertTrue(snapIdx > 0);
        int endIdx = tickSrc.indexOf("private static void index(", snapIdx);
        String snapBlock = tickSrc.substring(snapIdx, endIdx);
        assertTrue(snapBlock.contains("LatexCollarItem.findWornCollar(living)"),
                "applySnapWearIfStandardCollar must resolve active collar via LatexCollarItem.findWornCollar");
        assertTrue(snapBlock.contains("collar.isReinforced()"),
                "Reinforced active collar must skip snap wear without touching backup offhand collar");
        assertTrue(snapBlock.contains("activeCollar.hurtAndBreak(1, serverLevel, living"),
                "Standard collar worn in Curios slot must still receive server-side snap wear");
    }

    @Test
    void allModifiedSourceFilesAreBomFreeAndDedicatedServerSafe() throws IOException {
        List<String> modified = List.of(
                "v2/effect/RubberBoundEffect.java",
                "v2/effect/RubberCagedEffect.java",
                "v2/effect/EffectEventsV2.java",
                "v2/effect/ModEffectsV2.java",
                "v2/alchemy/LatexAlchemyItem.java",
                "v2/dimension/LatexPortalBlock.java",
                "v2/utility/ResonanceReturnShardItem.java",
                "v2/relic/BossRelicCharmMath.java",
                "v2/relic/BossCharmEventsV7.java",
                "v2/relic/SovereignAbyssalArmorItem.java",
                "item/armor/WearableHelper.java",
                "item/armor/WearableEvents.java",
                "combat/CombatSynergyMath.java",
                "combat/LatexCombatSynergyHandler.java",
                "item/dye/LatexTooltipHelper.java",
                "compat/curios/CuriosCompatBridge.java",
                "leash/LeashRegistry.java",
                "leash/LeashTickHandler.java"
        );
        String forbiddenClient = "net.minecraft." + "client.";
        for (String rel : modified) {
            Path p = javaRoot.resolve(rel);
            byte[] raw = Files.readAllBytes(p);
            assertFalse(raw.length >= 3
                            && (raw[0] & 0xFF) == 0xEF
                            && (raw[1] & 0xFF) == 0xBB
                            && (raw[2] & 0xFF) == 0xBF,
                    "UTF-8 BOM detected in " + rel);
            String src = new String(raw, StandardCharsets.UTF_8);
            for (String line : src.split("\\R")) {
                String trimmed = line.trim();
                if (trimmed.startsWith("*") || trimmed.startsWith("//") || trimmed.startsWith("/*")) {
                    continue;
                }
                assertFalse(trimmed.contains(forbiddenClient),
                        rel + " must remain strictly dedicated-server safe (zero client imports): " + trimmed);
            }
        }
    }

    private static String readJava(String relativePath) throws IOException {
        return Files.readString(javaRoot.resolve(relativePath), StandardCharsets.UTF_8);
    }
}
