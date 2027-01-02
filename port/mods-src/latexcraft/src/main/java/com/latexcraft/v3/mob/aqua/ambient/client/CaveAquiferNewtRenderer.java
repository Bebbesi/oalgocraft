package com.latexcraft.v3.mob.aqua.ambient.client;

import com.latexcraft.v3.mob.aqua.ambient.CaveAquiferNewtEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.resources.Identifier;
import net.minecraft.world.phys.Vec3;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:v3_cave_aquifer_newt} with bioluminescent
 * turquoise-aqua {@link CaveAquiferNewtEmissiveLayer}.
 */
public final class CaveAquiferNewtRenderer
        extends MobRenderer<CaveAquiferNewtEntity, CaveAquiferNewtRenderState, CaveAquiferNewtModel> {

    public static final Identifier TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v3/" + CaveAquiferNewtEntity.ENTITY_ID + ".png");

    public CaveAquiferNewtRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new CaveAquiferNewtModel(context.bakeLayer(CaveAquiferNewtModel.LAYER_LOCATION)),
                0.34F
        );
        this.addLayer(new CaveAquiferNewtEmissiveLayer(this));
    }

    @Override
    public CaveAquiferNewtRenderState createRenderState() {
        return new CaveAquiferNewtRenderState();
    }

    @Override
    public void extractRenderState(
            CaveAquiferNewtEntity entity,
            CaveAquiferNewtRenderState state,
            float partialTick
    ) {
        super.extractRenderState(entity, state, partialTick);
        state.inLiquid = entity.isSyncedInLiquid();
        state.aquiferGlowing = entity.isAquiferGlowing();
        Vec3 vel = entity.getDeltaMovement();
        state.swimSpeed = (float) Math.clamp(Math.hypot(vel.x, vel.z) * 3.8, 0.0, 2.0);
        state.verticalPitch = (float) Math.clamp(-vel.y * 1.25, -0.45, 0.45);
    }

    @Override
    public Identifier getTextureLocation(CaveAquiferNewtRenderState state) {
        return TEXTURE;
    }
}
