package com.latexcraft.v2.mob.v5.abyss.client;

import com.latexcraft.v2.mob.v5.abyss.CoralMimicCrabEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:coral_mimic_crab} with a constructor-cached
 * emissive {@link EyesLayer} illuminating its glowing amethyst-coral crystal spires, shell runes,
 * serrated pincer edges, and stalked reef eyes.
 */
public final class CoralMimicCrabRenderer
        extends MobRenderer<CoralMimicCrabEntity, CoralMimicCrabRenderState, CoralMimicCrabModel> {

    public static final Identifier TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v5/" + CoralMimicCrabEntity.ENTITY_ID + ".png");
    public static final Identifier EMISSIVE_TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v5/" + CoralMimicCrabEntity.ENTITY_ID + "_emissive.png");

    public CoralMimicCrabRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new CoralMimicCrabModel(context.bakeLayer(CoralMimicCrabModel.LAYER_LOCATION)),
                0.72F
        );
        this.addLayer(new CoralMimicCrabEmissiveLayer(this, RenderTypes.eyes(EMISSIVE_TEXTURE)));
    }

    @Override
    public CoralMimicCrabRenderState createRenderState() {
        return new CoralMimicCrabRenderState();
    }

    @Override
    public void extractRenderState(
            CoralMimicCrabEntity entity, CoralMimicCrabRenderState state, float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.guardCharge = entity.getGuardCharge();
        state.pincerSnapProgress = entity.getPincerSnapProgress(partialTick);
        state.inLiquid = entity.isSyncedInLiquid();
    }

    @Override
    public Identifier getTextureLocation(CoralMimicCrabRenderState state) {
        return TEXTURE;
    }

    private static final class CoralMimicCrabEmissiveLayer
            extends EyesLayer<CoralMimicCrabRenderState, CoralMimicCrabModel> {
        private final RenderType cachedRenderType;

        private CoralMimicCrabEmissiveLayer(
                RenderLayerParent<CoralMimicCrabRenderState, CoralMimicCrabModel> parent,
                RenderType cachedRenderType) {
            super(parent);
            this.cachedRenderType = cachedRenderType;
        }

        @Override
        public RenderType renderType() {
            return this.cachedRenderType;
        }
    }
}
