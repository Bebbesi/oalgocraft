package com.latexcraft.v2.weapon.bolas.client;

import com.latexcraft.client.render.ProceduralLatexTextures;
import com.latexcraft.v2.weapon.bolas.BolasCageMath;
import com.latexcraft.v2.weapon.bolas.RubberCageEntity;
import com.mojang.blaze3d.vertex.PoseStack;
import com.mojang.blaze3d.vertex.VertexConsumer;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.entity.EntityRenderer;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.state.EntityRenderState;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.client.renderer.state.level.CameraRenderState;
import net.minecraft.client.renderer.texture.OverlayTexture;
import org.joml.Matrix4f;

/**
 * Renders {@link RubberCageEntity} as an unmistakable vulcanized matte-black rubber &amp; riveted
 * steel confinement prison cage cube/bars scaled tightly around the trapped target.
 *
 * <p>Includes:
 * <ul>
 *   <li>4 thick rubber corner pillars + riveted gunmetal steel corner clamp caps</li>
 *   <li>Top &amp; bottom interlocking steel/rubber clamping rings + overhead roof crossbars</li>
 *   <li>Vertical vulcanized rubber prison bars &amp; mid-height steel tension straps on all 4 sides</li>
 *   <li>Subtle glossy translucent inner latex sheen slats so the cage pops in any lighting</li>
 *   <li>Elastic slam-in scale pulse on spawn + damage-flash highlight when allies attack to rescue</li>
 * </ul>
 */
public class RubberCageRenderer
        extends EntityRenderer<RubberCageEntity, RubberCageRenderer.CageRenderState> {

    public RubberCageRenderer(EntityRendererProvider.Context context) {
        super(context);
        this.shadowRadius = 0.0f;
        this.shadowStrength = 0.0f;
    }

    @Override
    protected boolean affectedByCulling(RubberCageEntity entity) {
        return false;
    }

    @Override
    public CageRenderState createRenderState() {
        return new CageRenderState();
    }

    @Override
    public void extractRenderState(
            RubberCageEntity entity,
            CageRenderState state,
            float partialTick
    ) {
        super.extractRenderState(entity, state, partialTick);
        state.cageWidth = entity.getCageWidth();
        state.cageHeight = entity.getCageHeight();
        state.slamScale = BolasCageMath.computeSlamScalePulse(entity.getCageAgeTicks() + partialTick);
        state.damageFraction = BolasCageMath.computeCageDamageFraction(
                entity.getCageHealth(),
                entity.getCageMaxHealth()
        );
        state.hurtFlash = entity.getHurtFlashTicks() > 0;
    }

    @Override
    public void submit(
            CageRenderState state,
            PoseStack poseStack,
            SubmitNodeCollector collector,
            CameraRenderState cameraRenderState
    ) {
        ProceduralLatexTextures.ensureRegistered();
        int light = state.lightCoords;

        float halfW = (state.cageWidth * 0.5f) * state.slamScale;
        float height = state.cageHeight * state.slamScale;
        float postHalf = Math.max(0.055f, Math.min(0.095f, state.cageWidth * 0.065f));
        float barHalf = postHalf * 0.48f;
        float ringThick = Math.max(0.07f, Math.min(0.11f, height * 0.048f));

        // Subtle tint shift toward warm crimson when taking rescue hits
        int rubR = state.hurtFlash ? 95 : 22;
        int rubG = state.hurtFlash ? 30 : 24;
        int rubB = state.hurtFlash ? 42 : 32;

        int steelR = state.hurtFlash ? 235 : 176;
        int steelG = state.hurtFlash ? 165 : 184;
        int steelB = state.hurtFlash ? 175 : 196;

        poseStack.pushPose();

        // 1. Vulcanized matte-black rubber posts, vertical bars, and horizontal clamping bands
        collector.submitCustomGeometry(
                poseStack,
                RenderTypes.entitySolid(ProceduralLatexTextures.CORD_BASE),
                (pose, consumer) -> emitRubberCageFrame(
                        pose, consumer, halfW, height, postHalf, barHalf, ringThick,
                        rubR, rubG, rubB, light
                )
        );

        // 2. Riveted steel corner caps, center X-hub collars, and top/bottom locking bolts
        collector.submitCustomGeometry(
                poseStack,
                RenderTypes.entitySolid(ProceduralLatexTextures.HARDWARE_STEEL),
                (pose, consumer) -> emitSteelHardware(
                        pose, consumer, halfW, height, postHalf, ringThick,
                        steelR, steelG, steelB, light
                )
        );

        // 3. Subtle glossy translucent inner latex containment sheen slats
        int sheenAlpha = Math.max(26, (int) (58 * (1.0f - state.damageFraction * 0.5f)));
        collector.order(1).submitCustomGeometry(
                poseStack,
                RenderTypes.entityTranslucent(ProceduralLatexTextures.GOO_ORB),
                (pose, consumer) -> emitTranslucentSheenWalls(
                        pose, consumer, halfW - postHalf * 0.6f, height, ringThick, sheenAlpha, light
                )
        );

        poseStack.popPose();
        super.submit(state, poseStack, collector, cameraRenderState);
    }

    private static void emitRubberCageFrame(
            PoseStack.Pose pose,
            VertexConsumer consumer,
            float halfW,
            float height,
            float postHalf,
            float barHalf,
            float ringThick,
            int r, int g, int b,
            int light
    ) {
        float c = halfW - postHalf;

        // 4 heavy vulcanized rubber corner pillars
        emitBox(pose, consumer, -halfW, 0.0f, -halfW, -halfW + postHalf * 2, height, -halfW + postHalf * 2, r, g, b, light);
        emitBox(pose, consumer, halfW - postHalf * 2, 0.0f, -halfW, halfW, height, -halfW + postHalf * 2, r, g, b, light);
        emitBox(pose, consumer, -halfW, 0.0f, halfW - postHalf * 2, -halfW + postHalf * 2, height, halfW, r, g, b, light);
        emitBox(pose, consumer, halfW - postHalf * 2, 0.0f, halfW - postHalf * 2, halfW, height, halfW, r, g, b, light);

        // Bottom, middle, and top horizontal clamping rings around all 4 sides (zero array alloc)
        emitClampingRing(pose, consumer, c, halfW, postHalf, 0.0f, ringThick, r, g, b, light);
        emitClampingRing(pose, consumer, c, halfW, postHalf, height * 0.5f - ringThick * 0.5f, ringThick, r, g, b, light);
        emitClampingRing(pose, consumer, c, halfW, postHalf, height - ringThick, ringThick, r, g, b, light);

        // Vertical prison bars (2 interior bars per face) & overhead roof containment bars
        float barOff = halfW * 0.34f;
        float yMin = ringThick;
        float yMax = height - ringThick;
        float roofY0 = height - ringThick * 0.85f;
        float roofY1 = height - ringThick * 0.15f;
        for (int s = -1; s <= 1; s += 2) {
            float offset = s * barOff;
            // North (-Z) & South (+Z) vertical bars
            emitBox(pose, consumer, offset - barHalf, yMin, -halfW + 0.015f, offset + barHalf, yMax, -halfW + 0.015f + barHalf * 2, r + 8, g + 9, b + 12, light);
            emitBox(pose, consumer, offset - barHalf, yMin, halfW - 0.015f - barHalf * 2, offset + barHalf, yMax, halfW - 0.015f, r + 8, g + 9, b + 12, light);
            // West (-X) & East (+X) vertical bars
            emitBox(pose, consumer, -halfW + 0.015f, yMin, offset - barHalf, -halfW + 0.015f + barHalf * 2, yMax, offset + barHalf, r + 8, g + 9, b + 12, light);
            emitBox(pose, consumer, halfW - 0.015f - barHalf * 2, yMin, offset - barHalf, halfW - 0.015f, yMax, offset + barHalf, r + 8, g + 9, b + 12, light);
            // Overhead roof containment bars so the target is visibly sealed from above too
            emitBox(pose, consumer, offset - barHalf, roofY0, -c, offset + barHalf, roofY1, c, r + 6, g + 7, b + 10, light);
            emitBox(pose, consumer, -c, roofY0, offset - barHalf, c, roofY1, offset + barHalf, r + 6, g + 7, b + 10, light);
        }
    }

    private static void emitClampingRing(
            PoseStack.Pose pose,
            VertexConsumer consumer,
            float c,
            float halfW,
            float postHalf,
            float ry,
            float ringThick,
            int r, int g, int b,
            int light
    ) {
        float ry1 = ry + ringThick;
        emitBox(pose, consumer, -c, ry, -halfW, c, ry1, -halfW + postHalf * 1.6f, r, g, b, light);
        emitBox(pose, consumer, -c, ry, halfW - postHalf * 1.6f, c, ry1, halfW, r, g, b, light);
        emitBox(pose, consumer, -halfW, ry, -c, -halfW + postHalf * 1.6f, ry1, c, r, g, b, light);
        emitBox(pose, consumer, halfW - postHalf * 1.6f, ry, -c, halfW, ry1, c, r, g, b, light);
    }

    private static void emitSteelHardware(
            PoseStack.Pose pose,
            VertexConsumer consumer,
            float halfW,
            float height,
            float postHalf,
            float ringThick,
            int r, int g, int b,
            int light
    ) {
        float capPad = 0.018f;
        float capSpan = postHalf * 2.0f + capPad;
        float capH = ringThick * 1.18f;
        // Bolted steel corner sleeves at bottom, mid, and top of every corner post (zero array alloc)
        emitCornerSleeves(pose, consumer, halfW, capPad, capSpan, 0.0f, capH, r, g, b, light);
        emitCornerSleeves(pose, consumer, halfW, capPad, capSpan, height * 0.5f - capH * 0.5f, capH, r, g, b, light);
        emitCornerSleeves(pose, consumer, halfW, capPad, capSpan, height - capH, capH, r, g, b, light);

        // Riveted center lock plates on the mid-height clamping band of all 4 faces
        float midY0 = height * 0.5f - ringThick * 0.72f;
        float midY1 = height * 0.5f + ringThick * 0.72f;
        float plateHalf = ringThick * 0.85f;
        emitBox(pose, consumer, -plateHalf, midY0, -halfW - capPad, plateHalf, midY1, -halfW + postHalf, r, g, b, light);
        emitBox(pose, consumer, -plateHalf, midY0, halfW - postHalf, plateHalf, midY1, halfW + capPad, r, g, b, light);
        emitBox(pose, consumer, -halfW - capPad, midY0, -plateHalf, -halfW + postHalf, midY1, plateHalf, r, g, b, light);
        emitBox(pose, consumer, halfW - postHalf, midY0, -plateHalf, halfW + capPad, midY1, plateHalf, r, g, b, light);
    }

    private static void emitCornerSleeves(
            PoseStack.Pose pose,
            VertexConsumer consumer,
            float halfW,
            float capPad,
            float capSpan,
            float cy,
            float capH,
            int r, int g, int b,
            int light
    ) {
        float cy1 = cy + capH;
        emitBox(pose, consumer, -halfW - capPad, cy, -halfW - capPad, -halfW + capSpan, cy1, -halfW + capSpan, r, g, b, light);
        emitBox(pose, consumer, halfW - capSpan, cy, -halfW - capPad, halfW + capPad, cy1, -halfW + capSpan, r, g, b, light);
        emitBox(pose, consumer, -halfW - capPad, cy, halfW - capSpan, -halfW + capSpan, cy1, halfW + capPad, r, g, b, light);
        emitBox(pose, consumer, halfW - capSpan, cy, halfW - capSpan, halfW + capPad, cy1, halfW + capPad, r, g, b, light);
    }

    private static void emitTranslucentSheenWalls(
            PoseStack.Pose pose,
            VertexConsumer consumer,
            float innerHalfW,
            float height,
            float ringThick,
            int alpha,
            int light
    ) {
        Matrix4f mat = pose.pose();
        float y0 = ringThick;
        float y1 = height - ringThick;
        int r = 68;
        int g = 42;
        int b = 96;

        // 4 subtle glossy inner rubber sheen planes (outer-facing)
        emitQuadAlpha(mat, pose, consumer, -innerHalfW, y0, innerHalfW, innerHalfW, y0, innerHalfW, innerHalfW, y1, innerHalfW, -innerHalfW, y1, innerHalfW, 0, 0, 1, r, g, b, alpha, light);
        emitQuadAlpha(mat, pose, consumer, innerHalfW, y0, -innerHalfW, -innerHalfW, y0, -innerHalfW, -innerHalfW, y1, -innerHalfW, innerHalfW, y1, -innerHalfW, 0, 0, -1, r, g, b, alpha, light);
        emitQuadAlpha(mat, pose, consumer, innerHalfW, y0, innerHalfW, innerHalfW, y0, -innerHalfW, innerHalfW, y1, -innerHalfW, innerHalfW, y1, innerHalfW, 1, 0, 0, r, g, b, alpha, light);
        emitQuadAlpha(mat, pose, consumer, -innerHalfW, y0, -innerHalfW, -innerHalfW, y0, innerHalfW, -innerHalfW, y1, innerHalfW, -innerHalfW, y1, -innerHalfW, -1, 0, 0, r, g, b, alpha, light);
    }

    private static void emitBox(
            PoseStack.Pose pose,
            VertexConsumer consumer,
            float x0, float y0, float z0,
            float x1, float y1, float z1,
            int r, int g, int b,
            int light
    ) {
        Matrix4f mat = pose.pose();
        emitQuadAlpha(mat, pose, consumer, x0, y1, z0, x0, y1, z1, x1, y1, z1, x1, y1, z0, 0, 1, 0, r, g, b, 255, light);
        emitQuadAlpha(mat, pose, consumer, x0, y0, z1, x0, y0, z0, x1, y0, z0, x1, y0, z1, 0, -1, 0, r, g, b, 255, light);
        emitQuadAlpha(mat, pose, consumer, x0, y0, z1, x1, y0, z1, x1, y1, z1, x0, y1, z1, 0, 0, 1, r, g, b, 255, light);
        emitQuadAlpha(mat, pose, consumer, x1, y0, z0, x0, y0, z0, x0, y1, z0, x1, y1, z0, 0, 0, -1, r, g, b, 255, light);
        emitQuadAlpha(mat, pose, consumer, x1, y0, z1, x1, y0, z0, x1, y1, z0, x1, y1, z1, 1, 0, 0, r, g, b, 255, light);
        emitQuadAlpha(mat, pose, consumer, x0, y0, z0, x0, y0, z1, x0, y1, z1, x0, y1, z0, -1, 0, 0, r, g, b, 255, light);
    }

    private static void emitQuadAlpha(
            Matrix4f mat,
            PoseStack.Pose pose,
            VertexConsumer consumer,
            float x0, float y0, float z0,
            float x1, float y1, float z1,
            float x2, float y2, float z2,
            float x3, float y3, float z3,
            float nx, float ny, float nz,
            int r, int g, int b, int a,
            int light
    ) {
        consumer.addVertex(mat, x0, y0, z0).setColor(r, g, b, a).setUv(0f, 0f)
                .setOverlay(OverlayTexture.NO_OVERLAY).setLight(light).setNormal(pose, nx, ny, nz);
        consumer.addVertex(mat, x1, y1, z1).setColor(r, g, b, a).setUv(1f, 0f)
                .setOverlay(OverlayTexture.NO_OVERLAY).setLight(light).setNormal(pose, nx, ny, nz);
        consumer.addVertex(mat, x2, y2, z2).setColor(r, g, b, a).setUv(1f, 1f)
                .setOverlay(OverlayTexture.NO_OVERLAY).setLight(light).setNormal(pose, nx, ny, nz);
        consumer.addVertex(mat, x3, y3, z3).setColor(r, g, b, a).setUv(0f, 1f)
                .setOverlay(OverlayTexture.NO_OVERLAY).setLight(light).setNormal(pose, nx, ny, nz);
    }

    public static final class CageRenderState extends EntityRenderState {
        public float cageWidth = 1.10f;
        public float cageHeight = 2.15f;
        public float slamScale = 1.0f;
        public float damageFraction;
        public boolean hurtFlash;
    }
}
