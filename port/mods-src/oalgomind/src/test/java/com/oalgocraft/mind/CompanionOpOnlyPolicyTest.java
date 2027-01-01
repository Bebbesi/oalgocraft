package com.oalgocraft.mind;

import com.google.gson.JsonObject;
import com.oalgocraft.mind.companion.ai.CompanionChatRouter;
import com.oalgocraft.mind.companion.bridge.CompanionRpcHandler;
import com.oalgocraft.mind.companion.bridge.CompanionRpcHandler.PermissionDecision;
import com.oalgocraft.mind.companion.entity.CompanionManager;
import com.oalgocraft.mind.core.OalgoMindConfig;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.UUID;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

/**
 * Pure-Java unit tests verifying strict server OP-only policy defaults, overrides, and gates
 * across OalgoMind configuration, manager helpers, RPC permission checks, and command safety.
 */
class CompanionOpOnlyPolicyTest {
    private String savedOpOnlyProp;
    private boolean savedManagerOpOnly;

    @BeforeEach
    void setUp() {
        savedOpOnlyProp = System.getProperty(OalgoMindConfig.PROP_COMPANION_OP_ONLY);
        savedManagerOpOnly = CompanionManager.isOpOnly();
    }

    @AfterEach
    void tearDown() {
        if (savedOpOnlyProp == null) {
            System.clearProperty(OalgoMindConfig.PROP_COMPANION_OP_ONLY);
        } else {
            System.setProperty(OalgoMindConfig.PROP_COMPANION_OP_ONLY, savedOpOnlyProp);
        }
        CompanionManager.setOpOnly(savedManagerOpOnly);
    }

    @Test
    void configDefaultsToOpOnlyTrueAndSupportsOverride() {
        System.clearProperty(OalgoMindConfig.PROP_COMPANION_OP_ONLY);
        Assertions.assertTrue(OalgoMindConfig.DEFAULT_COMPANION_OP_ONLY);
        Assertions.assertEquals("oalgomind.opOnly", OalgoMindConfig.PROP_COMPANION_OP_ONLY);

        OalgoMindConfig def = OalgoMindConfig.defaults();
        Assertions.assertTrue(def.companionOpOnly());
        Assertions.assertTrue(def.toJson().get("companionOpOnly").getAsBoolean());
        Assertions.assertTrue(def.toString().contains("companionOpOnly=true"));

        OalgoMindConfig builtFalse = OalgoMindConfig.builder().companionOpOnly(false).build();
        Assertions.assertFalse(builtFalse.companionOpOnly());
        Assertions.assertFalse(builtFalse.toJson().get("companionOpOnly").getAsBoolean());

        System.setProperty(OalgoMindConfig.PROP_COMPANION_OP_ONLY, "false");
        Assertions.assertFalse(OalgoMindConfig.loadFromSystemProperties().companionOpOnly());

        System.setProperty(OalgoMindConfig.PROP_COMPANION_OP_ONLY, "0");
        Assertions.assertFalse(OalgoMindConfig.loadFromSystemProperties().companionOpOnly());

        System.setProperty(OalgoMindConfig.PROP_COMPANION_OP_ONLY, "true");
        Assertions.assertTrue(OalgoMindConfig.loadFromSystemProperties().companionOpOnly());

        System.setProperty(OalgoMindConfig.PROP_COMPANION_OP_ONLY, "not_a_bool");
        Assertions.assertTrue(OalgoMindConfig.loadFromSystemProperties().companionOpOnly());
    }

    @Test
    void managerCanListenToTruthTableAndDefaultState() {
        Assertions.assertTrue(CompanionManager.isOpOnly());

        // Singleplayer always allowed regardless of OP or opOnlyMode.
        Assertions.assertTrue(CompanionManager.canListenTo(true, false, true));
        Assertions.assertTrue(CompanionManager.canListenTo(true, false, false));
        Assertions.assertTrue(CompanionManager.canListenTo(true, true, true));
        Assertions.assertTrue(CompanionManager.canListenTo(true, true, false));

        // Dedicated/multiplayer server: opOnly=true allows ONLY OPs.
        Assertions.assertFalse(CompanionManager.canListenTo(false, false, true));
        Assertions.assertTrue(CompanionManager.canListenTo(false, true, true));

        // Dedicated/multiplayer server: opOnly=false allows both OPs and non-OPs.
        Assertions.assertTrue(CompanionManager.canListenTo(false, false, false));
        Assertions.assertTrue(CompanionManager.canListenTo(false, true, false));

        CompanionManager.setOpOnly(false);
        Assertions.assertFalse(CompanionManager.isOpOnly());
        CompanionManager.setOpOnly(true);
        Assertions.assertTrue(CompanionManager.isOpOnly());

        // Console/null player always authorized for AI; null companion never controllable.
        Assertions.assertTrue(CompanionManager.isAuthorizedForAi(null));
        Assertions.assertFalse(CompanionManager.canControl(null, null));
    }

    @Test
    void rpcCheckPermissionEnforcesOpOnlyAndPreservesLegacySixArgOverload() {
        UUID owner = UUID.randomUUID();
        UUID stranger = UUID.randomUUID();

        // opOnly=true denies non-OPs even for read-only actions or owned companions.
        PermissionDecision readDenied =
                CompanionRpcHandler.checkPermission(false, false, owner, owner, false, false, true);
        Assertions.assertFalse(readDenied.allowed());
        Assertions.assertEquals("OP_REQUIRED", readDenied.code());

        PermissionDecision ownerMutDenied =
                CompanionRpcHandler.checkPermission(false, false, owner, owner, false, true, true);
        Assertions.assertFalse(ownerMutDenied.allowed());
        Assertions.assertEquals("OP_REQUIRED", ownerMutDenied.code());

        PermissionDecision strangerDenied =
                CompanionRpcHandler.checkPermission(false, false, stranger, owner, false, false, true);
        Assertions.assertFalse(strangerDenied.allowed());
        Assertions.assertEquals("OP_REQUIRED", strangerDenied.code());

        // Singleplayer and OP bypass opOnly=true.
        Assertions.assertTrue(
                CompanionRpcHandler.checkPermission(true, false, stranger, owner, true, true, true).allowed());
        Assertions.assertTrue(
                CompanionRpcHandler.checkPermission(false, true, stranger, owner, true, true, true).allowed());

        // opOnly=false restores normal owner/OP semantics.
        Assertions.assertTrue(
                CompanionRpcHandler.checkPermission(false, false, owner, owner, false, true, false).allowed());
        Assertions.assertTrue(
                CompanionRpcHandler.checkPermission(false, false, stranger, owner, false, false, false).allowed());
        Assertions.assertEquals("NOT_OWNER",
                CompanionRpcHandler.checkPermission(false, false, stranger, owner, false, true, false).code());

        // Legacy 6-arg overload behaves identically to opOnlyMode=false.
        Assertions.assertTrue(
                CompanionRpcHandler.checkPermission(false, false, owner, owner, false, true).allowed());
        Assertions.assertTrue(
                CompanionRpcHandler.checkPermission(false, false, stranger, owner, false, false).allowed());
        Assertions.assertEquals("NOT_OWNER",
                CompanionRpcHandler.checkPermission(false, false, stranger, owner, false, true).code());
    }

    @Test
    void chatOrderNullGuardRemainsSafeAndCommandsUseZeroRawRequiresLambdas() throws Exception {
        JsonObject err = CompanionChatRouter.handleOrder(null, null, "follow");
        Assertions.assertFalse(err.get("ok").getAsBoolean());

        Path cmdSrc = Path.of(
                "src", "main", "java", "com", "oalgocraft", "mind", "companion", "command", "CompanionCommands.java");
        if (Files.isRegularFile(cmdSrc)) {
            String src = Files.readString(cmdSrc, StandardCharsets.UTF_8);
            Assertions.assertFalse(src.contains(".requires("),
                    "CompanionCommands must not use raw Brigadier .requires(...) lambdas (MC 26.4 SuggestionBox rule)");
            Assertions.assertTrue(src.contains("requireAuthorized("));
        }

        // Verify all key gating classes expose clean hook calls without errors.
        Path netSrc = Path.of(
                "src", "main", "java", "com", "oalgocraft", "mind", "companion", "net", "CompanionNetworking.java");
        Path voiceSrc = Path.of(
                "src", "main", "java", "com", "oalgocraft", "mind", "companion", "voice", "OalgoMindVoicechatPlugin.java");
        Path entSrc = Path.of(
                "src", "main", "java", "com", "oalgocraft", "mind", "companion", "entity", "OalgoCompanionEntity.java");
        Path chatSrc = Path.of(
                "src", "main", "java", "com", "oalgocraft", "mind", "companion", "ai", "CompanionChatRouter.java");
        Path modSrc = Path.of("src", "main", "java", "com", "oalgocraft", "mind", "OalgoMindMod.java");
        if (Files.isRegularFile(netSrc)) {
            Assertions.assertTrue(Files.readString(netSrc, StandardCharsets.UTF_8).contains("isAuthorizedForAi"));
            Assertions.assertTrue(Files.readString(voiceSrc, StandardCharsets.UTF_8).contains("isAuthorizedForAi"));
            Assertions.assertTrue(Files.readString(entSrc, StandardCharsets.UTF_8).contains("isAuthorizedForAi"));
            Assertions.assertTrue(Files.readString(chatSrc, StandardCharsets.UTF_8).contains("isAuthorizedForAi"));
            Assertions.assertTrue(Files.readString(modSrc, StandardCharsets.UTF_8).contains("CompanionManager.setOpOnly"));
        }
    }

    @Test
    void companionDropIsRegisteredMutatingAndOpOnlyGated() {
        Assertions.assertTrue(CompanionRpcHandler.ALL_METHODS.contains("companion.drop"),
                "companion.drop must be registered in ALL_METHODS");
        Assertions.assertTrue(CompanionRpcHandler.isMutating("companion.drop"),
                "companion.drop must be classified as mutating");
        UUID owner = UUID.randomUUID();
        var denied = CompanionRpcHandler.checkPermission(
                false, false, owner, owner, false, CompanionRpcHandler.isMutating("companion.drop"), true);
        Assertions.assertFalse(denied.allowed());
        Assertions.assertEquals("OP_REQUIRED", denied.code());
        var allowed = CompanionRpcHandler.checkPermission(
                false, true, owner, owner, false, CompanionRpcHandler.isMutating("companion.drop"), true);
        Assertions.assertTrue(allowed.allowed());
    }
}
