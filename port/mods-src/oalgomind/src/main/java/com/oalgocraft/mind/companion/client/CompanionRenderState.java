package com.oalgocraft.mind.companion.client;

import net.minecraft.client.renderer.entity.state.AvatarRenderState;

/**
 * Render state for {@code OalgoCompanionEntity}.
 * <p>
 * Extends {@link AvatarRenderState} (required by MC 26.4's {@code PlayerModel}, which extends
 * {@code HumanoidModel<AvatarRenderState>}) and carries synced companion presentation metadata.
 */
public class CompanionRenderState extends AvatarRenderState {
    public String skinId = "antigravity";
    public boolean slim = false;
    public String displayName = "AI Companion";
    public String role = "assistant";
    public String statusText = "idle";
    public boolean speaking = false;
    public boolean voiceHearing = false;
    public String aiMode = "hybrid";
    public String fbxModel = "";
    public String fbxPose = "";
    public String fbxMenuJson = "{}";
    public float mouthOpenness = 0.0f;
    public boolean fbxActive = false;
}
