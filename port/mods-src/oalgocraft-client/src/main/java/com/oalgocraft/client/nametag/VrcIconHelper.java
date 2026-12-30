package com.oalgocraft.client.nametag;

import com.oalgocraft.client.OalgoCraftClient;
import com.oalgocraft.client.util.PotatoMode;
import de.maxhenkel.voicechat.voice.client.ClientManager;
import de.maxhenkel.voicechat.voice.client.ClientPlayerStateManager;
import de.maxhenkel.voicechat.voice.client.ClientVoicechat;
import de.maxhenkel.voicechat.voice.client.MicThread;
import net.minecraft.data.AtlasIds;
import net.minecraft.network.chat.Component;
import net.minecraft.network.chat.contents.objects.AtlasSprite;
import net.minecraft.resources.Identifier;
import net.minecraft.util.FormattedCharSequence;

public final class VrcIconHelper {
    private static final int FRAME_COUNT = 8;
    private static final long FRAME_MS = 90L;
    private static final int THEME_COUNT = UiTheme.values().length;

    private static final Identifier[] PLATE_LEFT = new Identifier[THEME_COUNT];
    private static final Identifier[] PLATE_MID = new Identifier[THEME_COUNT];
    private static final Identifier[] PLATE_RIGHT = new Identifier[THEME_COUNT];
    private static final Identifier[][] TALK_FRAMES = new Identifier[THEME_COUNT][FRAME_COUNT];

    private static final FormattedCharSequence[] PLATE_LEFT_SEQ = new FormattedCharSequence[THEME_COUNT];
    private static final FormattedCharSequence[] PLATE_MID_SEQ = new FormattedCharSequence[THEME_COUNT];
    private static final FormattedCharSequence[] PLATE_RIGHT_SEQ = new FormattedCharSequence[THEME_COUNT];

    private static final Identifier[] WHISPER_FRAMES = new Identifier[FRAME_COUNT];
    private static final Identifier MIC_OFF = id("vrc/voice_mic_off");
    private static final Identifier SPK_OFF = id("vrc/voice_spk_off");
    private static final Identifier DISCONNECTED = id("vrc/voice_disconnected");
    private static final Identifier GROUP = id("vrc/voice_group");
    private static volatile boolean voiceChatUnavailable;

    static {
        for (UiTheme theme : UiTheme.values()) {
            int idx = theme.ordinal();
            PLATE_LEFT[idx] = id("vrc/plate_" + theme.key + "_left");
            PLATE_MID[idx] = id("vrc/plate_" + theme.key + "_mid");
            PLATE_RIGHT[idx] = id("vrc/plate_" + theme.key + "_right");
            for (int f = 0; f < FRAME_COUNT; f++) {
                TALK_FRAMES[idx][f] = id("vrc/voice_" + theme.key + "_talk_" + f);
            }
        }
        for (int f = 0; f < FRAME_COUNT; f++) {
            WHISPER_FRAMES[f] = id("vrc/voice_whisper_" + f);
        }
    }

    private VrcIconHelper() {}

    private static Identifier id(String path) {
        return Identifier.fromNamespaceAndPath(OalgoCraftClient.MOD_ID, path);
    }

    private static int currentFrame() {
        return PotatoMode.isEnabled() ? 0 : (((int) (System.currentTimeMillis() / FRAME_MS)) & (FRAME_COUNT - 1));
    }

    public static Identifier plateLeftId(UiTheme theme) { return PLATE_LEFT[theme.ordinal()]; }
    public static Identifier plateMidId(UiTheme theme) { return PLATE_MID[theme.ordinal()]; }
    public static Identifier plateRightId(UiTheme theme) { return PLATE_RIGHT[theme.ordinal()]; }

    public static FormattedCharSequence plateLeftSeq(UiTheme theme) {
        int idx = theme.ordinal();
        FormattedCharSequence s = PLATE_LEFT_SEQ[idx];
        if (s == null) {
            s = Component.object(new AtlasSprite(AtlasIds.GUI, PLATE_LEFT[idx])).getVisualOrderText();
            PLATE_LEFT_SEQ[idx] = s;
        }
        return s;
    }

    public static FormattedCharSequence plateMidSeq(UiTheme theme) {
        int idx = theme.ordinal();
        FormattedCharSequence s = PLATE_MID_SEQ[idx];
        if (s == null) {
            s = Component.object(new AtlasSprite(AtlasIds.GUI, PLATE_MID[idx])).getVisualOrderText();
            PLATE_MID_SEQ[idx] = s;
        }
        return s;
    }

    public static FormattedCharSequence plateRightSeq(UiTheme theme) {
        int idx = theme.ordinal();
        FormattedCharSequence s = PLATE_RIGHT_SEQ[idx];
        if (s == null) {
            s = Component.object(new AtlasSprite(AtlasIds.GUI, PLATE_RIGHT[idx])).getVisualOrderText();
            PLATE_RIGHT_SEQ[idx] = s;
        }
        return s;
    }

    public static Identifier currentTalkSprite() {
        return TALK_FRAMES[NameTagTweakConfig.snapshot().uiTheme().ordinal()][currentFrame()];
    }

    public static Identifier currentSelfVoiceSprite(boolean animateWhenIdle) {
        int frame = currentFrame();
        int themeIdx = NameTagTweakConfig.snapshot().uiTheme().ordinal();
        if (!voiceChatUnavailable) {
            try {
                ClientPlayerStateManager state = ClientManager.getPlayerStateManager();
                ClientVoicechat client = ClientManager.getClient();
                if (state != null) {
                    if (state.isDisconnected()) return DISCONNECTED;
                    if (state.isDisabled()) return SPK_OFF;
                    if (state.isMuted()) return MIC_OFF;
                }
                if (client != null) {
                    MicThread mic = client.getMicThread();
                    if (mic != null) {
                        if (mic.isWhispering()) return WHISPER_FRAMES[frame];
                        if (mic.isTalking()) return TALK_FRAMES[themeIdx][frame];
                    }
                }
            } catch (LinkageError e) {
                voiceChatUnavailable = true;
            } catch (Throwable ignored) {}
        }
        return animateWhenIdle ? TALK_FRAMES[themeIdx][frame] : TALK_FRAMES[themeIdx][0];
    }

    public static Identifier remapVoiceIcon(Identifier original) {
        NameTagTweakConfig.ConfigSnapshot cfg = NameTagTweakConfig.snapshot();
        if (!cfg.vrcVoiceIcon() || original == null || !"voicechat".equals(original.getNamespace())) {
            return original;
        }
        int frame = currentFrame();
        int themeIdx = cfg.uiTheme().ordinal();
        return switch (original.getPath()) {
            case "icons/speaker", "icons/microphone" -> TALK_FRAMES[themeIdx][frame];
            case "icons/speaker_whisper", "icons/microphone_whisper" -> WHISPER_FRAMES[frame];
            case "icons/microphone_off" -> MIC_OFF;
            case "icons/speaker_off" -> SPK_OFF;
            case "icons/disconnected" -> DISCONNECTED;
            case "icons/group" -> GROUP;
            default -> original;
        };
    }
}
