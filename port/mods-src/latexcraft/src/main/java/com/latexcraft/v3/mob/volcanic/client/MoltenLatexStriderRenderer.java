package com.latexcraft.v3.mob.volcanic.client;

import com.latexcraft.v3.mob.volcanic.MoltenLatexStriderEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 renderer for {@code latexcraft:v3_molten_latex_strider} with constructor-cached glowing
 * lava-vein emissive layer.
 */
public final class MoltenLatexStriderRenderer
        extends MobRenderer<MoltenLatexStriderEntity, MoltenLatexStriderRenderState, MoltenLatexStriderModel> {

    public MoltenLatexStriderRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new MoltenLatexStriderModel(context.bakeLayer(MoltenLatexStriderModel.LAYER_LOCATION)),
                0.62F
        );
        this.addLayer(new StriderLavaVeinEmissiveLayer(this));
    }

    @Override
    public MoltenLatexStriderRenderState createRenderState() {
        return new MoltenLatexStriderRenderState();
    }

    @Override
    public void extractRenderState(
            MoltenLatexStriderEntity entity,
            MoltenLatexStriderRenderState state,
            float partialTick
    ) {
        super.extractRenderState(entity, state, partialTick);
        state.stridingOnMolten = entity.isStridingOnMolten();
        state.agitated = entity.isAgitated();
    }

    @Override
    public Identifier getTextureLocation(MoltenLatexStriderRenderState state) {
        return MoltenLatexStriderModel.TEXTURE_LOCATION;
    }

    @Override
    protected int getBlockLightLevel(MoltenLatexStriderEntity entity, BlockPos pos) {
        int floor = entity.isAgitated() ? 13 : (entity.isStridingOnMolten() ? 11 : 8);
        return Math.max(super.getBlockLightLevel(entity, pos), floor);
    }

    private static final class StriderLavaVeinEmissiveLayer
            extends EyesLayer<MoltenLatexStriderRenderState, MoltenLatexStriderModel> {
        private final RenderType emissiveRenderType;

        StriderLavaVeinEmissiveLayer(
                RenderLayerParent<MoltenLatexStriderRenderState, MoltenLatexStriderModel> parent
        ) {
            super(parent);
            this.emissiveRenderType = RenderTypes.eyes(MoltenLatexStriderModel.EMISSIVE_TEXTURE_LOCATION);
        }

        @Override
        public RenderType renderType() {
            return this.emissiveRenderType;
        }
    }
}
