package com.latexcraft.v3.client.goo;

import com.latexcraft.client.fbx.FbxSkinsBridge;
import com.latexcraft.client.fbx.polish.FbxPolishHooks;
import com.latexcraft.v2.LatexV2Contracts;
import com.latexcraft.v2.client.fx.GooCoatingRenderLayer;
import com.mojang.blaze3d.ProjectionType;
import com.mojang.blaze3d.systems.RenderSystem;
import com.mojang.blaze3d.vertex.PoseStack;
import com.mojang.blaze3d.vertex.VertexConsumer;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import net.minecraft.client.Minecraft;
import net.minecraft.client.model.EntityModel;
import net.minecraft.client.model.player.PlayerModel;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.entity.LivingEntityRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.RenderLayer;
import net.minecraft.client.renderer.entity.state.AvatarRenderState;
import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.resources.Identifier;
import net.minecraft.util.LightCoordsUtil;
import org.joml.Matrix3f;
import org.joml.Matrix4f;

/**
 * Dedicated FBXCraft ({@code fbxskins}) goo coating {@link RenderLayer}.
 *
 * <p><strong>Why this class name contains {@code Halo}:</strong> {@code fbxskins}'s
 * {@code LivingEntityRendererMixin} filters out modded body-shaped layers via
 * {@code SkinRenderer.isModdedLayerNameCompatible(String)} whenever an FBX avatar replaces the
 * vanilla body. Including {@code Halo} (and zero denied tokens) allows {@code fbxskins} to execute
 * this layer natively on every FBX player (Callie, Zae, custom FBX skins) AND every
 * {@code FbxEntityApi} NPC without touching any {@code fbxskins} mixins!
 *
 * <p>Renders two synergistic passes strictly synced to the live FBX skeleton pose:
 * <ol>
 *   <li><strong>Skinned Normal-Extruded Glossy Goo Shell:</strong> Skins the avatar's actual
 *       opaque mesh parts using the frame's live {@code SkinPose.matrices} + blink/mouth
 *       blendshapes, extrudes along surface normals ({@code 4.2..10.5 mm}), applies continuous
 *       body-space downward-scrolling drip UVs (zero UV seams across arbitrary FBX UV maps!), and
 *       shades with Blinn-Phong + Fresnel wet specular in Vanilla Vulkan or LabPBR smooth-normal
 *       TRIANGLES + additive emissive under Bliss Vulkan ({@code F8}) shaders.</li>
 *   <li><strong>Bone-Anchored 3D Dripping Goo Ribbons:</strong> Crossed 3D hanging viscous tendrils
 *       &amp; falling droplets anchored directly to the avatar's live posed torso, hips, arms,
 *       hands, thighs, and head bones scaled to the avatar's actual height.</li>
 * </ol>
 */
public final class FbxGooHaloLayer<
        S extends LivingEntityRenderState,
        M extends EntityModel<? super S>>
        extends RenderLayer<S, M> {

    /** Bone anchor priority order for 3D hanging goo ribbons on FBX skeletons. */
    private static final int[] RIBBON_BONE_ROLES = {
            FbxGooReflectionBridge.ROLE_CHEST,
            FbxGooReflectionBridge.ROLE_HIPS,
            FbxGooReflectionBridge.ROLE_LEFT_UPPER_ARM,
            FbxGooReflectionBridge.ROLE_RIGHT_UPPER_ARM,
            FbxGooReflectionBridge.ROLE_LEFT_HAND,
            FbxGooReflectionBridge.ROLE_RIGHT_HAND,
            FbxGooReflectionBridge.ROLE_LEFT_UPPER_LEG,
            FbxGooReflectionBridge.ROLE_RIGHT_UPPER_LEG,
            FbxGooReflectionBridge.ROLE_HEAD,
            FbxGooReflectionBridge.ROLE_SPINE
    };

    /** Subtle outward offset (meters, -Z forward, +Y down) per ribbon slot so drips hang off skin cleanly. */
    private static final float[] RIBBON_OFFSETS_XYZ = {
            0.00f,  0.04f, -0.11f,  // CHEST front
            0.00f,  0.03f,  0.11f,  // HIPS rear/side
            0.06f,  0.04f, -0.02f,  // LEFT_UPPER_ARM
           -0.06f,  0.04f, -0.02f,  // RIGHT_UPPER_ARM
            0.02f,  0.02f, -0.02f,  // LEFT_HAND
           -0.02f,  0.02f, -0.02f,  // RIGHT_HAND
            0.04f,  0.08f, -0.06f,  // LEFT_UPPER_LEG
           -0.04f,  0.08f, -0.06f,  // RIGHT_UPPER_LEG
            0.05f,  0.02f, -0.09f,  // HEAD cheek/jaw
           -0.05f,  0.05f, -0.09f   // SPINE lower rib
    };

    // Pooled draw-call objects + reusable render-thread skinning scratch arrays (zero GC churn)
    private static final ArrayList<FbxGooShellDrawCall> SHELL_POOL = new ArrayList<>(16);
    private static int shellPoolCursor;
    private static float[] posMatScratch = new float[0];
    private static float[] normMatScratch = new float[0];
    private static float[] skinnedVertsScratch = new float[0];

    private final float[] ribbonAnchorsScratch = new float[GooDripRibbonRenderer.MAX_ANCHORS * 3];
    private final FbxGooReflectionBridge.MutableSnapshot snapshotScratch = new FbxGooReflectionBridge.MutableSnapshot();

    public FbxGooHaloLayer(RenderLayerParent<S, M> parent) {
        super(parent);
    }

    /** Resets pooled draw-call references at frame start. */
    public static void beginFrame() {
        for (int i = 0; i < shellPoolCursor; i++) {
            SHELL_POOL.get(i).clear();
        }
        shellPoolCursor = 0;
    }

    /** Releases pool and scratch arrays on disconnect / reload. */
    public static void clearBuffers() {
        SHELL_POOL.clear();
        shellPoolCursor = 0;
        posMatScratch = new float[0];
        normMatScratch = new float[0];
        skinnedVertsScratch = new float[0];
    }

    @Override
    public void submit(
            PoseStack poseStack,
            SubmitNodeCollector collector,
            int packedLight,
            S state,
            float yRot,
            float xRot
    ) {
        if (state.isInvisible && state.isInvisibleToPlayer) {
            return;
        }
        if (!FbxGooReflectionBridge.isAvailable()) {
            return;
        }
        if (!(state instanceof AvatarRenderState avatarState)) {
            return;
        }
        if (!(getParentModel() instanceof PlayerModel playerModel)) {
            return;
        }

        GooCoatingProfile profile = state.getRenderData(GooCoatingRenderLayer.V3_PROFILE_KEY);
        if (profile == null || !profile.isVisible()) {
            return;
        }

        if (FbxSkinsBridge.isIrisShadowPass()
                || FbxGooReflectionBridge.isIrisShadowPass()
                || FbxPolishHooks.shouldSkipShadowPass()) {
            return;
        }

        boolean guiPaperdoll = isGuiPaperdoll(avatarState);
        if (!FbxGooReflectionBridge.fillAvatarMesh(avatarState, playerModel, guiPaperdoll, snapshotScratch)) {
            return;
        }
        FbxGooReflectionBridge.CachedModelMeta meta = snapshotScratch.meta;
        float[] boneMatrices = snapshotScratch.boneMatrices;
        if (meta == null || boneMatrices == null || !snapshotScratch.replacesBody || snapshotScratch.occluded) {
            return;
        }

        // Record actual FBX avatar height for limb-accurate dripping goo particles (zero steady-state boxing)
        FbxGooReflectionBridge.recordAvatarHeight(avatarState.id, meta.avatarHeight());

        boolean hideHeadFp = !guiPaperdoll && isLocalFirstPerson(avatarState, snapshotScratch.firstPersonAnimated);
        boolean irisTriangles = !guiPaperdoll && FbxGooReflectionBridge.useIrisTrianglePipelines();
        int overlay = LivingEntityRenderer.getOverlayCoords(state, 0.0f);
        float timeSeconds = state.ageInTicks / (float) LatexV2Contracts.TICKS_PER_SECOND;
        float vScroll = GooCoatingProfile.computeVerticalScroll(timeSeconds, profile.scrollSpeed());
        float uDrift = (float) Math.sin(timeSeconds * 0.65) * 0.045f;

        // Pass A: Real skinned normal-extruded glossy goo shell directly over the FBX avatar mesh
        // Skip dense full-mesh shell only at far LOD (>= 2) beyond ~32 blocks while keeping ribbons
        if (snapshotScratch.lodLevel < 2 && profile.hasShell()) {
            Identifier baseTex = GooCoatingTextures.baseFor(profile.variant());
            RenderType shellType = irisTriangles
                    ? FbxGooReflectionBridge.getIrisTranslucent(baseTex)
                    : null;
            boolean emitTris = shellType != null;
            if (shellType == null) {
                shellType = GooCoatingTextures.vanillaShellType(profile.variant());
            }

            float bodyExtrude = GooCoatingProfile.computeFbxExtrusion(
                    profile.variant(), profile.intensity(), profile.amplifier(), false);
            float headExtrude = GooCoatingProfile.computeFbxExtrusion(
                    profile.variant(), profile.intensity(), profile.amplifier(), true);

            FbxGooShellDrawCall shellCall = borrowShellCall();
            shellCall.set(
                    meta,
                    boneMatrices,
                    snapshotScratch.blink,
                    snapshotScratch.mouth,
                    profile.shellColorArgb(),
                    profile.variant().isEmissive() ? 0.55f : 1.0f,
                    bodyExtrude,
                    headExtrude,
                    uDrift,
                    vScroll,
                    packedLight,
                    overlay,
                    hideHeadFp,
                    emitTris,
                    !irisTriangles
            );
            collector.order(11).submitCustomGeometry(poseStack, shellType, shellCall);

            // Secondary glowing emissive / iridescent shimmer pass (molten lava veins, bioluminescent glow, rubberscreen)
            if (profile.hasEmissivePass()) {
                Identifier emTex = GooCoatingTextures.emissiveFor(profile.variant());
                RenderType emType = irisTriangles
                        ? FbxGooReflectionBridge.getIrisEmissive(emTex)
                        : null;
                boolean emTris = emType != null;
                if (emType == null) {
                    emType = GooCoatingTextures.vanillaEmissiveType(profile.variant());
                }

                float emScroll = GooCoatingProfile.computeVerticalScroll(timeSeconds, profile.scrollSpeed() * 1.32f);
                FbxGooShellDrawCall emCall = borrowShellCall();
                emCall.set(
                        meta,
                        boneMatrices,
                        snapshotScratch.blink,
                        snapshotScratch.mouth,
                        profile.emissiveColorArgb(),
                        0.0f,
                        bodyExtrude + 0.0018f,
                        headExtrude + 0.0010f,
                        -uDrift * 1.3f,
                        emScroll,
                        LightCoordsUtil.FULL_BRIGHT,
                        overlay,
                        hideHeadFp,
                        emTris,
                        false
                );
                collector.order(12).submitCustomGeometry(poseStack, emType, emCall);
            }
        }

        // Pass B: 3D dripping goo ribbons anchored to live FBX skeleton bones & real avatar height
        if (profile.hasRibbons()) {
            int wanted = profile.ribbonCount();
            int anchorCount = populateBoneRibbonAnchors(meta, boneMatrices, hideHeadFp, wanted, ribbonAnchorsScratch);
            if (anchorCount > 0) {
                float heightScale = Math.max(0.55f, Math.min(1.65f, meta.avatarHeight() / 1.75f));
                RenderType irisRibbon = irisTriangles
                        ? FbxGooReflectionBridge.getIrisTranslucent(GooCoatingTextures.RIBBON)
                        : null;
                RenderType irisEmRibbon = (irisTriangles && profile.variant().isEmissive())
                        ? FbxGooReflectionBridge.getIrisEmissive(GooCoatingTextures.RIBBON)
                        : null;
                GooDripRibbonRenderer.submitRibbons(
                        poseStack,
                        collector,
                        ribbonAnchorsScratch,
                        anchorCount,
                        heightScale,
                        profile,
                        timeSeconds,
                        packedLight,
                        overlay,
                        irisRibbon != null,
                        irisRibbon,
                        irisEmRibbon
                );
            }
        }
        snapshotScratch.clear();
    }

    /**
     * Populates up to {@code maxCount} live posed bone anchor coordinates in {@code SkinModel}
     * space ({@code +Y} down, {@code -Z} forward) directly from {@code snapshot}'s bone matrices.
     */
    static int populateBoneRibbonAnchors(
            FbxGooReflectionBridge.AvatarMeshSnapshot snapshot,
            boolean hideHead,
            int maxCount,
            float[] outXyz
    ) {
        return populateBoneRibbonAnchors(snapshot.meta(), snapshot.boneMatrices(), hideHead, maxCount, outXyz);
    }

    /** Zero-allocation overload populating live posed bone anchor coordinates from cached meta &amp; matrices. */
    static int populateBoneRibbonAnchors(
            FbxGooReflectionBridge.CachedModelMeta meta,
            float[] matrices,
            boolean hideHead,
            int maxCount,
            float[] outXyz
    ) {
        float[] pivots = meta.pivots();
        int[] roles = meta.roles();
        int boneCount = meta.boneCount();
        int limit = Math.min(maxCount, Math.min(RIBBON_BONE_ROLES.length, outXyz.length / 3));
        float heightRatio = Math.max(0.55f, Math.min(1.65f, meta.avatarHeight() / 1.75f));

        int out = 0;
        for (int i = 0; i < RIBBON_BONE_ROLES.length && out < limit; i++) {
            int role = RIBBON_BONE_ROLES[i];
            if (hideHead && role == FbxGooReflectionBridge.ROLE_HEAD) {
                continue;
            }
            if (role >= roles.length) {
                continue;
            }
            int bone = roles[role];
            if (bone < 0 || bone >= boneCount || (bone + 1) * 12 > matrices.length || (bone + 1) * 3 > pivots.length) {
                continue;
            }
            float rx = pivots[bone * 3] + RIBBON_OFFSETS_XYZ[i * 3] * heightRatio;
            float ry = pivots[bone * 3 + 1] + RIBBON_OFFSETS_XYZ[i * 3 + 1] * heightRatio;
            float rz = pivots[bone * 3 + 2] + RIBBON_OFFSETS_XYZ[i * 3 + 2] * heightRatio;

            int bi = bone * 12;
            float px = matrices[bi] * rx + matrices[bi + 3] * ry + matrices[bi + 6] * rz + matrices[bi + 9];
            float py = matrices[bi + 1] * rx + matrices[bi + 4] * ry + matrices[bi + 7] * rz + matrices[bi + 10];
            float pz = matrices[bi + 2] * rx + matrices[bi + 5] * ry + matrices[bi + 8] * rz + matrices[bi + 11];
            if (!Float.isFinite(px) || !Float.isFinite(py) || !Float.isFinite(pz)) {
                continue;
            }
            outXyz[out * 3] = px;
            outXyz[out * 3 + 1] = py;
            outXyz[out * 3 + 2] = pz;
            out++;
        }
        return out;
    }

    private static FbxGooShellDrawCall borrowShellCall() {
        if (shellPoolCursor < SHELL_POOL.size()) {
            return SHELL_POOL.get(shellPoolCursor++);
        }
        FbxGooShellDrawCall call = new FbxGooShellDrawCall();
        SHELL_POOL.add(call);
        shellPoolCursor++;
        return call;
    }

    private static boolean isGuiPaperdoll(AvatarRenderState state) {
        if (RenderSystem.getProjectionType() == ProjectionType.ORTHOGRAPHIC) {
            return true;
        }
        return state.x == 0.0 && state.y == 0.0 && state.z == 0.0 && state.distanceToCameraSq == 0.0;
    }

    private static boolean isLocalFirstPerson(AvatarRenderState state, boolean firstPersonAnimated) {
        Minecraft mc = Minecraft.getInstance();
        if (mc == null || mc.player == null || state.id != mc.player.getId()) {
            return false;
        }
        return mc.options.getCameraType().isFirstPerson() || firstPersonAnimated;
    }

    /**
     * Pooled zero-alloc {@link SubmitNodeCollector.CustomGeometryRenderer} skinning the avatar's
     * opaque mesh into an extruded, scrolling-drip glossy goo shell.
     */
    private static final class FbxGooShellDrawCall implements SubmitNodeCollector.CustomGeometryRenderer {
        private FbxGooReflectionBridge.CachedModelMeta meta;
        private float[] boneMatrices;
        private float blink;
        private float mouth;
        private int tintArgb;
        private float glossStrength;
        private float bodyExtrusion;
        private float headExtrusion;
        private float uDrift;
        private float vScroll;
        private int light;
        private int overlay;
        private boolean skipHeadBones;
        private boolean triangles;
        private boolean vanillaBlinnPhong;

        void set(
                FbxGooReflectionBridge.CachedModelMeta meta,
                float[] boneMatrices,
                float blink,
                float mouth,
                int tintArgb,
                float glossStrength,
                float bodyExtrusion,
                float headExtrusion,
                float uDrift,
                float vScroll,
                int light,
                int overlay,
                boolean skipHeadBones,
                boolean triangles,
                boolean vanillaBlinnPhong
        ) {
            this.meta = meta;
            this.boneMatrices = boneMatrices;
            this.blink = blink;
            this.mouth = mouth;
            this.tintArgb = tintArgb;
            this.glossStrength = glossStrength;
            this.bodyExtrusion = bodyExtrusion;
            this.headExtrusion = headExtrusion;
            this.uDrift = uDrift;
            this.vScroll = vScroll;
            this.light = light;
            this.overlay = overlay;
            this.skipHeadBones = skipHeadBones;
            this.triangles = triangles;
            this.vanillaBlinnPhong = vanillaBlinnPhong;
        }

        void clear() {
            this.meta = null;
            this.boneMatrices = null;
        }

        @Override
        public void render(PoseStack.Pose pose, VertexConsumer consumer) {
            FbxGooReflectionBridge.CachedModelMeta localMeta = this.meta;
            float[] boneMats = this.boneMatrices;
            if (localMeta == null || boneMats == null) {
                return;
            }
            int boneCount = localMeta.boneCount();
            if (boneCount <= 0 || boneMats.length < boneCount * 12) {
                return;
            }

            if (posMatScratch.length < boneCount * 12) {
                posMatScratch = new float[boneCount * 12];
            }
            if (normMatScratch.length < boneCount * 9) {
                normMatScratch = new float[boneCount * 9];
            }

            Matrix4f poseMat = pose.pose();
            Matrix3f normMat = pose.normal();
            premultiplyBonesSafe(boneMats, boneCount, poseMat, normMat, posMatScratch, normMatScratch);

            // Preserve proportional extrusion across GUI paperdoll and custom avatar scales
            float unitScale = (float) Math.sqrt(
                    poseMat.m00() * poseMat.m00()
                            + poseMat.m01() * poseMat.m01()
                            + poseMat.m02() * poseMat.m02()
            );
            if (!Float.isFinite(unitScale) || unitScale < 1.0e-4f) {
                unitScale = 1.0f;
            }
            float scaledBodyExt = bodyExtrusion * unitScale;
            float scaledHeadExt = headExtrusion * unitScale;

            float[] src = localMeta.vertices();
            short[] bIdx = localMeta.boneIndices();
            float[] bW = localMeta.boneWeights();
            boolean[] headBones = localMeta.headSubtreeBones();
            int[] blinkVerts = localMeta.blinkVertices();
            float[] blinkOffs = localMeta.blinkOffsets();
            int[] mouthVerts = localMeta.mouthVertices();
            float[] mouthOffs = localMeta.mouthOffsets();
            float blink = this.blink;
            float mouth = this.mouth;

            int baseA = (tintArgb >>> 24) & 0xFF;
            int baseR = (tintArgb >>> 16) & 0xFF;
            int baseG = (tintArgb >>> 8) & 0xFF;
            int baseB = tintArgb & 0xFF;
            boolean applyGloss = vanillaBlinnPhong && glossStrength > 0.02f;

            // Key light half-vector in view space for crisp wet latex specular sheen (Vanilla Vulkan)
            final float hx = 0.28f;
            final float hy = 0.72f;
            final float hz = 0.635f;

            List<FbxGooReflectionBridge.PartSlice> parts = localMeta.opaqueParts();
            for (int p = 0; p < parts.size(); p++) {
                FbxGooReflectionBridge.PartSlice part = parts.get(p);
                int first = part.firstVertex();
                int count = part.vertexCount();
                int[] quads = part.quads();
                if (count <= 0 || quads.length < 4) {
                    continue;
                }

                // Stride = 8 floats per vertex: px, py, pz, nx, ny, nz, u, v
                if (skinnedVertsScratch.length < count * 8) {
                    skinnedVertsScratch = new float[count * 8];
                }

                int lid = (blink == 0.0f || blinkVerts.length == 0)
                        ? blinkVerts.length
                        : Arrays.binarySearch(blinkVerts, first);
                if (lid < 0) lid = ~lid;
                int nextLid = lid < blinkVerts.length ? blinkVerts[lid] : -1;

                int lip = (mouth == 0.0f || mouthVerts.length == 0)
                        ? mouthVerts.length
                        : Arrays.binarySearch(mouthVerts, first);
                if (lip < 0) lip = ~lip;
                int nextLip = lip < mouthVerts.length ? mouthVerts[lip] : -1;

                for (int local = 0; local < count; local++) {
                    int vi = first + local;
                    int vo = vi * 8;
                    int io = vi * 4;
                    float vx = src[vo];
                    float vy = src[vo + 1];
                    float vz = src[vo + 2];
                    if (vi == nextLid) {
                        vx += blinkOffs[lid * 3] * blink;
                        vy += blinkOffs[lid * 3 + 1] * blink;
                        vz += blinkOffs[lid * 3 + 2] * blink;
                        nextLid = ++lid < blinkVerts.length ? blinkVerts[lid] : -1;
                    }
                    if (vi == nextLip) {
                        vx += mouthOffs[lip * 3] * mouth;
                        vy += mouthOffs[lip * 3 + 1] * mouth;
                        vz += mouthOffs[lip * 3 + 2] * mouth;
                        nextLip = ++lip < mouthVerts.length ? mouthVerts[lip] : -1;
                    }
                    float nx = src[vo + 3];
                    float ny = src[vo + 4];
                    float nz = src[vo + 5];

                    float px = 0.0f, py = 0.0f, pz = 0.0f;
                    float tnx = 0.0f, tny = 0.0f, tnz = 0.0f;

                    float w0 = bW[io];
                    float w1 = bW[io + 1];
                    int primaryBone = bIdx[io] & 0xFFFF;
                    if (primaryBone >= boneCount) {
                        primaryBone = 0;
                    }

                    if (w1 == 0.0f) {
                        int pm = primaryBone * 12;
                        int nm = primaryBone * 9;
                        px = posMatScratch[pm] * vx + posMatScratch[pm + 3] * vy + posMatScratch[pm + 6] * vz + posMatScratch[pm + 9];
                        py = posMatScratch[pm + 1] * vx + posMatScratch[pm + 4] * vy + posMatScratch[pm + 7] * vz + posMatScratch[pm + 10];
                        pz = posMatScratch[pm + 2] * vx + posMatScratch[pm + 5] * vy + posMatScratch[pm + 8] * vz + posMatScratch[pm + 11];
                        tnx = normMatScratch[nm] * nx + normMatScratch[nm + 3] * ny + normMatScratch[nm + 6] * nz;
                        tny = normMatScratch[nm + 1] * nx + normMatScratch[nm + 4] * ny + normMatScratch[nm + 7] * nz;
                        tnz = normMatScratch[nm + 2] * nx + normMatScratch[nm + 5] * ny + normMatScratch[nm + 8] * nz;
                    } else {
                        for (int k = 0; k < 4; k++) {
                            float w = bW[io + k];
                            if (w <= 0.0f) {
                                continue;
                            }
                            int b = bIdx[io + k] & 0xFFFF;
                            if (b >= boneCount) {
                                b = 0;
                            }
                            int pm = b * 12;
                            int nm = b * 9;
                            px += w * (posMatScratch[pm] * vx + posMatScratch[pm + 3] * vy + posMatScratch[pm + 6] * vz + posMatScratch[pm + 9]);
                            py += w * (posMatScratch[pm + 1] * vx + posMatScratch[pm + 4] * vy + posMatScratch[pm + 7] * vz + posMatScratch[pm + 10]);
                            pz += w * (posMatScratch[pm + 2] * vx + posMatScratch[pm + 5] * vy + posMatScratch[pm + 8] * vz + posMatScratch[pm + 11]);
                            tnx += w * (normMatScratch[nm] * nx + normMatScratch[nm + 3] * ny + normMatScratch[nm + 6] * nz);
                            tny += w * (normMatScratch[nm + 1] * nx + normMatScratch[nm + 4] * ny + normMatScratch[nm + 7] * nz);
                            tnz += w * (normMatScratch[nm + 2] * nx + normMatScratch[nm + 5] * ny + normMatScratch[nm + 8] * nz);
                        }
                    }

                    float nLen = (float) Math.sqrt(tnx * tnx + tny * tny + tnz * tnz);
                    if (nLen > 1.0e-5f) {
                        float inv = 1.0f / nLen;
                        tnx *= inv;
                        tny *= inv;
                        tnz *= inv;
                    } else {
                        tnx = 0.0f;
                        tny = 1.0f;
                        tnz = 0.0f;
                    }

                    boolean isHead = primaryBone < headBones.length && headBones[primaryBone];
                    float ext = isHead ? scaledHeadExt : scaledBodyExt;

                    int so = local * 8;
                    skinnedVertsScratch[so] = px + tnx * ext;
                    skinnedVertsScratch[so + 1] = py + tny * ext;
                    skinnedVertsScratch[so + 2] = pz + tnz * ext;
                    skinnedVertsScratch[so + 3] = tnx;
                    skinnedVertsScratch[so + 4] = tny;
                    skinnedVertsScratch[so + 5] = tnz;
                    // Continuous seam-free downward-scrolling drip UV in rest body space (+Y down!)
                    skinnedVertsScratch[so + 6] = vx * 1.55f + vz * 1.25f + uDrift;
                    skinnedVertsScratch[so + 7] = vy * 2.25f - vScroll;
                }

                if (triangles) {
                    for (int i = 0; i + 3 < quads.length; i += 4) {
                        int q0 = quads[i], q1 = quads[i + 1], q2 = quads[i + 2], q3 = quads[i + 3];
                        if (skipHeadBones && isHeadQuad(bIdx, headBones, q0, q1, q2, q3)) {
                            continue;
                        }
                        emitShellVertex(consumer, first, count, q0, baseA, baseR, baseG, baseB, applyGloss, glossStrength, hx, hy, hz, overlay, light);
                        emitShellVertex(consumer, first, count, q1, baseA, baseR, baseG, baseB, applyGloss, glossStrength, hx, hy, hz, overlay, light);
                        emitShellVertex(consumer, first, count, q2, baseA, baseR, baseG, baseB, applyGloss, glossStrength, hx, hy, hz, overlay, light);
                        if (q2 != q3 && q0 != q3 && q1 != q3) {
                            emitShellVertex(consumer, first, count, q0, baseA, baseR, baseG, baseB, applyGloss, glossStrength, hx, hy, hz, overlay, light);
                            emitShellVertex(consumer, first, count, q2, baseA, baseR, baseG, baseB, applyGloss, glossStrength, hx, hy, hz, overlay, light);
                            emitShellVertex(consumer, first, count, q3, baseA, baseR, baseG, baseB, applyGloss, glossStrength, hx, hy, hz, overlay, light);
                        }
                    }
                } else {
                    for (int i = 0; i + 3 < quads.length; i += 4) {
                        int q0 = quads[i], q1 = quads[i + 1], q2 = quads[i + 2], q3 = quads[i + 3];
                        if (skipHeadBones && isHeadQuad(bIdx, headBones, q0, q1, q2, q3)) {
                            continue;
                        }
                        emitShellVertex(consumer, first, count, q0, baseA, baseR, baseG, baseB, applyGloss, glossStrength, hx, hy, hz, overlay, light);
                        emitShellVertex(consumer, first, count, q1, baseA, baseR, baseG, baseB, applyGloss, glossStrength, hx, hy, hz, overlay, light);
                        emitShellVertex(consumer, first, count, q2, baseA, baseR, baseG, baseB, applyGloss, glossStrength, hx, hy, hz, overlay, light);
                        emitShellVertex(consumer, first, count, q3, baseA, baseR, baseG, baseB, applyGloss, glossStrength, hx, hy, hz, overlay, light);
                    }
                }
            }
        }
    }

    private static boolean isHeadQuad(short[] bIdx, boolean[] headBones, int q0, int q1, int q2, int q3) {
        return isHeadVert(bIdx, headBones, q0)
                || isHeadVert(bIdx, headBones, q1)
                || isHeadVert(bIdx, headBones, q2)
                || isHeadVert(bIdx, headBones, q3);
    }

    private static boolean isHeadVert(short[] bIdx, boolean[] headBones, int q) {
        int io = q * 4;
        if (io < 0 || io >= bIdx.length) {
            return false;
        }
        int b = bIdx[io] & 0xFFFF;
        return b < headBones.length && headBones[b];
    }

    private static void emitShellVertex(
            VertexConsumer consumer,
            int first,
            int count,
            int vi,
            int baseA, int baseR, int baseG, int baseB,
            boolean applyGloss,
            float glossStrength,
            float hx, float hy, float hz,
            int overlay,
            int light
    ) {
        int local = vi - first;
        if (local < 0 || local >= count) {
            return;
        }
        int so = local * 8;
        float px = skinnedVertsScratch[so];
        float py = skinnedVertsScratch[so + 1];
        float pz = skinnedVertsScratch[so + 2];
        float tnx = skinnedVertsScratch[so + 3];
        float tny = skinnedVertsScratch[so + 4];
        float tnz = skinnedVertsScratch[so + 5];
        float u = skinnedVertsScratch[so + 6];
        float v = skinnedVertsScratch[so + 7];

        int argb;
        if (applyGloss) {
            float ndoth = Math.max(0.0f, tnx * hx + tny * hy + tnz * hz);
            float spec = ndoth * ndoth;
            spec *= spec;
            spec *= spec; // pow 8
            spec *= spec; // pow 16
            float fresnel = 1.0f - Math.min(1.0f, Math.abs(tnz));
            fresnel = fresnel * fresnel * 0.18f;
            float boost = Math.min(0.70f, (spec * 0.58f + fresnel) * glossStrength);
            int r = Math.min(255, baseR + Math.round((255 - baseR) * boost));
            int g = Math.min(255, baseG + Math.round((255 - baseG) * boost));
            int b = Math.min(255, baseB + Math.round((255 - baseB) * boost));
            argb = (baseA << 24) | (r << 16) | (g << 8) | b;
        } else {
            argb = (baseA << 24) | (baseR << 16) | (baseG << 8) | baseB;
        }

        consumer.addVertex(px, py, pz, argb, u, v, overlay, light, tnx, tny, tnz);
    }

    /**
     * Pure-Java bone matrix premultiplication matching {@code SkinFeatureRenderer.premultiplyBones}:
     * computes {@code pose * bone} (3x4) and unit-RMS cofactor {@code normal * (bone^-1)^T} (3x3)
     * with NaN/singular-bone safety (no dependency on {@code dev.fbxskins.*}).
     */
    static void premultiplyBonesSafe(
            float[] bones,
            int boneCount,
            Matrix4f pose,
            Matrix3f normal,
            float[] outPosMat,
            float[] outNormMat
    ) {
        float p00 = pose.m00(), p01 = pose.m01(), p02 = pose.m02();
        float p10 = pose.m10(), p11 = pose.m11(), p12 = pose.m12();
        float p20 = pose.m20(), p21 = pose.m21(), p22 = pose.m22();
        float p30 = pose.m30(), p31 = pose.m31(), p32 = pose.m32();

        float n00 = normal.m00(), n01 = normal.m01(), n02 = normal.m02();
        float n10 = normal.m10(), n11 = normal.m11(), n12 = normal.m12();
        float n20 = normal.m20(), n21 = normal.m21(), n22 = normal.m22();

        double nFnSq = (double) n00 * n00 + (double) n01 * n01 + (double) n02 * n02
                + (double) n10 * n10 + (double) n11 * n11 + (double) n12 * n12
                + (double) n20 * n20 + (double) n21 * n21 + (double) n22 * n22;
        if (Double.isFinite(nFnSq) && nFnSq > 1e-24 && Math.abs(nFnSq - 3.0) > 1e-4) {
            float ns = (float) Math.sqrt(3.0 / nFnSq);
            n00 *= ns; n01 *= ns; n02 *= ns;
            n10 *= ns; n11 *= ns; n12 *= ns;
            n20 *= ns; n21 *= ns; n22 *= ns;
        }

        for (int b = 0; b < boneCount; b++) {
            int bi = b * 12;
            float b00 = bones[bi],     b01 = bones[bi + 1], b02 = bones[bi + 2];
            float b10 = bones[bi + 3], b11 = bones[bi + 4], b12 = bones[bi + 5];
            float b20 = bones[bi + 6], b21 = bones[bi + 7], b22 = bones[bi + 8];
            float b30 = bones[bi + 9], b31 = bones[bi + 10], b32 = bones[bi + 11];

            outPosMat[bi]      = p00 * b00 + p10 * b01 + p20 * b02;
            outPosMat[bi + 1]  = p01 * b00 + p11 * b01 + p21 * b02;
            outPosMat[bi + 2]  = p02 * b00 + p12 * b01 + p22 * b02;
            outPosMat[bi + 3]  = p00 * b10 + p10 * b11 + p20 * b12;
            outPosMat[bi + 4]  = p01 * b10 + p11 * b11 + p21 * b12;
            outPosMat[bi + 5]  = p02 * b10 + p12 * b11 + p22 * b12;
            outPosMat[bi + 6]  = p00 * b20 + p10 * b21 + p20 * b22;
            outPosMat[bi + 7]  = p01 * b20 + p11 * b21 + p21 * b22;
            outPosMat[bi + 8]  = p02 * b20 + p12 * b21 + p22 * b22;
            outPosMat[bi + 9]  = p00 * b30 + p10 * b31 + p20 * b32 + p30;
            outPosMat[bi + 10] = p01 * b30 + p11 * b31 + p21 * b32 + p31;
            outPosMat[bi + 11] = p02 * b30 + p12 * b31 + p22 * b32 + p32;

            float c00 = b11 * b22 - b12 * b21;
            float c01 = b12 * b20 - b10 * b22;
            float c02 = b10 * b21 - b11 * b20;
            float c10 = b21 * b02 - b22 * b01;
            float c11 = b22 * b00 - b20 * b02;
            float c12 = b20 * b01 - b21 * b00;
            float c20 = b01 * b12 - b02 * b11;
            float c21 = b02 * b10 - b00 * b12;
            float c22 = b00 * b11 - b01 * b10;
            double det = (double) b00 * c00 + (double) b01 * c01 + (double) b02 * c02;
            double cFnSq = (double) c00 * c00 + (double) c01 * c01 + (double) c02 * c02
                    + (double) c10 * c10 + (double) c11 * c11 + (double) c12 * c12
                    + (double) c20 * c20 + (double) c21 * c21 + (double) c22 * c22;

            float bn00, bn01, bn02, bn10, bn11, bn12, bn20, bn21, bn22;
            if (Double.isFinite(det) && Math.abs(det) > 1e-24 && Double.isFinite(cFnSq) && cFnSq > 1e-30) {
                float s = (det >= 0.0 ? 1.0f : -1.0f) * (float) Math.sqrt(3.0 / cFnSq);
                bn00 = c00 * s; bn01 = c01 * s; bn02 = c02 * s;
                bn10 = c10 * s; bn11 = c11 * s; bn12 = c12 * s;
                bn20 = c20 * s; bn21 = c21 * s; bn22 = c22 * s;
            } else {
                bn00 = b00; bn01 = b01; bn02 = b02;
                bn10 = b10; bn11 = b11; bn12 = b12;
                bn20 = b20; bn21 = b21; bn22 = b22;
            }

            int ni = b * 9;
            outNormMat[ni]     = n00 * bn00 + n10 * bn01 + n20 * bn02;
            outNormMat[ni + 1] = n01 * bn00 + n11 * bn01 + n21 * bn02;
            outNormMat[ni + 2] = n02 * bn00 + n12 * bn01 + n22 * bn02;
            outNormMat[ni + 3] = n00 * bn10 + n10 * bn11 + n20 * bn12;
            outNormMat[ni + 4] = n01 * bn10 + n11 * bn11 + n21 * bn12;
            outNormMat[ni + 5] = n02 * bn10 + n12 * bn11 + n22 * bn12;
            outNormMat[ni + 6] = n00 * bn20 + n10 * bn21 + n20 * bn22;
            outNormMat[ni + 7] = n01 * bn20 + n11 * bn21 + n21 * bn22;
            outNormMat[ni + 8] = n02 * bn20 + n12 * bn21 + n22 * bn22;
        }
    }
}
