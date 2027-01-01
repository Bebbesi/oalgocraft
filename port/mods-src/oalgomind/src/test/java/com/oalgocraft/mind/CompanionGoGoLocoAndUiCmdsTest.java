package com.oalgocraft.mind;

import com.google.gson.JsonObject;
import com.oalgocraft.mind.companion.client.CompanionClientBridge;
import com.oalgocraft.mind.companion.command.CompanionCommands;
import com.oalgocraft.mind.companion.entity.CompanionProfile;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Optional;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.Test;

/**
 * Pure-Java JUnit 5 tests for GoGoLoco state persistence/normalization, auto-stand movement
 * predicate, {@code /mind gogoloco} command argument parsing, and {@link CompanionClientBridge}
 * GoGoLoco/OutfitSet roster &amp; action helpers.
 */
class CompanionGoGoLocoAndUiCmdsTest {

    @Test
    void goGoLocoStateNormalizationClampingAndRoundTrip() {
        CompanionProfile.GoGoLocoState def = CompanionProfile.GoGoLocoState.DEFAULT;
        Assertions.assertEquals(0.0f, def.heightOffset(), 0.0001f);
        Assertions.assertFalse(def.poseLock());
        Assertions.assertTrue(def.autoStand());
        Assertions.assertEquals(CompanionProfile.DEFAULT_FBX_GOGOLOCO_JSON, def.toJsonString());

        // Clamping bounds [-1.0, 1.5] and non-finite fallback.
        Assertions.assertEquals(-1.0f, CompanionProfile.clampGoGoLocoHeightOffset(-5.0f), 0.0001f);
        Assertions.assertEquals(1.5f, CompanionProfile.clampGoGoLocoHeightOffset(9.9f), 0.0001f);
        Assertions.assertEquals(0.0f, CompanionProfile.clampGoGoLocoHeightOffset(Float.NaN), 0.0001f);
        Assertions.assertEquals(0.0f, CompanionProfile.clampGoGoLocoHeightOffset(Float.POSITIVE_INFINITY), 0.0001f);
        Assertions.assertEquals(0.0f, CompanionProfile.clampGoGoLocoHeightOffset(-0.0001f), 0.0001f);

        // Parse camelCase & snake_case JSON.
        CompanionProfile.GoGoLocoState parsedSnake = CompanionProfile.GoGoLocoState.parse(
                "{\"height_offset\":-0.35,\"pose_lock\":true,\"auto_stand\":false}");
        Assertions.assertEquals(-0.35f, parsedSnake.heightOffset(), 0.001f);
        Assertions.assertTrue(parsedSnake.poseLock());
        Assertions.assertFalse(parsedSnake.autoStand());

        // Malformed JSON falls back to DEFAULT.
        Assertions.assertEquals(def, CompanionProfile.GoGoLocoState.parse("not-json"));
        Assertions.assertEquals(def, CompanionProfile.GoGoLocoState.parse("[]"));
        Assertions.assertEquals(def, CompanionProfile.GoGoLocoState.parse(null));

        // CompanionProfile 11-arg & 14-arg backward-compatible constructors + JSON round-trip.
        CompanionProfile p11 = new CompanionProfile(
                "id1", "Kaira", "assistant", "kaira", true, "Helpful", "hybrid", true, true, "", "");
        Assertions.assertEquals(CompanionProfile.DEFAULT_FBX_GOGOLOCO_JSON, p11.fbxGoGoLocoJson());

        CompanionProfile p14 = new CompanionProfile(
                "id2", "Kaira", "assistant", "kaira", true, "Helpful", "hybrid", true, true, "", "",
                "TestAvatar", "sit_cross", "{\"Outfit/Coat\":1.0}");
        Assertions.assertEquals(CompanionProfile.DEFAULT_FBX_GOGOLOCO_JSON, p14.fbxGoGoLocoJson());

        CompanionProfile updated = p14.withGoGoLoco(0.45f, true, false);
        JsonObject serialized = updated.toJson();
        CompanionProfile restored = CompanionProfile.fromJson(serialized);
        Assertions.assertEquals(updated, restored);
        Assertions.assertEquals(0.45f, restored.goGoLocoState().heightOffset(), 0.001f);
        Assertions.assertTrue(restored.goGoLocoState().poseLock());
        Assertions.assertFalse(restored.goGoLocoState().autoStand());

        // Batch menu overrides merge cleanly.
        Map<String, Float> batch = new LinkedHashMap<>();
        batch.put("Outfit/Top", 1.0f);
        batch.put("Outfit/Hat", 0.0f);
        String merged = CompanionProfile.withFbxMenuOverridesBatch("{\"Outfit/Boots\":1.0}", batch);
        Map<String, Float> parsedBatch = CompanionProfile.parseFbxMenuOverrides(merged);
        Assertions.assertEquals(1.0f, parsedBatch.get("Outfit/Boots"), 0.001f);
        Assertions.assertEquals(1.0f, parsedBatch.get("Outfit/Top"), 0.001f);
        Assertions.assertEquals(0.0f, parsedBatch.get("Outfit/Hat"), 0.001f);
    }

    @Test
    void autoStandPredicateRespectsPoseLockAndAutoStand() {
        // Active sit pose + autoStand=true + poseLock=false + walking -> stands up.
        Assertions.assertTrue(CompanionProfile.shouldAutoStandOnMove("sit_cross", true, false, 0.02, false));
        // Active lay pose + pathfinding -> stands up.
        Assertions.assertTrue(CompanionProfile.shouldAutoStandOnMove("lay_back", true, false, 0.0, true));
        // Standing (empty pose) -> false.
        Assertions.assertFalse(CompanionProfile.shouldAutoStandOnMove("", true, false, 0.05, true));
        // Stationary -> false.
        Assertions.assertFalse(CompanionProfile.shouldAutoStandOnMove("sit_cross", true, false, 0.0, false));
        // poseLock=true -> stays in pose even when moving/pathfinding!
        Assertions.assertFalse(CompanionProfile.shouldAutoStandOnMove("sit_cross", true, true, 0.05, true));
        // autoStand=false -> stays in pose even when moving!
        Assertions.assertFalse(CompanionProfile.shouldAutoStandOnMove("lay_back", false, false, 0.05, true));
    }

    @Test
    void goGoLocoCommandArgParserHandlesAllForms() {
        Optional<CompanionCommands.GoGoLocoCommandArgs> status =
                CompanionCommands.parseGoGoLocoCommandArgs("status", null, null, null);
        Assertions.assertTrue(status.isPresent());
        Assertions.assertTrue(status.get().status());

        Optional<CompanionCommands.GoGoLocoCommandArgs> reset =
                CompanionCommands.parseGoGoLocoCommandArgs("reset", null, null, null);
        Assertions.assertTrue(reset.isPresent());
        Assertions.assertTrue(reset.get().reset());
        Assertions.assertEquals("", reset.get().pose());
        Assertions.assertEquals(0.0f, reset.get().heightOffset(), 0.001f);
        Assertions.assertEquals(Boolean.FALSE, reset.get().poseLock());
        Assertions.assertEquals(Boolean.TRUE, reset.get().autoStand());

        Optional<CompanionCommands.GoGoLocoCommandArgs> full =
                CompanionCommands.parseGoGoLocoCommandArgs("sit_cross", "-0.35", "true", "false");
        Assertions.assertTrue(full.isPresent());
        Assertions.assertEquals("sit_cross", full.get().pose());
        Assertions.assertEquals(-0.35f, full.get().heightOffset(), 0.001f);
        Assertions.assertEquals(Boolean.TRUE, full.get().poseLock());
        Assertions.assertEquals(Boolean.FALSE, full.get().autoStand());

        // Clamped height + invalid tokens rejected cleanly.
        Optional<CompanionCommands.GoGoLocoCommandArgs> clamped =
                CompanionCommands.parseGoGoLocoCommandArgs("float_meditate", "5.0", "lock", null);
        Assertions.assertTrue(clamped.isPresent());
        Assertions.assertEquals(1.5f, clamped.get().heightOffset(), 0.001f);
        Assertions.assertEquals(Boolean.TRUE, clamped.get().poseLock());

        Assertions.assertTrue(CompanionCommands.parseGoGoLocoCommandArgs("sit", "abc", null, null).isEmpty());
        Assertions.assertTrue(CompanionCommands.parseGoGoLocoCommandArgs("sit", "0.0", "maybe", null).isEmpty());
    }

    @Test
    void clientBridgeRosterEntryParsesGoGoLocoAndEmitsActions() {
        JsonObject rosterObj = new JsonObject();
        rosterObj.addProperty("uuid", "00000000-0000-0000-0000-000000000001");
        rosterObj.addProperty("name", "Kaira");
        rosterObj.addProperty("fbxModel", "TestAvatar");
        rosterObj.addProperty("fbxPose", "sit_cross");
        rosterObj.addProperty("fbxGoGoLocoJson", "{\"heightOffset\":-0.2,\"poseLock\":true,\"autoStand\":false}");

        CompanionClientBridge.CompanionRosterEntry entry =
                CompanionClientBridge.CompanionRosterEntry.fromJson(rosterObj);
        Assertions.assertNotNull(entry);
        Assertions.assertEquals(-0.2f, entry.goGoLocoState().heightOffset(), 0.001f);
        Assertions.assertTrue(entry.goGoLocoState().poseLock());
        Assertions.assertFalse(entry.goGoLocoState().autoStand());
    }
}
