package com.latexcraft.v2.mob.v3.boss.client;

import com.latexcraft.v2.mob.v3.boss.CrimsonSeraphHydraEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 {@link MobRenderer} for Boss 4: {@code latexcraft:crimson_seraph_hydra}.
 *
 * <p>Bakes {@link CrimsonSeraphHydraModel} from {@link CrimsonSeraphHydraModel#LAYER_LOCATION},
 * attaches a Bliss-calibrated fullbright {@link EyesLayer} for the radiant crimson seraph halo,
 * ruby chest core, 3 pairs of predator eyes, and glowing whip-tentacle tips, and extracts all
 * 2-phase combat animation states cleanly into {@link CrimsonSeraphHydraRenderState}.
 */
public class CrimsonSeraphHydraRenderer
        extends MobRenderer<
                CrimsonSeraphHydraEntity,
                CrimsonSeraphHydraRenderState,
                CrimsonSeraphHydraModel<CrimsonSeraphHydraRenderState>> {

    public static final Identifier TEXTURE = CrimsonSeraphHydraModel.TEXTURE;
    public static final Identifier EMISSIVE_TEXTURE = CrimsonSeraphHydraModel.EMISSIVE_TEXTURE;

    public CrimsonSeraphHydraRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new CrimsonSeraphHydraModel<>(context.bakeLayer(CrimsonSeraphHydraModel.LAYER_LOCATION)),
                1.55F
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
    public CrimsonSeraphHydraRenderState createRenderState() {
        return new CrimsonSeraphHydraRenderState();
    }

    @Override
    public void extractRenderState(
            CrimsonSeraphHydraEntity entity,
            CrimsonSeraphHydraRenderState state,
            float partialTick
    ) {
        super.extractRenderState(entity, state, partialTick);
        state.phaseIndex = entity.getPhaseIndex();
        state.actionState = entity.getActionState();
        state.actionProgress = entity.getActionProgress(partialTick);
        state.activeHeadSlot = entity.getActiveHeadSlot();
        state.roarProgress = entity.getRoarProgress(partialTick);
        state.hoverBlend = entity.getHoverBlend();
    }

    @Override
    public Identifier getTextureLocation(CrimsonSeraphHydraRenderState state) {
        return TEXTURE;
    }

    @Override
    protected int getBlockLightLevel(CrimsonSeraphHydraEntity entity, BlockPos pos) {
        int base = super.getBlockLightLevel(entity, pos);
        int phaseGlow = 6 + entity.getPhaseIndex() * 4;
        return Math.max(base, phaseGlow);
    }
}
