package com.oalgocraft.core.client;

import java.lang.reflect.Field;
import java.lang.reflect.Method;

/**
 * Reflection-cached gating helper for VoiceSpells ({@code incantation}) lazy Vosk model loading.
 *
 * <p>VoiceSpells normally preloads {@code vosk-model-small-en-us-0.15} eagerly during
 * {@code FMLClientSetupEvent} and immediately starts mic capture + Vosk loading on world join even
 * when {@code gatingMode} is {@code HOLD_ITEM}, {@code HOLD_KEY}, or {@code HOLD_KEY_AND_ITEM} and
 * the player is neither holding a spell focus nor pressing push-to-talk (~508 MB native private
 * commit + ~125 MB RSS + ~152k Java Strings + ~0.7 s boot).
 *
 * <p>With eager preload skipped and {@code VoiceController.captureAllowedNow()} gated here,
 * VoiceSpells loads Vosk transparently on first actual voice-casting use (holding a spell focus,
 * pressing push-to-talk, switching to {@code ALWAYS_ON}, or opening a VoiceSpells diagnostic screen).
 * Any reflection mismatch fails open ({@code true}) so mod updates never break voice casting.
 */
public final class VoiceSpellsLazyGate {
    private static volatile boolean initialized;
    private static volatile boolean reflectionOk;
    private static Field diagnosticOverrideField;
    private static Field sessionField;
    private static Field holdingFocusField;
    private static Field gatingModeField;
    private static Method pushToTalkDownMethod;

    private VoiceSpellsLazyGate() {
    }

    public static boolean shouldAllowCaptureNow() {
        if (!ensureReflection()) {
            return true;
        }
        try {
            boolean diagnosticOverride = diagnosticOverrideField.getBoolean(null);
            boolean sessionLoaded = sessionField.get(null) != null;
            Object gatingMode = gatingModeField.get(null);
            String modeName = gatingMode instanceof Enum<?> e ? e.name() : null;
            boolean holdingFocus = holdingFocusField.getBoolean(null);
            boolean pushToTalkDown = Boolean.TRUE.equals(pushToTalkDownMethod.invoke(null));
            return shouldAllowCapture(diagnosticOverride, sessionLoaded, modeName, holdingFocus, pushToTalkDown);
        } catch (Throwable ignored) {
            return true;
        }
    }

    static boolean shouldAllowCapture(
            boolean diagnosticOverride,
            boolean sessionLoaded,
            String gatingModeName,
            boolean holdingFocus,
            boolean pushToTalkDown
    ) {
        if (diagnosticOverride) {
            return true;
        }
        if (gatingModeName == null || "ALWAYS_ON".equals(gatingModeName)) {
            return true;
        }
        return switch (gatingModeName) {
            case "HOLD_ITEM", "HOLD_KEY_AND_ITEM" -> holdingFocus;
            case "HOLD_KEY" -> sessionLoaded || pushToTalkDown;
            default -> true;
        };
    }

    private static boolean ensureReflection() {
        if (initialized) {
            return reflectionOk;
        }
        synchronized (VoiceSpellsLazyGate.class) {
            if (initialized) {
                return reflectionOk;
            }
            try {
                Class<?> controllerCls = Class.forName("com.niko.voicespells.client.VoiceController");
                Class<?> configCls = Class.forName("com.niko.voicespells.VoiceSpellsConfig");
                Class<?> clientEventsCls = Class.forName("com.niko.voicespells.client.ClientEvents");

                Field diag = controllerCls.getDeclaredField("diagnosticCaptureOverride");
                diag.setAccessible(true);
                Field sess = controllerCls.getDeclaredField("session");
                sess.setAccessible(true);
                Field focus = controllerCls.getDeclaredField("holdingFocus");
                focus.setAccessible(true);
                Field mode = configCls.getDeclaredField("cGatingMode");
                mode.setAccessible(true);
                Method ptt = clientEventsCls.getMethod("isPushToTalkDown");

                diagnosticOverrideField = diag;
                sessionField = sess;
                holdingFocusField = focus;
                gatingModeField = mode;
                pushToTalkDownMethod = ptt;
                reflectionOk = true;
            } catch (Throwable ignored) {
                reflectionOk = false;
            } finally {
                initialized = true;
            }
            return reflectionOk;
        }
    }
}
