package com.latexcraft;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.junit.jupiter.api.Assertions.fail;

import com.latexcraft.compat.ifcompat.IndustrialForegoingCompat;
import java.io.ByteArrayInputStream;
import java.io.DataInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import org.junit.jupiter.api.Test;

/**
 * Audit 68 regression suite ({@code fix68/weapons-projectiles-compat}) covering all 14 hardened
 * weapon, projectile, boss-relic, and Industrial Foregoing compat classes:
 * <ul>
 *   <li>P0-1: {@code RubberSteelBladeItem} parry re-entrancy guard, pre-counter state consumption,
 *       direct-melee gating, and non-parryable damage-type exclusions.</li>
 *   <li>P1-3: Creative/PvP/ally/pet target filters and {@code hurtServer == true} CC/pull/launch
 *       gating across Baton, Maul, Whip, Goo, Bolas, Rope, Seraph, Archon, Hydra, and Colossus.</li>
 *   <li>P1-9: Block-ray / line-of-sight wall-clip guards on Whip, Archon Scythe (AABB
 *       {@code noCollision} + LOS + caged/mounted shadow-step guard), and Colossus Hammer (LOS +
 *       near-ground fall-reset guard).</li>
 *   <li>P1-1, P1-2 &amp; P2-5: Goo puddle bounds/fluid/mobGriefing/immunity/splash guards, Bolas
 *       {@code #c:bosses} exemption &amp; {@code stopRiding()} dismount before teleport, and Rope
 *       stake ring bounds + old-stake cleanup.</li>
 *   <li>P1-6 &amp; P1-8: {@code BehemothAbyssalTridentItem} V1+V2 latex fluid check and
 *       {@code IndustrialForegoingCompat} gating ONLY {@code industrialforegoing:*} fluids on
 *       {@code isLoaded()}.</li>
 * </ul>
 */
final class Audit68WeaponsAndProjectilesTest {

    private static final Path MODULE_ROOT = findModuleRoot();
    private static final Path JAVA_ROOT =
            MODULE_ROOT.resolve(Path.of("src", "main", "java", "com", "latexcraft"));

    private static final List<String> AUDITED_FILES = List.of(
            "item/weapon/RubberSteelBladeItem.java",
            "item/weapon/RubberSteelBatonItem.java",
            "item/weapon/RubberSteelMaulItem.java",
            "item/weapon/LatexWhipItem.java",
            "entity/LatexGooProjectileEntity.java",
            "v2/weapon/bolas/ChainBolasProjectileEntity.java",
            "v2/weapon/bolas/RubberCageEntity.java",
            "v2/weapon/rope/RubberRopeProjectileEntity.java",
            "v2/relic/SeraphCrimsonGlaiveItem.java",
            "v2/relic/ArchonEclipseScytheItem.java",
            "v2/relic/HydraVelvetGlaiveItem.java",
            "v2/relic/ColossusVulcanHammerItem.java",
            "v2/relic/BehemothAbyssalTridentItem.java",
            "compat/ifcompat/IndustrialForegoingCompat.java"
    );

    @Test
    void bladeParryGuardsReentrancyOrdersGuardConsumptionBeforeCounterAndRejectsNonMeleeOrBypassDamage()
            throws IOException {
        String src = readMain("item/weapon/RubberSteelBladeItem.java");
        assertTrue(src.contains("ThreadLocal<Boolean> PARRY_IN_PROGRESS"),
                "RubberSteelBladeItem must declare ThreadLocal<Boolean> PARRY_IN_PROGRESS");

        String body = extractMethodBody(src, "public static void onLivingIncomingDamage(");
        assertTrue(body.contains("PARRY_IN_PROGRESS.get()"),
                "onLivingIncomingDamage must short-circuit when PARRY_IN_PROGRESS is true");
        assertTrue(body.contains("PARRY_IN_PROGRESS.set(Boolean.TRUE)")
                        && body.contains("finally")
                        && body.contains("PARRY_IN_PROGRESS.set(Boolean.FALSE)"),
                "Perfect parry counter must wrap attacker.hurtServer in try/finally PARRY_IN_PROGRESS guard");

        // Guard stance, durability, and cooldown MUST be consumed before recursive counter hurtServer
        int stopIdx = body.indexOf("defender.stopUsingItem()");
        int hurtBreakIdx = body.indexOf("activeStack.hurtAndBreak(");
        int cooldownIdx = body.indexOf("addCooldown(");
        int counterIdx = body.indexOf("attacker.hurtServer(");
        assertTrue(stopIdx >= 0 && hurtBreakIdx >= 0 && cooldownIdx >= 0 && counterIdx >= 0,
                "Expected stopUsingItem, hurtAndBreak, addCooldown, and attacker.hurtServer in parry handler");
        assertTrue(stopIdx < counterIdx && hurtBreakIdx < counterIdx && cooldownIdx < counterIdx,
                "stopUsingItem, durability, and cooldown must execute strictly BEFORE attacker.hurtServer");

        // Non-parryable damage tags & direct melee gate
        for (String tag : List.of(
                "DamageTypeTags.BYPASSES_INVULNERABILITY",
                "DamageTypeTags.BYPASSES_SHIELD",
                "DamageTypeTags.IS_FALL",
                "DamageTypeTags.IS_FIRE",
                "DamageTypeTags.IS_DROWNING",
                "DamageTypeTags.WITCH_RESISTANT_TO",
                "DamageTypeTags.IS_PROJECTILE"
        )) {
            assertTrue(body.contains(tag), "Parry handler missing damage-type guard: " + tag);
        }
        assertTrue(body.contains("source.getDirectEntity() == attacker"),
                "Parry rebound/counter must require direct melee hit (source.getDirectEntity() == attacker)");
    }

    @Test
    void batonAndMaulFilterTargetsAndGateCrowdControlOnHurtServer() throws IOException {
        String batonSrc = readMain("item/weapon/RubberSteelBatonItem.java");
        String batonFilter = extractMethodBody(batonSrc, "private static boolean isValidShockwaveTarget(");
        assertStandardTargetSafety(batonFilter, "RubberSteelBatonItem.isValidShockwaveTarget");

        String batonShockwave = extractMethodBody(batonSrc, "private void triggerShockwave(");
        int batonHurtIdx = batonShockwave.indexOf("target.hurtServer(");
        int batonVelIdx = batonShockwave.indexOf("target.setDeltaMovement(");
        int batonSlowIdx = batonShockwave.indexOf("MobEffects.SLOWNESS");
        int batonWeakIdx = batonShockwave.indexOf("MobEffects.WEAKNESS");
        assertTrue(batonHurtIdx >= 0 && batonHurtIdx < batonVelIdx
                        && batonHurtIdx < batonSlowIdx && batonHurtIdx < batonWeakIdx,
                "RubberSteelBatonItem must gate velocity impulse and debuffs on target.hurtServer == true");
        assertTrue(batonShockwave.contains("if (!target.hurtServer("),
                "RubberSteelBatonItem must check boolean return value of target.hurtServer");

        String maulSrc = readMain("item/weapon/RubberSteelMaulItem.java");
        String maulFilter = extractMethodBody(maulSrc, "private static boolean isValidSlamTarget(");
        assertStandardTargetSafety(maulFilter, "RubberSteelMaulItem.isValidSlamTarget");

        String maulSlam = extractMethodBody(maulSrc, "private static void performElasticGroundSlam(");
        int maulHurtIdx = maulSlam.indexOf("target.hurtServer(");
        int maulBounceIdx = maulSlam.indexOf("target.setDeltaMovement(");
        assertTrue(maulHurtIdx >= 0 && maulHurtIdx < maulBounceIdx,
                "RubberSteelMaulItem must check hurtServer before applying bounce launch");
        assertTrue(maulSlam.contains("if (!damaged)"),
                "RubberSteelMaulItem must skip bounce launch when slam hurtServer returns false");
    }

    @Test
    void latexWhipClipsBlockRayFiltersTargetsAndGatesPullOnHurtServer() throws IOException {
        String whipSrc = readMain("item/weapon/LatexWhipItem.java");
        String crack = extractMethodBody(whipSrc, "private void performWhipCrack(");

        int clipIdx = crack.indexOf("level.clip(");
        int entityRayIdx = crack.indexOf("ProjectileUtil.getEntityHitResult(");
        assertTrue(clipIdx >= 0 && entityRayIdx > clipIdx,
                "LatexWhipItem must run level.clip(...) BEFORE ProjectileUtil.getEntityHitResult(...)");
        assertTrue(crack.contains("ClipContext.Block.COLLIDER") && crack.contains("ClipContext.Fluid.NONE"),
                "LatexWhipItem block-ray clip must use ClipContext.Block.COLLIDER and ClipContext.Fluid.NONE");
        assertTrue(crack.contains("if (target.hurtServer("),
                "LatexWhipItem must gate pull velocity on target.hurtServer == true");

        String whipFilter = extractMethodBody(whipSrc, "private static boolean isValidWhipTarget(");
        assertTrue(whipFilter.contains("!other.isCreative()")
                        && whipFilter.contains("canHarmPlayer(")
                        && whipFilter.contains("TamableAnimal")
                        && whipFilter.contains("isOwnedBy(")
                        && whipFilter.contains("isAlliedTo("),
                "LatexWhipItem.isValidWhipTarget must protect Creative, PvP-off, allies, and owned pets");
    }

    @Test
    void latexGooProjectileGuardsPuddlePlacementImmunityAndSplashSafety() throws IOException {
        String gooSrc = readMain("entity/LatexGooProjectileEntity.java");

        String puddle = extractMethodBody(gooSrc, "private static boolean tryPlaceTemporaryGooPuddle(");
        for (String guard : List.of(
                "level.isOutsideBuildHeight(placePos)",
                "!level.isLoaded(placePos)",
                "!level.getWorldBorder().isWithinBounds(placePos)",
                "EventHooks.canEntityGrief(level, owner)",
                "level.isOutsideBuildHeight(supportPos)",
                "!level.isLoaded(supportPos)",
                "!existing.getFluidState().isEmpty()"
        )) {
            assertTrue(puddle.contains(guard),
                    "LatexGooProjectileEntity.tryPlaceTemporaryGooPuddle missing guard: " + guard);
        }

        String onHitEntity = extractMethodBody(gooSrc, "protected void onHitEntity(");
        assertTrue(onHitEntity.contains("boolean hurt = target.hurtServer("),
                "LatexGooProjectileEntity.onHitEntity must capture hurtServer return value");
        assertTrue(onHitEntity.contains("!GooImmunityHelper.hasGooImmunity(living)"),
                "LatexGooProjectileEntity.onHitEntity must honor GooImmunityHelper.hasGooImmunity");
        assertTrue(onHitEntity.contains("if (hurt)"),
                "LatexGooProjectileEntity.onHitEntity must gate puddle placement on hurt == true");

        String splashFilter = extractMethodBody(gooSrc, "private static boolean isValidGooSplashTarget(");
        assertTrue(splashFilter.contains("candidate == owner")
                        && splashFilter.contains("candidate.isAlliedTo(owner)")
                        && splashFilter.contains("other.isCreative()")
                        && splashFilter.contains("canHarmPlayer(")
                        && splashFilter.contains("TamableAnimal")
                        && splashFilter.contains("!GooImmunityHelper.hasGooImmunity(candidate)"),
                "LatexGooProjectileEntity splash must exclude owner, allies, pets, Creative/non-PvP players, and goo-immune targets");
    }

    @Test
    void chainBolasAndRubberCageGateOnHurtServerExemptBossesAndDismountBeforeTeleport()
            throws IOException {
        String bolasSrc = readMain("v2/weapon/bolas/ChainBolasProjectileEntity.java");
        String onHitEntity = extractMethodBody(bolasSrc, "protected void onHitEntity(");
        assertTrue(onHitEntity.contains("boolean hurt = target.hurtServer(")
                        && onHitEntity.contains("if (!hurt)"),
                "ChainBolasProjectileEntity.onHitEntity must gate caging on hurtServer == true");
        assertTrue(onHitEntity.contains("Tags.EntityTypes.BOSSES"),
                "ChainBolasProjectileEntity must exempt #c:bosses from full cage lock");
        assertTrue(onHitEntity.contains("living.isPassenger()") && onHitEntity.contains("living.stopRiding()"),
                "ChainBolasProjectileEntity must dismount riding targets before caging");

        String cageSrc = readMain("v2/weapon/bolas/RubberCageEntity.java");
        String bindBody = extractMethodBody(cageSrc, "private void bindToTarget(");
        String refreshBody = extractMethodBody(cageSrc, "public void refreshTrap(");
        String tickBody = extractMethodBody(cageSrc, "public void tick()");
        assertTrue(bindBody.contains("target.stopRiding()"),
                "RubberCageEntity.bindToTarget must call stopRiding() on mounted targets");
        assertTrue(refreshBody.contains("target.stopRiding()"),
                "RubberCageEntity.refreshTrap must call stopRiding() on mounted targets");
        int dismountIdx = tickBody.indexOf("trapped.stopRiding()");
        int teleportIdx = tickBody.indexOf("trapped.teleportTo(");
        assertTrue(dismountIdx >= 0 && teleportIdx > dismountIdx,
                "RubberCageEntity.tick must call trapped.stopRiding() strictly BEFORE trapped.teleportTo(...)");
    }

    @Test
    void rubberRopeProjectileGatesOnHurtServerCleansUpOldStakesAndGuardsBounds() throws IOException {
        String ropeSrc = readMain("v2/weapon/rope/RubberRopeProjectileEntity.java");
        String onHitEntity = extractMethodBody(ropeSrc, "protected void onHitEntity(");
        assertTrue(onHitEntity.contains("boolean hurt = hit.hurtServer(")
                        && onHitEntity.contains("if (!hurt)"),
                "RubberRopeProjectileEntity.onHitEntity must gate binding and stake ring on hurtServer == true");

        String spawnRing = extractMethodBody(ropeSrc, "private void spawnStakeRing(");
        assertTrue(spawnRing.contains("getBoundTargetUuid()") && spawnRing.contains("oldStake.discard()"),
                "RubberRopeProjectileEntity.spawnStakeRing must discard existing stakes bound to the target");
        assertTrue(spawnRing.contains("getWorldBorder().isWithinBounds(") && spawnRing.contains("hasChunk("),
                "RubberRopeProjectileEntity.spawnStakeRing must guard world border and loaded chunks");

        String resolveY = extractMethodBody(ropeSrc, "private static double resolveGroundY(");
        for (String guard : List.of(
                "getWorldBorder().isWithinBounds(",
                "level.isOutsideBuildHeight(floorPos)",
                "level.isOutsideBuildHeight(abovePos)",
                "!level.isLoaded(floorPos)",
                "!level.isLoaded(abovePos)"
        )) {
            assertTrue(resolveY.contains(guard),
                    "RubberRopeProjectileEntity.resolveGroundY missing guard: " + guard);
        }
    }

    @Test
    void seraphArchonHydraAndColossusRelicsEnforceHostileFiltersLineOfSightAndHurtServerGating()
            throws IOException {
        // 1. Seraph Crimson Glaive
        String seraphSrc = readMain("v2/relic/SeraphCrimsonGlaiveItem.java");
        String seraphFilter = extractMethodBody(seraphSrc, "private static boolean isValidGaleTarget(");
        assertStandardTargetSafety(seraphFilter, "SeraphCrimsonGlaiveItem.isValidGaleTarget");
        String seraphDash = extractMethodBody(seraphSrc, "private void performSeraphicGaleDash(");
        assertTrue(seraphDash.contains("isValidGaleTarget(player, entity)")
                        && seraphDash.contains("if (victim.hurtServer("),
                "SeraphCrimsonGlaiveItem must use hostile target filter and gate ignite/KB on hurtServer == true");

        // 2. Archon Eclipse Scythe
        String archonSrc = readMain("v2/relic/ArchonEclipseScytheItem.java");
        String archonSlash = extractMethodBody(archonSrc, "private void performTwilightRiftSlash(");
        assertTrue(archonSlash.contains("!ModEffectsV2.isRubberCaged(player)")
                        && archonSlash.contains("!player.isPassenger()"),
                "ArchonEclipseScytheItem must skip shadow-step while rubber-caged or mounted");
        assertTrue(archonSlash.contains("!player.hasLineOfSight(target)"),
                "ArchonEclipseScytheItem must enforce line-of-sight on rift targets");
        assertTrue(archonSlash.contains("if (!target.hurtServer("),
                "ArchonEclipseScytheItem must gate Weakness/Darkness/pull on target.hurtServer == true");

        String archonStep = extractMethodBody(archonSrc, "private static double findSafeShadowStepDistance(");
        assertTrue(archonStep.contains("player.getBoundingBox().move(")
                        && archonStep.contains("level.noCollision(player, movedBox)"),
                "ArchonEclipseScytheItem.findSafeShadowStepDistance must test full player AABB via level.noCollision");
        String archonFilter = extractMethodBody(archonSrc, "private static boolean isValidRiftTarget(");
        assertStandardTargetSafety(archonFilter, "ArchonEclipseScytheItem.isValidRiftTarget");

        // 3. Hydra Velvet Glaive
        String hydraSrc = readMain("v2/relic/HydraVelvetGlaiveItem.java");
        String hydraLash = extractMethodBody(hydraSrc, "private void performTriTendrilLash(");
        assertTrue(hydraLash.contains("if (!target.hurtServer("),
                "HydraVelvetGlaiveItem must gate Poison/Slowness/pull on target.hurtServer == true");
        String hydraFilter = extractMethodBody(hydraSrc, "private static boolean isValidHydraTarget(");
        assertStandardTargetSafety(hydraFilter, "HydraVelvetGlaiveItem.isValidHydraTarget");

        // 4. Colossus Vulcan Hammer
        String colossusSrc = readMain("v2/relic/ColossusVulcanHammerItem.java");
        String colossusSlam = extractMethodBody(colossusSrc, "private void performSeismicMoltenSlam(");
        assertTrue(colossusSlam.contains("!player.hasLineOfSight(target)"),
                "ColossusVulcanHammerItem must enforce line-of-sight on slam targets");
        assertTrue(colossusSlam.contains("if (!target.hurtServer("),
                "ColossusVulcanHammerItem must gate ignite/Slowness/launch on target.hurtServer == true");
        assertTrue(colossusSlam.contains("isNearGroundForSlam(level, player)"),
                "ColossusVulcanHammerItem must require ground/near-ground impact before resetting fallDistance");

        String nearGround = extractMethodBody(colossusSrc, "private static boolean isNearGroundForSlam(");
        assertTrue(nearGround.contains("player.onGround()")
                        && nearGround.contains("level.isOutsideBuildHeight(probe)")
                        && nearGround.contains("!level.isLoaded(probe)"),
                "ColossusVulcanHammerItem.isNearGroundForSlam must check onGround() and bounded loaded ground probe");
        String colossusFilter = extractMethodBody(colossusSrc, "private static boolean isValidSlamTarget(");
        assertStandardTargetSafety(colossusFilter, "ColossusVulcanHammerItem.isValidSlamTarget");
    }

    @Test
    void behemothTridentRecognizesBothV2AndV1LatexFluidsWithBoundsGuards() throws IOException {
        String tridentSrc = readMain("v2/relic/BehemothAbyssalTridentItem.java");
        String fluidCheck = extractMethodBody(tridentSrc, "private static boolean isInLatexFluid(");
        assertTrue(fluidCheck.contains("level.isOutsideBuildHeight(pos)")
                        && fluidCheck.contains("!level.isLoaded(pos)"),
                "BehemothAbyssalTridentItem.isInLatexFluid must guard build height and chunk load status");
        assertTrue(fluidCheck.contains("ModFluidsV2.isAnyV2Fluid(fluid)")
                        && fluidCheck.contains("FluidRegistry.isLatexFluid(fluid)"),
                "BehemothAbyssalTridentItem.isInLatexFluid must recognize both V2 and V1/common latex fluids");
    }

    @Test
    void industrialForegoingCompatGatesOnlyIfFluidsOnIsLoadedAndAcceptsV2AndTagFluidsStandalone()
            throws IOException {
        // Pure-logic verification of the fluid gating contract
        assertTrue(IndustrialForegoingCompat.isAcceptedLatexFluid(
                "latexcraft:liquid_latex", false, false, false));
        assertTrue(IndustrialForegoingCompat.isAcceptedLatexFluid(
                "latexcraft:liquid_latex_flowing", false, false, false));
        assertTrue(IndustrialForegoingCompat.isAcceptedLatexFluid(
                "latexcraft:black_liquid_latex", true, true, false),
                "V2 black liquid latex must be accepted even when IF is absent");
        assertTrue(IndustrialForegoingCompat.isAcceptedLatexFluid(
                "latexcraft:white_liquid_latex", true, true, false),
                "V2 white liquid latex must be accepted even when IF is absent");
        assertTrue(IndustrialForegoingCompat.isAcceptedLatexFluid(
                "latexcraft:liquid_goo", true, false, false),
                "V2 liquid goo must be accepted even when IF is absent");
        assertTrue(IndustrialForegoingCompat.isAcceptedLatexFluid(
                "other_mod:latex_sap", false, true, false),
                "Non-IF #c:latex tagged fluid must be accepted even when IF is absent");

        // IF fluids MUST be gated on ifCompatEnabled
        assertFalse(IndustrialForegoingCompat.isAcceptedLatexFluid(
                "industrialforegoing:latex", false, true, false),
                "industrialforegoing:latex must be rejected when IF compat is disabled/absent");
        assertFalse(IndustrialForegoingCompat.isAcceptedLatexFluid(
                "industrialforegoing:custom_latex", false, true, false),
                "Any industrialforegoing:* fluid must be rejected when IF compat is disabled/absent");
        assertTrue(IndustrialForegoingCompat.isAcceptedLatexFluid(
                "industrialforegoing:latex", false, false, true),
                "industrialforegoing:latex must be accepted when IF compat is enabled");
        assertTrue(IndustrialForegoingCompat.isAcceptedLatexFluid(
                "industrialforegoing:custom_latex", false, true, true),
                "industrialforegoing:* #c:latex fluid must be accepted when IF compat is enabled");

        assertFalse(IndustrialForegoingCompat.isAcceptedLatexFluid(
                "minecraft:water", false, false, true));
        assertFalse(IndustrialForegoingCompat.isAcceptedLatexFluid(
                null, true, true, true));

        // Runtime method structure verification
        String ifSrc = readMain("compat/ifcompat/IndustrialForegoingCompat.java");
        String runtimeCheck = extractMethodBody(ifSrc, "public static boolean isLatexFluid(Fluid fluid)");
        assertFalse(runtimeCheck.contains("if (!isLoaded())"),
                "isLatexFluid(Fluid) must NOT short-circuit non-IF fluids on !isLoaded()");
        assertTrue(runtimeCheck.contains("MOD_ID.equals(key.getNamespace())")
                        && runtimeCheck.contains("isLoaded()"),
                "isLatexFluid(Fluid) must gate industrialforegoing:* fluids specifically on isLoaded()");
        assertTrue(runtimeCheck.contains("ModFluidsV2.isAnyV2Fluid(fluid)")
                        && runtimeCheck.contains("RuntimeIds.LATEX_FLUID_TAG"),
                "isLatexFluid(Fluid) must accept V2 fluids and non-IF #c:latex fluids unconditionally");
    }

    @Test
    void allFourteenAuditedClassesPreserveDedicatedServerIsolationAndJava25Compat() throws IOException {
        assertEquals(14, AUDITED_FILES.size(), "Audit 68 scope must cover all 14 modified classes");
        for (String rel : AUDITED_FILES) {
            String src = readMain(rel);
            assertFalse(src.contains("import net.minecraft.client."),
                    "Common class must never import net.minecraft.client.*: " + rel);

            String binaryName = "com.latexcraft." + rel.substring(0, rel.length() - 5).replace('/', '.');
            byte[] classBytes = loadClassBytesByName(binaryName);
            int major = readClassMajorVersion(classBytes);
            assertTrue(major > 0 && major <= 69,
                    binaryName + " major class version " + major + " exceeds Java 25 LTS (69)");
            assertFalse(classConstantPoolContains(classBytes, "net/minecraft/client/"),
                    "Dedicated-server bytecode violation (net/minecraft/client/ ref) in " + binaryName);
        }
    }

    // -------------------------------------------------------------------------
    // Helpers
    // -------------------------------------------------------------------------

    private static void assertStandardTargetSafety(String filterBody, String label) {
        for (String required : List.of(
                "isCreative()",
                "canHarmPlayer(",
                "TamableAnimal",
                "isOwnedBy(",
                "isAlliedTo(",
                "Enemy",
                "MobCategory.MONSTER"
        )) {
            assertTrue(filterBody.contains(required), label + " missing target safety check: " + required);
        }
    }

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

    private static String readMain(String relPath) throws IOException {
        Path file = JAVA_ROOT.resolve(relPath);
        assertTrue(Files.isRegularFile(file), "Missing audited source file: " + file);
        return Files.readString(file, StandardCharsets.UTF_8);
    }

    private static String extractMethodBody(String source, String signaturePrefix) {
        int start = source.indexOf(signaturePrefix);
        assertTrue(start >= 0, "Could not locate method signature: " + signaturePrefix);
        int braceStart = source.indexOf('{', start);
        assertTrue(braceStart >= 0, "Missing opening brace for method: " + signaturePrefix);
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
        throw new IllegalStateException("Unbalanced braces for method: " + signaturePrefix);
    }

    private static byte[] loadClassBytesByName(String binaryName) throws IOException {
        String resourcePath = binaryName.replace('.', '/') + ".class";
        try (InputStream in = Audit68WeaponsAndProjectilesTest.class.getClassLoader().getResourceAsStream(resourcePath)) {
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
}
