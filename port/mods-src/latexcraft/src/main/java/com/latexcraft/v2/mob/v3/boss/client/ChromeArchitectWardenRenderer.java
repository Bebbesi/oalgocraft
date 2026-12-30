package com.latexcraft.v2.mob.v3.boss.client;

import com.latexcraft.v2.mob.v3.boss.ChromeArchitectWardenEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 {@link MobRenderer} for Citadel Boss 3: {@code latexcraft:chrome_architect_warden}.
 *
 * <p>Bakes {@link ChromeArchitectWardenModel} from {@link ChromeArchitectWardenModel#LAYER_LOCATION},
 * attaches a fullbright {@link EyesLayer} illuminating the cyan optical visor, chest reactor core,
 * twin energy-arc cannon coils/muzzles, backpack conduits, and mechanical tether pincer tips, and
 * elevates block-light intensity during Phase 2 Overload Overdrive.
 */
public class ChromeArchitectWardenRenderer
        extends MobRenderer<
                ChromeArchitectWardenEntity,
                ChromeArchitectWardenRenderState,
                ChromeArchitectWardenModel> {

    public static final Identifier TEXTURE = ChromeArchitectWardenModel.TEXTURE;
    public static final Identifier EMISSIVE_TEXTURE = ChromeArchitectWardenModel.EMISSIVE_TEXTURE;

    public ChromeArchitectWardenRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new ChromeArchitectWardenModel(context.bakeLayer(ChromeArchitectWardenModel.LAYER_LOCATION)),
                1.25F
        );
        final RenderType emissiveRenderType = RenderTypes.eyes(EMISSIVE_TEXTURE);
        this.addLayer(new EyesLayer<>(this) {
            @Override
            public RenderType renderType() {
                return emissiveRenderType;
            }
        });
    }

    @Override
    public ChromeArchitectWardenRenderState createRenderState() {
        return new ChromeArchitectWardenRenderState();
    }

    @Override
    public void extractRenderState(
            ChromeArchitectWardenEntity entity,
            ChromeArchitectWardenRenderState state,
            float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.bossPhase = entity.getBossPhase();
        state.attackState = entity.getAttackState();
        state.attackProgress = entity.getAttackProgress(partialTick);
        state.beamSweepOffsetRad = entity.getBeamSweepOffsetRad();
        state.overdriveIntensity = entity.isOverdriveActive() ? 1.0F : 0.0F;
    }

    @Override
    public Identifier getTextureLocation(ChromeArchitectWardenRenderState state) {
        return TEXTURE;
    }

    @Override
    protected int getBlockLightLevel(ChromeArchitectWardenEntity entity, BlockPos pos) {
        int base = super.getBlockLightLevel(entity, pos);
        int mechGlow = entity.isOverdriveActive() ? 13 : 7;
        return Math.max(base, mechGlow);
    }
}
