package com.oalgocraft.mind.companion.client;

import com.google.gson.JsonObject;
import com.mojang.blaze3d.platform.InputConstants;
import net.minecraft.client.KeyMapping;
import net.minecraft.client.Minecraft;
import net.minecraft.resources.Identifier;
import net.neoforged.neoforge.client.event.RegisterKeyMappingsEvent;
import net.neoforged.neoforge.client.settings.KeyConflictContext;

/**
 * Client-only keybindings for OalgoMind AI Companions.
 * <p>
 * Default keys deliberately avoid modpack conflicts:
 * {@code H} opens the Companion Hub and {@code F9} acts as fallback Push-to-Talk STT trigger.
 * Never binds {@code V} (Simple Voice Chat), {@code J} (Nourished), {@code K} (Skills), or
 * {@code F8} (Bliss shader toggle).
 */
public final class CompanionKeybinds {
    public static final KeyMapping.Category CATEGORY = new KeyMapping.Category(
            Identifier.fromNamespaceAndPath("oalgomind", "companions")
    );

    public static final KeyMapping KEY_OPEN_HUB = new KeyMapping(
            "key.oalgomind.companion_hub",
            KeyConflictContext.IN_GAME,
            InputConstants.Type.KEYBOARD,
            InputConstants.KEY_H,
            CATEGORY
    );

    public static final KeyMapping KEY_VOICE_PTT = new KeyMapping(
            "key.oalgomind.voice_ptt",
            KeyConflictContext.IN_GAME,
            InputConstants.Type.KEYBOARD,
            InputConstants.KEY_F9,
            CATEGORY
    );

    private static boolean pttWasDown = false;

    private CompanionKeybinds() {
    }

    public static void register(RegisterKeyMappingsEvent event) {
        event.registerCategory(CATEGORY);
        event.register(KEY_OPEN_HUB);
        event.register(KEY_VOICE_PTT);
    }

    public static void onClientTick(Minecraft mc) {
        if (mc == null) {
            return;
        }
        while (KEY_OPEN_HUB.consumeClick()) {
            if (mc.player != null && mc.gui != null && mc.gui.screen() == null) {
                CompanionClientBridge.requestRosterRefresh();
                mc.gui.setScreen(new CompanionHubScreen());
            }
        }

        boolean inGame = mc.player != null && mc.level != null;
        boolean pttDown = inGame && KEY_VOICE_PTT.isDown();
        if (pttDown != pttWasDown) {
            pttWasDown = pttDown;
            CompanionClientBridge.setPttActive(pttDown);
            JsonObject payload = new JsonObject();
            payload.addProperty("state", pttDown ? "start" : "stop");
            payload.addProperty("active", pttDown);
            payload.addProperty("key", KEY_VOICE_PTT.getTranslatedKeyMessage().getString());
            payload.addProperty("playerName", mc.player != null ? mc.player.getName().getString() : "");
            payload.addProperty("timestampMs", System.currentTimeMillis());
            CompanionClientBridge.publishLocalEvent("companion.voice_ptt", payload);
        }
    }

    public static void resetState() {
        if (pttWasDown) {
            pttWasDown = false;
            CompanionClientBridge.setPttActive(false);
        }
    }
}
