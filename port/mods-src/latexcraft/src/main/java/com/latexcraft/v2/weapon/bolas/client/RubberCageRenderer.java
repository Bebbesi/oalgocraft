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
import net.minecraft.util.LightCoordsUtil;
import org.joml.Matrix4f;

/**
 * Renders {@link RubberCageEntity} as a crisp open-bar vulcanized black-rubber and riveted
 * brushed-steel confinement cage scaled tightly around the trapped target.
 *
 * <p>Uses exclusively {@link RenderTypes#entitySolid} with zero translucent wall panels so the
 * trapped mob remains 100% clearly visible from every viewing angle with Iris/Bliss Vulkan shaders
 * both enabled and disabled.
 *
 * <p>Structural elements:
 * <ul>
 *   <li>4 sleek vertical vulcanized black-rubber corner posts, 2 interior vertical bars per side,
 *       and an open overhead roof bar grid</li>
 *   <li>Thin diagonal vulcanized-rubber corner cross-tension straps anchored cleanly between each
 *       corner post, outer bar, and ring while preserving wide open central sightline windows</li>
 *   <li>Riveted brushed-steel top, middle, and bottom reinforcement rings, bolted gunmetal corner
 *       clamp sleeves, and riveted mid-ring clasp housings</li>
 *   <li>Subtle crisp fullbright cyan and violet lock-bolt indicators on all 4 mid-ring clasps</li>
 *   <li>Elastic slam-in scale pulse on spawn and crimson damage-flash highlight on rescue hits</li>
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
        float postHalf = computePostHalf(state.cageWidth);
        float barHalf = computeBarHalf(postHalf);
        float ringThick = computeRingThick(height);

        // Subtle tint shift toward warm crimson when taking rescue hits
        int rubR = state.hurtFlash ? 108 : 24;
        int rubG = state.hurtFlash ? 30 : 26;
        int rubB = state.hurtFlash ? 44 : 34;

        int steelR = state.hurtFlash ? 238 : 184;
        int steelG = state.hurtFlash ? 162 : 192;
        int steelB = state.hurtFlash ? 174 : 206;

        poseStack.pushPose();

        // 1. Vulcanized black-rubber corner posts, vertical prison bars, roof bars & corner straps
        collector.submitCustomGeometry(
                poseStack,
                RenderTypes.entitySolid(ProceduralLatexTextures.CORD_BASE),
                (pose, consumer) -> emitRubberCageFrame(
                        pose, consumer, halfW, height, postHalf, barHalf, ringThick,
                        rubR, rubG, rubB, light
                )
        );

        // 2. Riveted brushed-steel top/mid/bottom rings, corner sleeves, clasps & lock-bolt pips
        float damageFraction = state.damageFraction;
        boolean hurtFlash = state.hurtFlash;
        collector.submitCustomGeometry(
                poseStack,
                RenderTypes.entitySolid(ProceduralLatexTextures.HARDWARE_STEEL),
                (pose, consumer) -> emitSteelHardware(
                        pose, consumer, halfW, height, postHalf, ringThick,
                        steelR, steelG, steelB, damageFraction, hurtFlash, light
                )
        );

        poseStack.popPose();
        super.submit(state, poseStack, collector, cameraRenderState);
    }

    static float computePostHalf(float cageWidth) {
        return Math.clamp(cageWidth * 0.048f, 0.038f, 0.068f);
    }

    static float computeBarHalf(float postHalf) {
        return Math.clamp(postHalf * 0.36f, 0.015f, 0.025f);
    }

    static float computeRingThick(float height) {
        return Math.clamp(height * 0.036f, 0.050f, 0.086f);
    }

    static void emitRubberCageFrame(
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
        float postY0 = 0.003f;
        float postY1 = height - 0.003f;

        // 4 sleek vertical vulcanized black-rubber corner pillars
        emitBox(pose, consumer, -halfW, postY0, -halfW, -halfW + postHalf * 2.0f, postY1, -halfW + postHalf * 2.0f, r, g, b, light);
        emitBox(pose, consumer, halfW - postHalf * 2.0f, postY0, -halfW, halfW, postY1, -halfW + postHalf * 2.0f, r, g, b, light);
        emitBox(pose, consumer, -halfW, postY0, halfW - postHalf * 2.0f, -halfW + postHalf * 2.0f, postY1, halfW, r, g, b, light);
        emitBox(pose, consumer, halfW - postHalf * 2.0f, postY0, halfW - postHalf * 2.0f, halfW, postY1, halfW, r, g, b, light);

        // Vertical interior prison bars (2 slim bars per side) & open overhead roof grid
        int barR = Math.min(255, r + 10);
        int barG = Math.min(255, g + 12);
        int barB = Math.min(255, b + 14);

        float barOff = halfW * 0.36f;
        float barCenter = halfW - postHalf * 0.72f;
        float yMin = ringThick - 0.002f;
        float yMax = height - ringThick + 0.002f;
        float roofSpan = halfW - postHalf * 1.40f;
        float roofY0 = height - ringThick * 0.68f;
        float roofY1 = height - ringThick * 0.32f;

        for (int s = -1; s <= 1; s += 2) {
            float offset = s * barOff;
            // North (-Z) & South (+Z) vertical bars
            emitBox(pose, consumer, offset - barHalf, yMin, -barCenter - barHalf, offset + barHalf, yMax, -barCenter + barHalf, barR, barG, barB, light);
            emitBox(pose, consumer, offset - barHalf, yMin, barCenter - barHalf, offset + barHalf, yMax, barCenter + barHalf, barR, barG, barB, light);
            // West (-X) & East (+X) vertical bars
            emitBox(pose, consumer, -barCenter - barHalf, yMin, offset - barHalf, -barCenter + barHalf, yMax, offset + barHalf, barR, barG, barB, light);
            emitBox(pose, consumer, barCenter - barHalf, yMin, offset - barHalf, barCenter + barHalf, yMax, offset + barHalf, barR, barG, barB, light);
            // Open overhead roof crossbars (staggered 2mm in Y to eliminate intersection z-fighting)
            emitBox(pose, consumer, offset - barHalf, roofY0, -roofSpan, offset + barHalf, roofY1, roofSpan, barR, barG, barB, light);
            emitBox(pose, consumer, -roofSpan, roofY0 + 0.002f, offset - barHalf, roofSpan, roofY1 + 0.002f, offset + barHalf, barR, barG, barB, light);
        }

        // Thin diagonal vulcanized-rubber cross-tension straps tucked into the outer corners
        int strapR = Math.min(255, r + 18);
        int strapG = Math.min(255, g + 20);
        int strapB = Math.min(255, b + 24);
        emitCornerCrossStraps(
                pose, consumer, halfW, height, postHalf, barHalf, ringThick,
                barOff, barCenter, strapR, strapG, strapB, light
        );
    }

    private static void emitCornerCrossStraps(
            PoseStack.Pose pose,
            VertexConsumer consumer,
            float halfW,
            float height,
            float postHalf,
            float barHalf,
            float ringThick,
            float barOff,
            float barCenter,
            int r, int g, int b,
            int light
    ) {
        float innerCorner = halfW - postHalf;
        if (innerCorner <= barOff + 0.02f) {
            return;
        }
        float strapHalfW = Math.clamp(barHalf * 0.56f, 0.009f, 0.015f);
        float strapHalfD = strapHalfW * 0.72f;
        float bayHalfH = Math.max(0.10f, height * 0.5f - ringThick * 1.5f);
        float strapH = Math.min(height * 0.14f, bayHalfH * 0.40f);
        float yBottom = ringThick * 0.85f;
        float yTop = height - ringThick * 0.85f;
        float depthStagger = 0.003f;

        for (int s = -1; s <= 1; s += 2) {
            float cPos = s * innerCorner;
            float bPos = s * barOff;

            // South (+Z) face: bottom & top outer corner X-tension straps
            float zSouthA = barCenter - depthStagger;
            float zSouthB = barCenter + depthStagger;
            emitOrientedStrut(pose, consumer, cPos, yBottom, zSouthA, bPos, yBottom + strapH, zSouthA, 0f, 0f, 1f, strapHalfW, strapHalfD, r, g, b, light);
            emitOrientedStrut(pose, consumer, cPos, yBottom + strapH, zSouthB, bPos, yBottom, zSouthB, 0f, 0f, 1f, strapHalfW, strapHalfD, r, g, b, light);
            emitOrientedStrut(pose, consumer, cPos, yTop, zSouthA, bPos, yTop - strapH, zSouthA, 0f, 0f, 1f, strapHalfW, strapHalfD, r, g, b, light);
            emitOrientedStrut(pose, consumer, cPos, yTop - strapH, zSouthB, bPos, yTop, zSouthB, 0f, 0f, 1f, strapHalfW, strapHalfD, r, g, b, light);

            // North (-Z) face
            float zNorthA = -barCenter + depthStagger;
            float zNorthB = -barCenter - depthStagger;
            emitOrientedStrut(pose, consumer, cPos, yBottom, zNorthA, bPos, yBottom + strapH, zNorthA, 0f, 0f, -1f, strapHalfW, strapHalfD, r, g, b, light);
            emitOrientedStrut(pose, consumer, cPos, yBottom + strapH, zNorthB, bPos, yBottom, zNorthB, 0f, 0f, -1f, strapHalfW, strapHalfD, r, g, b, light);
            emitOrientedStrut(pose, consumer, cPos, yTop, zNorthA, bPos, yTop - strapH, zNorthA, 0f, 0f, -1f, strapHalfW, strapHalfD, r, g, b, light);
            emitOrientedStrut(pose, consumer, cPos, yTop - strapH, zNorthB, bPos, yTop, zNorthB, 0f, 0f, -1f, strapHalfW, strapHalfD, r, g, b, light);

            // East (+X) face
            float xEastA = barCenter - depthStagger;
            float xEastB = barCenter + depthStagger;
            emitOrientedStrut(pose, consumer, xEastA, yBottom, cPos, xEastA, yBottom + strapH, bPos, 1f, 0f, 0f, strapHalfW, strapHalfD, r, g, b, light);
            emitOrientedStrut(pose, consumer, xEastB, yBottom + strapH, cPos, xEastB, yBottom, bPos, 1f, 0f, 0f, strapHalfW, strapHalfD, r, g, b, light);
            emitOrientedStrut(pose, consumer, xEastA, yTop, cPos, xEastA, yTop - strapH, bPos, 1f, 0f, 0f, strapHalfW, strapHalfD, r, g, b, light);
            emitOrientedStrut(pose, consumer, xEastB, yTop - strapH, cPos, xEastB, yTop, bPos, 1f, 0f, 0f, strapHalfW, strapHalfD, r, g, b, light);

            // West (-X) face
            float xWestA = -barCenter + depthStagger;
            float xWestB = -barCenter - depthStagger;
            emitOrientedStrut(pose, consumer, xWestA, yBottom, cPos, xWestA, yBottom + strapH, bPos, -1f, 0f, 0f, strapHalfW, strapHalfD, r, g, b, light);
            emitOrientedStrut(pose, consumer, xWestB, yBottom + strapH, cPos, xWestB, yBottom, bPos, -1f, 0f, 0f, strapHalfW, strapHalfD, r, g, b, light);
            emitOrientedStrut(pose, consumer, xWestA, yTop, cPos, xWestA, yTop - strapH, bPos, -1f, 0f, 0f, strapHalfW, strapHalfD, r, g, b, light);
            emitOrientedStrut(pose, consumer, xWestB, yTop - strapH, cPos, xWestB, yTop, bPos, -1f, 0f, 0f, strapHalfW, strapHalfD, r, g, b, light);
        }
    }

    static void emitSteelHardware(
            PoseStack.Pose pose,
            VertexConsumer consumer,
            float halfW,
            float height,
            float postHalf,
            float ringThick,
            int r, int g, int b,
            float damageFraction,
            boolean hurtFlash,
            int light
    ) {
        float capPad = 0.016f;
        float capSpan = postHalf * 2.0f + capPad;
        float capH = ringThick * 1.18f;

        float ringSpan = Math.max(0.05f, halfW - capSpan + 0.004f);
        float ringOut = halfW + 0.006f;
        float ringIn = halfW - postHalf * 1.55f;
        float barOff = halfW * 0.36f;
        float rivetHalf = Math.clamp(ringThick * 0.18f, 0.010f, 0.017f);

        int rivetR = Math.min(255, r + 32);
        int rivetG = Math.min(255, g + 32);
        int rivetB = Math.min(255, b + 32);

        // Riveted brushed-steel bottom, middle, and top reinforcement rings around all 4 sides
        emitSteelReinforcementRing(pose, consumer, ringSpan, ringIn, ringOut, 0.002f, ringThick, barOff, rivetHalf, r, g, b, rivetR, rivetG, rivetB, light);
        float midRingY0 = height * 0.5f - ringThick * 0.5f;
        emitSteelReinforcementRing(pose, consumer, ringSpan, ringIn, ringOut, midRingY0, midRingY0 + ringThick, barOff, rivetHalf, r, g, b, rivetR, rivetG, rivetB, light);
        emitSteelReinforcementRing(pose, consumer, ringSpan, ringIn, ringOut, height - ringThick, height - 0.002f, barOff, rivetHalf, r, g, b, rivetR, rivetG, rivetB, light);

        // Bolted gunmetal steel corner clamp sleeves at bottom, middle, and top of all 4 posts
        int sleeveR = Math.max(0, r - 28);
        int sleeveG = Math.max(0, g - 28);
        int sleeveB = Math.max(0, b - 28);
        emitCornerSleeves(pose, consumer, halfW, capPad, capSpan, 0.0f, capH, sleeveR, sleeveG, sleeveB, light);
        emitCornerSleeves(pose, consumer, halfW, capPad, capSpan, height * 0.5f - capH * 0.5f, capH, sleeveR, sleeveG, sleeveB, light);
        emitCornerSleeves(pose, consumer, halfW, capPad, capSpan, height - capH, capH, sleeveR, sleeveG, sleeveB, light);

        // Riveted mid-ring clasp housings centered on all 4 faces
        float midY = height * 0.5f;
        float plateHalfW = ringThick * 0.92f;
        float plateHalfH = ringThick * 0.74f;
        float claspIn = ringIn - 0.004f;
        float claspOut = halfW + 0.020f;
        emitBox(pose, consumer, -plateHalfW, midY - plateHalfH, -claspOut, plateHalfW, midY + plateHalfH, -claspIn, sleeveR, sleeveG, sleeveB, light);
        emitBox(pose, consumer, -plateHalfW, midY - plateHalfH, claspIn, plateHalfW, midY + plateHalfH, claspOut, sleeveR, sleeveG, sleeveB, light);
        emitBox(pose, consumer, -claspOut, midY - plateHalfH, -plateHalfW, -claspIn, midY + plateHalfH, plateHalfW, sleeveR, sleeveG, sleeveB, light);
        emitBox(pose, consumer, claspIn, midY - plateHalfH, -plateHalfW, claspOut, midY + plateHalfH, plateHalfW, sleeveR, sleeveG, sleeveB, light);

        // Subtle crisp fullbright cyan/violet lock-bolt indicators on all 4 mid-ring clasps
        emitLockBoltIndicators(pose, consumer, midY, plateHalfW, plateHalfH, claspOut, damageFraction, hurtFlash);
    }

    private static void emitSteelReinforcementRing(
            PoseStack.Pose pose,
            VertexConsumer consumer,
            float span,
            float inner,
            float outer,
            float y0,
            float y1,
            float barOff,
            float rivetHalf,
            int r, int g, int b,
            int rivetR, int rivetG, int rivetB,
            int light
    ) {
        // 4 brushed-steel ring bands (North, South, West, East)
        emitBox(pose, consumer, -span, y0, -outer, span, y1, -inner, r, g, b, light);
        emitBox(pose, consumer, -span, y0, inner, span, y1, outer, r, g, b, light);
        emitBox(pose, consumer, -outer, y0, -span, -inner, y1, span, r, g, b, light);
        emitBox(pose, consumer, inner, y0, -span, outer, y1, span, r, g, b, light);

        // Specular steel rivet studs anchored at each vertical bar junction
        float ry = (y0 + y1) * 0.5f;
        float rivIn = outer - 0.002f;
        float rivOut = outer + 0.008f;
        for (int s = -1; s <= 1; s += 2) {
            float off = s * barOff;
            emitBox(pose, consumer, off - rivetHalf, ry - rivetHalf, -rivOut, off + rivetHalf, ry + rivetHalf, -rivIn, rivetR, rivetG, rivetB, light);
            emitBox(pose, consumer, off - rivetHalf, ry - rivetHalf, rivIn, off + rivetHalf, ry + rivetHalf, rivOut, rivetR, rivetG, rivetB, light);
            emitBox(pose, consumer, -rivOut, ry - rivetHalf, off - rivetHalf, -rivIn, ry + rivetHalf, off + rivetHalf, rivetR, rivetG, rivetB, light);
            emitBox(pose, consumer, rivIn, ry - rivetHalf, off - rivetHalf, rivOut, ry + rivetHalf, off + rivetHalf, rivetR, rivetG, rivetB, light);
        }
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

    private static void emitLockBoltIndicators(
            PoseStack.Pose pose,
            VertexConsumer consumer,
            float midY,
            float plateHalfW,
            float plateHalfH,
            float claspOut,
            float damageFraction,
            boolean hurtFlash
    ) {
        float dmg = Math.clamp(damageFraction, 0.0f, 1.0f);
        // Primary center lock-bolt indicator: crisp electric cyan (shifts warm coral on rescue hit)
        int cyanR = hurtFlash ? 255 : Math.round(76.0f + 56.0f * dmg);
        int cyanG = hurtFlash ? 118 : Math.round(228.0f - 48.0f * dmg);
        int cyanB = hurtFlash ? 86 : 248;

        // Flanking tension-lock pips: crisp vivid violet (shifts crimson-magenta on rescue hit)
        int vioR = hurtFlash ? 248 : 186;
        int vioG = hurtFlash ? 84 : 108;
        int vioB = hurtFlash ? 136 : 252;

        int fullBright = LightCoordsUtil.FULL_BRIGHT;
        float boltHalfW = plateHalfW * 0.34f;
        float boltHalfH = plateHalfH * 0.28f;
        float indIn = claspOut - 0.002f;
        float indOut = claspOut + 0.007f;

        // Center cyan lock-bolt bar on all 4 mid-ring clasps
        emitBox(pose, consumer, -boltHalfW, midY - boltHalfH, -indOut, boltHalfW, midY + boltHalfH, -indIn, cyanR, cyanG, cyanB, fullBright);
        emitBox(pose, consumer, -boltHalfW, midY - boltHalfH, indIn, boltHalfW, midY + boltHalfH, indOut, cyanR, cyanG, cyanB, fullBright);
        emitBox(pose, consumer, -indOut, midY - boltHalfH, -boltHalfW, -indIn, midY + boltHalfH, boltHalfW, cyanR, cyanG, cyanB, fullBright);
        emitBox(pose, consumer, indIn, midY - boltHalfH, -boltHalfW, indOut, midY + boltHalfH, boltHalfW, cyanR, cyanG, cyanB, fullBright);

        // Twin flanking violet tension-lock indicator studs on all 4 mid-ring clasps
        float pipOff = plateHalfW * 0.65f;
        float pipHalf = plateHalfH * 0.22f;
        float pipOut = claspOut + 0.006f;
        for (int s = -1; s <= 1; s += 2) {
            float off = s * pipOff;
            emitBox(pose, consumer, off - pipHalf, midY - pipHalf, -pipOut, off + pipHalf, midY + pipHalf, -indIn, vioR, vioG, vioB, fullBright);
            emitBox(pose, consumer, off - pipHalf, midY - pipHalf, indIn, off + pipHalf, midY + pipHalf, pipOut, vioR, vioG, vioB, fullBright);
            emitBox(pose, consumer, -pipOut, midY - pipHalf, off - pipHalf, -indIn, midY + pipHalf, off + pipHalf, vioR, vioG, vioB, fullBright);
            emitBox(pose, consumer, indIn, midY - pipHalf, off - pipHalf, pipOut, midY + pipHalf, off + pipHalf, vioR, vioG, vioB, fullBright);
        }
    }

    /**
     * Emits a 4-sided rectangular prism strut from {@code (x0,y0,z0)} to {@code (x1,y1,z1)} lying
     * in a face plane with unit outward normal {@code (fnx,fny,fnz)}, using exact CCW outward
     * winding and zero per-call heap allocations.
     */
    private static void emitOrientedStrut(
            PoseStack.Pose pose,
            VertexConsumer consumer,
            float x0, float y0, float z0,
            float x1, float y1, float z1,
            float fnx, float fny, float fnz,
            float halfWidth,
            float halfDepth,
            int r, int g, int b,
            int light
    ) {
        float dx = x1 - x0;
        float dy = y1 - y0;
        float dz = z1 - z0;
        float lenSq = dx * dx + dy * dy + dz * dz;
        if (lenSq < 1.0e-10f) {
            return;
        }
        float invLen = 1.0f / (float) Math.sqrt(lenSq);
        float tx = dx * invLen;
        float ty = dy * invLen;
        float tz = dz * invLen;

        // U = normalize(F x T), forming right-handed orthonormal basis (F, T, U)
        float ux = fny * tz - fnz * ty;
        float uy = fnz * tx - fnx * tz;
        float uz = fnx * ty - fny * tx;
        float uLenSq = ux * ux + uy * uy + uz * uz;
        if (uLenSq < 1.0e-10f) {
            return;
        }
        float invULen = 1.0f / (float) Math.sqrt(uLenSq);
        ux *= invULen;
        uy *= invULen;
        uz *= invULen;

        float wx = ux * halfWidth;
        float wy = uy * halfWidth;
        float wz = uz * halfWidth;
        float fx = fnx * halfDepth;
        float fy = fny * halfDepth;
        float fz = fnz * halfDepth;

        // 4 cross-section corners around P0 (A=-U-F, B=+U-F, C=+U+F, D=-U+F)
        float a0x = x0 - wx - fx, a0y = y0 - wy - fy, a0z = z0 - wz - fz;
        float b0x = x0 + wx - fx, b0y = y0 + wy - fy, b0z = z0 + wz - fz;
        float c0x = x0 + wx + fx, c0y = y0 + wy + fy, c0z = z0 + wz + fz;
        float d0x = x0 - wx + fx, d0y = y0 - wy + fy, d0z = z0 - wz + fz;

        // 4 cross-section corners around P1
        float a1x = x1 - wx - fx, a1y = y1 - wy - fy, a1z = z1 - wz - fz;
        float b1x = x1 + wx - fx, b1y = y1 + wy - fy, b1z = z1 + wz - fz;
        float c1x = x1 + wx + fx, c1y = y1 + wy + fy, c1z = z1 + wz + fz;
        float d1x = x1 - wx + fx, d1y = y1 - wy + fy, d1z = z1 - wz + fz;

        Matrix4f mat = pose.pose();
        // Front (+F): (D1-D0) x (C0-D0) = T x U = +F
        emitQuad(mat, pose, consumer, d0x, d0y, d0z, d1x, d1y, d1z, c1x, c1y, c1z, c0x, c0y, c0z, fnx, fny, fnz, r, g, b, light);
        // Back (-F): (B0-A0) x (A1-A0) = U x T = -F
        emitQuad(mat, pose, consumer, a0x, a0y, a0z, b0x, b0y, b0z, b1x, b1y, b1z, a1x, a1y, a1z, -fnx, -fny, -fnz, r, g, b, light);
        // Right (+U): (C1-C0) x (B0-C0) = T x (-F) = +U
        emitQuad(mat, pose, consumer, c0x, c0y, c0z, c1x, c1y, c1z, b1x, b1y, b1z, b0x, b0y, b0z, ux, uy, uz, r, g, b, light);
        // Left (-U): (A1-A0) x (D0-A0) = T x (+F) = -U
        emitQuad(mat, pose, consumer, a0x, a0y, a0z, a1x, a1y, a1z, d1x, d1y, d1z, d0x, d0y, d0z, -ux, -uy, -uz, r, g, b, light);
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
        emitQuad(mat, pose, consumer, x0, y1, z0, x0, y1, z1, x1, y1, z1, x1, y1, z0, 0, 1, 0, r, g, b, light);
        emitQuad(mat, pose, consumer, x0, y0, z1, x0, y0, z0, x1, y0, z0, x1, y0, z1, 0, -1, 0, r, g, b, light);
        emitQuad(mat, pose, consumer, x0, y0, z1, x1, y0, z1, x1, y1, z1, x0, y1, z1, 0, 0, 1, r, g, b, light);
        emitQuad(mat, pose, consumer, x1, y0, z0, x0, y0, z0, x0, y1, z0, x1, y1, z0, 0, 0, -1, r, g, b, light);
        emitQuad(mat, pose, consumer, x1, y0, z1, x1, y0, z0, x1, y1, z0, x1, y1, z1, 1, 0, 0, r, g, b, light);
        emitQuad(mat, pose, consumer, x0, y0, z0, x0, y0, z1, x0, y1, z1, x0, y1, z0, -1, 0, 0, r, g, b, light);
    }

    private static void emitQuad(
            Matrix4f mat,
            PoseStack.Pose pose,
            VertexConsumer consumer,
            float x0, float y0, float z0,
            float x1, float y1, float z1,
            float x2, float y2, float z2,
            float x3, float y3, float z3,
            float nx, float ny, float nz,
            int r, int g, int b,
            int light
    ) {
        consumer.addVertex(mat, x0, y0, z0).setColor(r, g, b, 255).setUv(0f, 0f)
                .setOverlay(OverlayTexture.NO_OVERLAY).setLight(light).setNormal(pose, nx, ny, nz);
        consumer.addVertex(mat, x1, y1, z1).setColor(r, g, b, 255).setUv(1f, 0f)
                .setOverlay(OverlayTexture.NO_OVERLAY).setLight(light).setNormal(pose, nx, ny, nz);
        consumer.addVertex(mat, x2, y2, z2).setColor(r, g, b, 255).setUv(1f, 1f)
                .setOverlay(OverlayTexture.NO_OVERLAY).setLight(light).setNormal(pose, nx, ny, nz);
        consumer.addVertex(mat, x3, y3, z3).setColor(r, g, b, 255).setUv(0f, 1f)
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
