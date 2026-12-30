package com.latexcraft.v2.mob.v5.boss.client;

import com.latexcraft.v2.mob.v5.boss.AbyssalObsidianEmpressEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;

/** MC 26.4 {@link MobRenderer} for Boss 5 {@code latexcraft:abyssal_obsidian_empress}. */
public final class AbyssalObsidianEmpressRenderer
        extends MobRenderer<
                AbyssalObsidianEmpressEntity,
                AbyssalObsidianEmpressRenderState,
                AbyssalObsidianEmpressModel> {

    public static final Identifier TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v5/" + AbyssalObsidianEmpressEntity.ENTITY_ID + ".png");

    public AbyssalObsidianEmpressRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new AbyssalObsidianEmpressModel(context.bakeLayer(AbyssalObsidianEmpressModel.LAYER_LOCATION)),
                1.25F);
        this.addLayer(new AbyssalObsidianEmpressEmissiveLayer(this));
    }

    @Override
    public AbyssalObsidianEmpressRenderState createRenderState() {
        return new AbyssalObsidianEmpressRenderState();
    }

    @Override
    public void extractRenderState(
            AbyssalObsidianEmpressEntity entity,
            AbyssalObsidianEmpressRenderState state,
            float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.phase2Ascendant = entity.isPhase2Ascendant();
        state.domainActive = entity.isDomainActive();
        state.windupProgress = entity.getWindupProgress();
        state.scytheProgress = entity.getScytheProgress(partialTick);
        state.blinkProgress = entity.getBlinkProgress(partialTick);
        state.novaProgress = entity.getNovaProgress(partialTick);
        state.roarProgress = entity.getRoarProgress(partialTick);
    }

    @Override
    public Identifier getTextureLocation(AbyssalObsidianEmpressRenderState state) {
        return TEXTURE;
    }

    @Override
    protected int getBlockLightLevel(AbyssalObsidianEmpressEntity entity, BlockPos pos) {
        int base = super.getBlockLightLevel(entity, pos);
        int bossGlow = entity.isPhase2Ascendant() ? 12 : 7;
        return Math.max(base, bossGlow);
    }
}
