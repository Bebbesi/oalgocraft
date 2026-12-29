package dev.fbxskins.client;

import com.mojang.blaze3d.vertex.PoseStack;
import com.mojang.blaze3d.vertex.VertexConsumer;
import dev.fbxskins.model.SkinModel;
import net.minecraft.util.context.ContextKey;

public final class SkinRenderer {
    public static final ContextKey<Worn> KEY = null;

    private SkinRenderer() {
    }

    public static void draw(
            PoseStack.Pose pose,
            VertexConsumer consumer,
            SkinModel model,
            float[] boneMatrices,
            float blink,
            float mouth,
            SkinModel.Part part,
            int[] quads,
            int color,
            int light,
            int overlay,
            boolean triangles
    ) {
    }

    public static final class Worn {
        public boolean replacesBody() {
            return false;
        }
    }
}
