package com.latexcraft.v2;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonElement;
import com.latexcraft.v2.entity.cultist.ModMobCultistV2;
import com.latexcraft.v2.mob.v3.aquatic.ObsidianEelSerpentEntity;
import com.latexcraft.v2.mob.v3.aquatic.PearlescentNautilusEntity;
import com.latexcraft.v2.mob.v3.tentacle.AbyssalKrakenSpawnEntity;
import com.latexcraft.v2.mob.v8.mount.AbyssalMantaMountEntity;
import com.latexcraft.v2.mob.v8.mount.MountSummonItem;
import com.latexcraft.v2.mob.v8.mount.ObsidianVelvetSteedEntity;
import com.latexcraft.v2.mob.v8.mount.SummonedMountRegistryV8SavedData;
import com.latexcraft.v2.mob.v9.pack.AbyssalMagmaSalamanderEntity;
import com.latexcraft.v2.mob.v9.pack.ObsidianGargoyleStalkerEntity;
import com.mojang.serialization.DataResult;
import com.mojang.serialization.JsonOps;
import java.io.IOException;
import java.lang.reflect.Method;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.UUID;
import net.minecraft.server.level.ServerLevel;
import net.neoforged.neoforge.event.entity.RegisterSpawnPlacementsEvent;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone Phase-2 regression suite locking ALL entity, spawn-placement, boss-summon, and
 * rideable-mount hardening fixes from Wave {@code v1.0.68} ({@code fix68/entities-mounts-spawns}):
 * <ul>
 *   <li>P1 #1: {@code ModMobCultistV2.registerSpawnPlacements} wired in {@code LatexCraft}.</li>
 *   <li>P1 #2: Lava exclusion across {@code ObsidianEelSerpentEntity},
 *       {@code PearlescentNautilusEntity}, and {@code AbyssalKrakenSpawnEntity}.</li>
 *   <li>P1 #4: {@code SummonedMountRegistryV8SavedData} + cross-dimension recall/dismiss +
 *       {@code shouldDropLoot(ServerLevel)} loot suppression on summoned mounts.</li>
 *   <li>P1 #5: Early {@code Difficulty.PEACEFUL} guard on V9 {@code AbyssalMagmaSalamanderEntity}
 *       and {@code ObsidianGargoyleStalkerEntity} spawn rules.</li>
 *   <li>P2 #1: {@code LatexLeviathanEntity.summonAdds} WorldBorder, build-height, open-air
 *       clearance, and {@code finalizeSpawn(..., REINFORCEMENT, null)}.</li>
 *   <li>P2 #2: {@code AbyssalMantaMountEntity.isSwimmableFluid} restricted strictly to V2 fluids
 *       and {@code FluidTags.WATER} (never foreign modded fluids).</li>
 *   <li>P2 #3: {@code ownerUuid} enforcement in {@code mobInteract} on both rideable mounts.</li>
 * </ul>
 */
final class Audit68EntitiesAndMountsTest {

    private static Path javaRoot;

    @BeforeAll
    static void locateJavaRoot() {
        Path p = Path.of("").toAbsolutePath().normalize();
        while (p != null && !Files.isDirectory(p.resolve("src/main/java/com/latexcraft"))) {
            p = p.getParent();
        }
        assertNotNull(p, "Could not locate latexcraft module root");
        javaRoot = p.resolve("src/main/java/com/latexcraft");
    }

    @Test
    void cultistSpawnPlacementIsRegisteredAndWiredInLatexCraft() throws Exception {
        Method listener = ModMobCultistV2.class.getMethod(
                "registerSpawnPlacements", RegisterSpawnPlacementsEvent.class);
        assertNotNull(listener);

        String modCultistSrc = readNoBom("v2/entity/cultist/ModMobCultistV2.java");
        assertTrue(modCultistSrc.contains("SpawnPlacementTypes.ON_GROUND"),
                "ModMobCultistV2 must register ON_GROUND placement");
        assertTrue(modCultistSrc.contains("Heightmap.Types.MOTION_BLOCKING_NO_LEAVES"),
                "ModMobCultistV2 must use MOTION_BLOCKING_NO_LEAVES heightmap");
        assertTrue(modCultistSrc.contains("LatexCultistEntity::checkCultistSpawnRules"),
                "ModMobCultistV2 must wire LatexCultistEntity::checkCultistSpawnRules");
        assertTrue(modCultistSrc.contains("RegisterSpawnPlacementsEvent.Operation.REPLACE"),
                "ModMobCultistV2 must register with Operation.REPLACE");

        String entrySrc = readNoBom("LatexCraft.java");
        assertTrue(entrySrc.contains("modEventBus.addListener(ModMobCultistV2::registerSpawnPlacements)"),
                "LatexCraft must wire ModMobCultistV2::registerSpawnPlacements on modEventBus");
    }

    @Test
    void aquaticAndTentacleMobsExcludeLavaInAllSpawnFluidAndWaypointProbes() throws IOException {
        assertFalse(ObsidianEelSerpentEntity.isSwimmableFluid(null));
        assertFalse(PearlescentNautilusEntity.isSwimmableFluid(null));
        assertFalse(AbyssalKrakenSpawnEntity.isSwimmableFluid(null));

        for (String rel : List.of(
                "v2/mob/v3/aquatic/ObsidianEelSerpentEntity.java",
                "v2/mob/v3/aquatic/PearlescentNautilusEntity.java",
                "v2/mob/v3/tentacle/AbyssalKrakenSpawnEntity.java"
        )) {
            String src = readNoBom(rel);
            assertTrue(src.contains("FluidTags.LAVA"), rel + " must exclude FluidTags.LAVA");
            assertTrue(src.contains("public static boolean isSwimmableFluid(FluidState fs)"),
                    rel + " missing centralized isSwimmableFluid helper");
            assertTrue(src.contains("!fs.isEmpty() && !fs.is(FluidTags.LAVA)"),
                    rel + " isSwimmableFluid must gate !fs.isEmpty() && !fs.is(FluidTags.LAVA)");
            assertFalse(src.contains("getFluidState(pos).isEmpty()"),
                    rel + " must not bypass lava check at pos");
            assertFalse(src.contains("getFluidState(checkPos).isEmpty()"),
                    rel + " must not bypass lava check at checkPos");
            assertFalse(src.contains("getFluidState(this.blockPosition()).isEmpty()"),
                    rel + " must not bypass lava check in isInAnyFluid/isInLiquid");
            assertFalse(src.contains("getFluidState(probe).isEmpty()"),
                    rel + " must not bypass lava check in waypoint fluid probe");
        }
    }

    @Test
    void v9HostileMonstersRejectPeacefulDifficultyEarly() throws IOException {
        assertFalse(AbyssalMagmaSalamanderEntity.checkMagmaSalamanderSpawnRules(null, null, null, null, null));
        assertFalse(ObsidianGargoyleStalkerEntity.checkGargoyleSpawnRules(null, null, null, null, null));

        String salamanderSrc = readNoBom("v2/mob/v9/pack/AbyssalMagmaSalamanderEntity.java");
        String salamanderSpawn = extractMethodBody(salamanderSrc, "public static boolean checkMagmaSalamanderSpawnRules(");
        assertTrue(salamanderSpawn.contains("level.getDifficulty() == Difficulty.PEACEFUL"),
                "AbyssalMagmaSalamanderEntity spawn predicate must reject Difficulty.PEACEFUL");

        String gargoyleSrc = readNoBom("v2/mob/v9/pack/ObsidianGargoyleStalkerEntity.java");
        String gargoyleSpawn = extractMethodBody(gargoyleSrc, "public static boolean checkGargoyleSpawnRules(");
        assertTrue(gargoyleSpawn.contains("level.getDifficulty() == Difficulty.PEACEFUL"),
                "ObsidianGargoyleStalkerEntity spawn predicate must reject Difficulty.PEACEFUL");
    }

    @Test
    void latexLeviathanSummonAddsValidatesBoundsClearanceAndFinalizesSpawn() throws IOException {
        String src = readNoBom("v2/entity/boss/LatexLeviathanEntity.java");
        String summonBody = extractMethodBody(src, "private void summonAdds(ServerLevel level)");

        assertFalse(summonBody.contains("BlockPos.containing("),
                "summonAdds must reuse MutableBlockPos instead of allocating BlockPos.containing");
        assertTrue(summonBody.contains("level.isOutsideBuildHeight("),
                "summonAdds must validate build height");
        assertTrue(summonBody.contains("level.getWorldBorder().isWithinBounds("),
                "summonAdds must validate WorldBorder");
        assertTrue(summonBody.contains("level.isLoaded("),
                "summonAdds must validate loaded chunk");
        assertTrue(summonBody.contains("isSuffocating(level,"),
                "summonAdds must verify non-suffocating open air clearance");
        assertTrue(summonBody.contains("getCollisionShape(level,"),
                "summonAdds must verify empty collision shape for feet and head");
        assertTrue(summonBody.contains("mobAdd.finalizeSpawn(")
                        && summonBody.contains("EntitySpawnReason.REINFORCEMENT"),
                "summonAdds must invoke mobAdd.finalizeSpawn(..., REINFORCEMENT, null) so cultists equip glaives");
    }

    @Test
    void summonedMountRegistrySavedDataCodecAndLifecyclePreventOrphansAndDuplication() throws IOException {
        assertNotNull(SummonedMountRegistryV8SavedData.TYPE);
        assertNotNull(SummonedMountRegistryV8SavedData.TYPE.dataFixType(),
                "SavedDataType must supply non-null DataFixTypes for MC 26.4 SavedDataStorage.readTagFromDisk");

        SummonedMountRegistryV8SavedData data = new SummonedMountRegistryV8SavedData();
        UUID owner = UUID.randomUUID();
        UUID mountV1 = UUID.randomUUID();
        UUID mountV2 = UUID.randomUUID();
        UUID mantaV1 = UUID.randomUUID();

        // 1. Legacy mount load (no entry yet) adopts cleanly without discarding
        assertFalse(data.reconcileOnLoad(owner, MountSummonItem.MountKind.OBSIDIAN_VELVET_STEED, mountV1));
        assertEquals(mountV1, data.getActiveMount(owner, MountSummonItem.MountKind.OBSIDIAN_VELVET_STEED));
        assertFalse(data.isSuperseded(owner, MountSummonItem.MountKind.OBSIDIAN_VELVET_STEED, mountV1));

        // 2. Summoning a replacement mount supersedes the older unloaded mount
        data.setActiveMount(owner, MountSummonItem.MountKind.OBSIDIAN_VELVET_STEED, mountV2);
        assertTrue(data.isSuperseded(owner, MountSummonItem.MountKind.OBSIDIAN_VELVET_STEED, mountV1));
        assertTrue(data.reconcileOnLoad(owner, MountSummonItem.MountKind.OBSIDIAN_VELVET_STEED, mountV1));
        assertFalse(data.reconcileOnLoad(owner, MountSummonItem.MountKind.OBSIDIAN_VELVET_STEED, mountV2));

        // 3. Separate mount kind for same owner is tracked independently
        data.setActiveMount(owner, MountSummonItem.MountKind.ABYSSAL_MANTA_MOUNT, mantaV1);
        assertEquals(mantaV1, data.getActiveMount(owner, MountSummonItem.MountKind.ABYSSAL_MANTA_MOUNT));
        assertEquals(mountV2, data.getActiveMount(owner, MountSummonItem.MountKind.OBSIDIAN_VELVET_STEED));

        // 4. Dismissing while unloaded marks sentinel so old mount discards upon reload
        data.markDismissed(owner, MountSummonItem.MountKind.ABYSSAL_MANTA_MOUNT);
        assertNull(data.getActiveMount(owner, MountSummonItem.MountKind.ABYSSAL_MANTA_MOUNT));
        assertTrue(data.isSuperseded(owner, MountSummonItem.MountKind.ABYSSAL_MANTA_MOUNT, mantaV1));
        assertTrue(data.reconcileOnLoad(owner, MountSummonItem.MountKind.ABYSSAL_MANTA_MOUNT, mantaV1));

        // 5. Genuine Codec roundtrip preserves active mounts AND dismissed sentinels
        DataResult<JsonElement> encoded = SummonedMountRegistryV8SavedData.CODEC.encodeStart(JsonOps.INSTANCE, data);
        assertTrue(encoded.isSuccess(), "SavedData codec encode failed: " + encoded.error());
        DataResult<SummonedMountRegistryV8SavedData> decoded =
                SummonedMountRegistryV8SavedData.CODEC.parse(JsonOps.INSTANCE, encoded.getOrThrow());
        assertTrue(decoded.isSuccess(), "SavedData codec decode failed: " + decoded.error());
        SummonedMountRegistryV8SavedData roundtrip = decoded.getOrThrow();
        assertEquals(mountV2, roundtrip.getActiveMount(owner, MountSummonItem.MountKind.OBSIDIAN_VELVET_STEED));
        assertNull(roundtrip.getActiveMount(owner, MountSummonItem.MountKind.ABYSSAL_MANTA_MOUNT));
        assertTrue(roundtrip.isSuperseded(owner, MountSummonItem.MountKind.ABYSSAL_MANTA_MOUNT, mantaV1));

        // 6. MountSummonItem searches all dimensions & synchronizes SavedData
        String summonSrc = readNoBom("v2/mob/v8/mount/MountSummonItem.java");
        assertTrue(summonSrc.contains("server.getAllLevels()"),
                "MountSummonItem must search all loaded server levels on recall/dismiss");
        assertTrue(summonSrc.contains("SummonedMountRegistryV8SavedData.get(serverLevel)"),
                "MountSummonItem must consult SummonedMountRegistryV8SavedData");
        assertTrue(summonSrc.contains("registry.markDismissed("),
                "MountSummonItem dismiss must mark unloaded copies dismissed in SavedData");
        assertTrue(summonSrc.contains("registry.setActiveMount("),
                "MountSummonItem summon/recall must update active UUID in SavedData");
    }

    @Test
    void mountsSuppressSummonedLootEnforceOwnershipAndRestrictMantaSwimmableFluids() throws Exception {
        // Verify exact MC 26.4 override signature shouldDropLoot(ServerLevel) on both mounts
        Method steedDrop = ObsidianVelvetSteedEntity.class.getDeclaredMethod("shouldDropLoot", ServerLevel.class);
        Method mantaDrop = AbyssalMantaMountEntity.class.getDeclaredMethod("shouldDropLoot", ServerLevel.class);
        assertEquals(boolean.class, steedDrop.getReturnType());
        assertEquals(boolean.class, mantaDrop.getReturnType());

        for (String rel : List.of(
                "v2/mob/v8/mount/ObsidianVelvetSteedEntity.java",
                "v2/mob/v8/mount/AbyssalMantaMountEntity.java"
        )) {
            String src = readNoBom(rel);
            assertTrue(src.contains("return !this.summonedMount && super.shouldDropLoot(level);"),
                    rel + " must suppress loot drops when summonedMount == true");
            assertTrue(src.contains("public boolean isOwnedByOrUnowned("),
                    rel + " missing ownership predicate");
            String interact = extractMethodBody(src, "protected InteractionResult mobInteract(");
            assertTrue(interact.contains("!this.isOwnedByOrUnowned(player.getUUID())")
                            && interact.contains("message.latexcraft.mount.not_owner")
                            && interact.contains("return InteractionResult.FAIL;"),
                    rel + " mobInteract must enforce ownerUuid with overlay warning");
            String aiStep = extractMethodBody(src, "public void aiStep(");
            assertTrue(aiStep.contains("SummonedMountRegistryV8SavedData.get(serverLevel)")
                            && aiStep.contains("registry.reconcileOnLoad(")
                            && aiStep.contains("this.discard();"),
                    rel + " aiStep must discard orphaned/superseded summoned mounts on reload");
        }

        // Verify AbyssalMantaMountEntity.isSwimmableFluid rejects foreign modded fluids
        assertFalse(AbyssalMantaMountEntity.isSwimmableFluid(null));
        String mantaSrc = readNoBom("v2/mob/v8/mount/AbyssalMantaMountEntity.java");
        String swimBody = extractMethodBody(mantaSrc, "public static boolean isSwimmableFluid(");
        assertTrue(swimBody.contains("ModFluidsV2.isAnyV2Fluid(fs.getType()) || fs.is(FluidTags.WATER)"),
                "AbyssalMantaMountEntity.isSwimmableFluid must accept only V2 fluids or FluidTags.WATER");
        assertFalse(swimBody.contains("|| !fs.isEmpty()"),
                "AbyssalMantaMountEntity.isSwimmableFluid must not tautologically accept all non-lava fluids");

        // Dedicated-server safety check on new SavedData class
        String savedDataSrc = readNoBom("v2/mob/v8/mount/SummonedMountRegistryV8SavedData.java");
        assertFalse(savedDataSrc.contains("net.minecraft.client"),
                "SummonedMountRegistryV8SavedData must remain strictly dedicated-server safe");
    }

    private static String readNoBom(String relPath) throws IOException {
        Path path = javaRoot.resolve(relPath);
        assertTrue(Files.isRegularFile(path), "Missing Java file: " + path);
        byte[] raw = Files.readAllBytes(path);
        assertFalse(raw.length >= 3
                        && raw[0] == (byte) 0xEF
                        && raw[1] == (byte) 0xBB
                        && raw[2] == (byte) 0xBF,
                "UTF-8 BOM detected in " + path);
        return new String(raw, StandardCharsets.UTF_8);
    }

    private static String extractMethodBody(String source, String signaturePrefix) {
        int start = source.indexOf(signaturePrefix);
        assertTrue(start >= 0, "Could not locate method signature: " + signaturePrefix);
        int braceStart = source.indexOf('{', start);
        assertTrue(braceStart >= 0, "Missing opening brace for " + signaturePrefix);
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
        throw new AssertionError("Unclosed method brace for " + signaturePrefix);
    }
}
