package com.latexcraft.v2.mob.v3.boss.client;

import com.latexcraft.v2.mob.v3.boss.CavernBroodMotherEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 {@link MobRenderer} for Boss 2 {@code latexcraft:cavern_brood_mother}.
 *
 * <p>Bakes {@link CavernBroodMotherModel} from {@link CavernBroodMotherModel#LAYER_LOCATION},
 * attaches a Bliss-calibrated emissive {@link EyesLayer} illuminating the 8 ocular lenses,
 * rose-crystal armor edges, egg-sac brood veins, and dorsal whip bulbs, and synchronizes 2-phase
 * leap-bite, crystal-shard slam, and regeneration roar animation progress.
 */
public class CavernBroodMotherRenderer
        extends MobRenderer<
                CavernBroodMotherEntity,
                CavernBroodMotherRenderState,
                CavernBroodMotherModel> {

    public static final Identifier TEXTURE = CavernBroodMotherModel.TEXTURE_LOCATION;
    public static final Identifier EMISSIVE_TEXTURE = CavernBroodMotherModel.EMISSIVE_TEXTURE_LOCATION;

    public CavernBroodMotherRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new CavernBroodMotherModel(context.bakeLayer(CavernBroodMotherModel.LAYER_LOCATION)),
                1.85F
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
    public CavernBroodMotherRenderState createRenderState() {
        return new CavernBroodMotherRenderState();
    }

    @Override
    public void extractRenderState(
            CavernBroodMotherEntity entity,
            CavernBroodMotherRenderState state,
            float partialTick
    ) {
        super.extractRenderState(entity, state, partialTick);
        state.phaseIndex = entity.getPhaseIndex();
        state.leapBiteProgress = entity.getLeapBiteProgress(partialTick);
        state.slamProgress = entity.getSlamProgress(partialTick);
        state.roarProgress = entity.getRoarProgress(partialTick);
    }

    @Override
    public Identifier getTextureLocation(CavernBroodMotherRenderState state) {
        return TEXTURE;
    }

    @Override
    protected int getBlockLightLevel(CavernBroodMotherEntity entity, BlockPos pos) {
        int base = super.getBlockLightLevel(entity, pos);
        int bossGlow = entity.getPhaseIndex() >= 1 ? 9 : 5;
        return Math.max(base, bossGlow);
    }
}
