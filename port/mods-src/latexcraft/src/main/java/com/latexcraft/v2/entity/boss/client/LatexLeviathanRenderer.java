package com.latexcraft.v2.entity.boss.client;

import com.latexcraft.v2.client.model.LatexLeviathanModel;
import com.latexcraft.v2.entity.boss.LatexLeviathanEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 {@link MobRenderer} for the dimensional boss {@code latexcraft:latex_leviathan}.
 *
 * <p>Bakes the upgraded {@link LatexLeviathanModel} from {@link LatexLeviathanModel#LAYER_LOCATION},
 * attaches a fullbright emissive {@link EyesLayer} for the abyssal chest core, maw/eyes, dorsal
 * conduits, and tentacle bio-veins, and feeds tentacle-slam, roar, and combat-phase state into
 * {@link LatexLeviathanRenderState}.
 */
public class LatexLeviathanRenderer
        extends MobRenderer<
                LatexLeviathanEntity,
                LatexLeviathanRenderState,
                LatexLeviathanModel<LatexLeviathanRenderState>> {

    public static final Identifier TEXTURE = LatexLeviathanModel.TEXTURE;
    public static final Identifier EMISSIVE_TEXTURE = LatexLeviathanModel.EMISSIVE_TEXTURE;

    public LatexLeviathanRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new LatexLeviathanModel<>(context.bakeLayer(LatexLeviathanModel.LAYER_LOCATION)),
                1.65F
        );
        this.addLayer(new EyesLayer<>(this) {
            @Override
            public RenderType renderType() {
                return RenderTypes.eyes(EMISSIVE_TEXTURE);
            }
        });
    }

    @Override
    public LatexLeviathanRenderState createRenderState() {
        return new LatexLeviathanRenderState();
    }

    @Override
    public void extractRenderState(
            LatexLeviathanEntity entity,
            LatexLeviathanRenderState state,
            float partialTick
    ) {
        super.extractRenderState(entity, state, partialTick);
        int rawAttack = entity.getAttackTimerTicks();
        state.attackTimer = rawAttack > 0 ? Math.max(0.0F, (float) rawAttack - partialTick) : 0.0F;
        state.phaseIndex = entity.getPhaseIndex();
        state.roarProgress = entity.getRoarProgress(partialTick);
    }

    @Override
    public Identifier getTextureLocation(LatexLeviathanRenderState state) {
        return TEXTURE;
    }

    @Override
    protected int getBlockLightLevel(LatexLeviathanEntity entity, BlockPos pos) {
        int base = super.getBlockLightLevel(entity, pos);
        int phaseGlow = 5 + entity.getPhaseIndex() * 3;
        return Math.max(base, phaseGlow);
    }
}
