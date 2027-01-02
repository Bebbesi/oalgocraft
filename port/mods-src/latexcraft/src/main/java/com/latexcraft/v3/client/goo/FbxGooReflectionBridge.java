package com.latexcraft.v3.client.goo;

import com.latexcraft.LatexCraft;
import com.latexcraft.ModIds;
import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;
import java.util.Map;
import java.util.WeakHashMap;
import java.util.concurrent.ConcurrentHashMap;
import net.minecraft.client.model.player.PlayerModel;
import net.minecraft.client.renderer.entity.state.AvatarRenderState;
import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.resources.Identifier;
import net.minecraft.util.context.ContextKey;
import net.neoforged.fml.ModList;
import org.jetbrains.annotations.Nullable;

/**
 * Pure-reflection optional bridge connecting V3 goo coating rendering to {@code dev.fbxskins.*}
 * ({@code fbxskins} / FBXCraft) with ZERO compile-time {@code dev.fbxskins.*} imports.
 *
 * <p>Degrades gracefully with ZERO exceptions and ZERO classloading errors when {@code fbxskins} is
 * absent, when running in headless JUnit tests, or when rendering a vanilla (non-FBX) player.
 */
public final class FbxGooReflectionBridge {
    /** Canonical Role ordinals mirroring {@code dev.fbxskins.model.Role} 1:1. */
    public static final int ROLE_HIPS = 0;
    public static final int ROLE_SPINE = 1;
    public static final int ROLE_NECK = 2;
    public static final int ROLE_HEAD = 3;
    public static final int ROLE_LEFT_UPPER_ARM = 4;
    public static final int ROLE_LEFT_LOWER_ARM = 5;
    public static final int ROLE_LEFT_HAND = 6;
    public static final int ROLE_RIGHT_UPPER_ARM = 7;
    public static final int ROLE_RIGHT_LOWER_ARM = 8;
    public static final int ROLE_RIGHT_HAND = 9;
    public static final int ROLE_LEFT_UPPER_LEG = 10;
    public static final int ROLE_LEFT_LOWER_LEG = 11;
    public static final int ROLE_LEFT_FOOT = 12;
    public static final int ROLE_RIGHT_UPPER_LEG = 13;
    public static final int ROLE_RIGHT_LOWER_LEG = 14;
    public static final int ROLE_RIGHT_FOOT = 15;
    public static final int ROLE_CHEST = 16;

    /** Immutable per-part mesh slice cached weakly per {@code SkinModel} instance. */
    public record PartSlice(int firstVertex, int vertexCount, int[] quads, boolean translucent) {}

    /** Cached immutable geometry metadata per {@code SkinModel} (zero per-frame alloc). */
    public record CachedModelMeta(
            float[] vertices,
            short[] boneIndices,
            float[] boneWeights,
            float[] pivots,
            int[] roles,
            int boneCount,
            int[] blinkVertices,
            float[] blinkOffsets,
            int[] mouthVertices,
            float[] mouthOffsets,
            List<PartSlice> opaqueParts,
            boolean[] headSubtreeBones,
            float avatarHeight
    ) {}

    /** Live per-frame snapshot of an active FBXCraft avatar's mesh &amp; posed skeleton. */
    public record AvatarMeshSnapshot(
            CachedModelMeta meta,
            float[] boneMatrices,
            float blink,
            float mouth,
            int lodLevel,
            boolean occluded,
            boolean replacesBody,
            boolean firstPersonAnimated
    ) {}

    /** Reusable zero-allocation snapshot container populated by {@link #fillAvatarMesh}. */
    public static final class MutableSnapshot {
        public @Nullable CachedModelMeta meta;
        public float @Nullable [] boneMatrices;
        public float blink;
        public float mouth;
        public int lodLevel;
        public boolean occluded;
        public boolean replacesBody;
        public boolean firstPersonAnimated;

        public void clear() {
            this.meta = null;
            this.boneMatrices = null;
            this.blink = 0.0f;
            this.mouth = 0.0f;
            this.lodLevel = 0;
            this.occluded = false;
            this.replacesBody = false;
            this.firstPersonAnimated = false;
        }
    }

    private static volatile Boolean available;
    private static volatile @Nullable Boolean testForceAvailability;

    private static @Nullable ContextKey<?> skinRendererKey;
    private static @Nullable MethodHandle wornReplacesBody;
    private static @Nullable MethodHandle wornActiveGetter;
    private static @Nullable MethodHandle wornMatricesInvoker;
    private static @Nullable MethodHandle wornPoseInvoker;
    private static @Nullable MethodHandle wornPoseDetailInvoker;
    private static @Nullable MethodHandle wornBlinkGetter;
    private static @Nullable MethodHandle wornMouthGetter;
    private static @Nullable MethodHandle wornOccludedGetter;
    private static @Nullable MethodHandle wornLodGetter;
    private static @Nullable MethodHandle activeSkinInvoker;
    private static @Nullable MethodHandle skinInstanceModelGetter;
    private static @Nullable MethodHandle poseMatricesGetter;
    private static @Nullable MethodHandle animatedFirstPersonInvoker;

    // SkinModel reflective accessors (only invoked once per newly-seen SkinModel, cached weakly!)
    private static @Nullable MethodHandle modelVerticesGetter;
    private static @Nullable MethodHandle modelBoneIndicesGetter;
    private static @Nullable MethodHandle modelBoneWeightsGetter;
    private static @Nullable MethodHandle modelPivotsGetter;
    private static @Nullable MethodHandle modelRolesGetter;
    private static @Nullable MethodHandle modelParentsGetter;
    private static @Nullable MethodHandle modelPartsGetter;
    private static @Nullable MethodHandle modelExtrasGetter;
    private static @Nullable MethodHandle partFirstVertexInvoker;
    private static @Nullable MethodHandle partVertexCountInvoker;
    private static @Nullable MethodHandle partQuadsInvoker;
    private static @Nullable MethodHandle partTranslucentInvoker;
    private static @Nullable MethodHandle extrasBlinkVertsInvoker;
    private static @Nullable MethodHandle extrasBlinkOffsetsInvoker;
    private static @Nullable MethodHandle extrasMouthVertsInvoker;
    private static @Nullable MethodHandle extrasMouthOffsetsInvoker;

    // Optional IrisPbr reflective hooks from fbxskins (for Bliss Vulkan F8 triangle + LabPBR pipelines)
    private static @Nullable MethodHandle irisRenderingLevelHandle;
    private static @Nullable MethodHandle irisSupportsTriHandle;
    private static @Nullable MethodHandle irisShadowPassHandle;
    private static @Nullable MethodHandle irisTranslucentHandle;
    private static @Nullable MethodHandle irisEmissiveHandle;

    private static final Map<Object, CachedModelMeta> MODEL_META_CACHE =
            Collections.synchronizedMap(new WeakHashMap<>());
    private static final Map<Identifier, RenderType> IRIS_TRANSLUCENT_CACHE = new ConcurrentHashMap<>();
    private static final Map<Identifier, RenderType> IRIS_EMISSIVE_CACHE = new ConcurrentHashMap<>();

    // Per-entity live FBX avatar height cache (used by dripping particle emitter so droplets match Callie/Zae height!)
    private static final ConcurrentHashMap<Integer, Float> LIVE_AVATAR_HEIGHT = new ConcurrentHashMap<>();
    // Render-thread 4-slot primitive fast-path cache to avoid per-frame Integer/Float autoboxing in recordAvatarHeight
    private static final int HEIGHT_FAST_MASK = 3;
    private static final int[] HEIGHT_FAST_IDS = {Integer.MIN_VALUE, Integer.MIN_VALUE, Integer.MIN_VALUE, Integer.MIN_VALUE};
    private static final float[] HEIGHT_FAST_VALS = new float[4];

    private FbxGooReflectionBridge() {}

    /** Test-only override allowing JUnit tests to prove graceful fallback when {@code fbxskins} is absent. */
    static void setForceAvailabilityForTest(@Nullable Boolean forced) {
        testForceAvailability = forced;
    }

    /** Returns {@code true} iff {@code fbxskins} is loaded and reflective hooks initialized cleanly. */
    public static boolean isAvailable() {
        Boolean forced = testForceAvailability;
        if (forced != null) {
            return forced;
        }
        Boolean cached = available;
        if (cached != null) {
            return cached;
        }
        synchronized (FbxGooReflectionBridge.class) {
            if (available != null) {
                return available;
            }
            available = initReflection();
            return available;
        }
    }

    /**
     * Fast zero-alloc check returning {@code true} when {@code state} carries an active full-body
     * {@code fbxskins} avatar replacing the vanilla player body.
     */
    @SuppressWarnings("unchecked")
    public static boolean hasActiveFbxBody(@Nullable LivingEntityRenderState state) {
        if (state == null || !isAvailable() || skinRendererKey == null || wornReplacesBody == null) {
            return false;
        }
        try {
            Object worn = state.getRenderData((ContextKey<Object>) skinRendererKey);
            if (worn == null) {
                return false;
            }
            return (boolean) wornReplacesBody.invokeExact(worn);
        } catch (Throwable ignored) {
            return false;
        }
    }

    /**
     * Zero-allocation per-frame extraction of the live {@code fbxskins} avatar mesh metadata and
     * posed bone matrices into {@code out}. Short-circuits BEFORE invoking {@code Worn.pose(...)}
     * for non-full-body or occluded avatars, and reuses already-posed {@code Worn.matrices()} or
     * LOD-aware {@code Worn.pose(state, model, detailLevel)} so medium/far avatars are never
     * unnecessarily re-posed at {@code LOD_FULL}.
     */
    @SuppressWarnings("unchecked")
    public static boolean fillAvatarMesh(
            @Nullable AvatarRenderState state,
            @Nullable PlayerModel parentModel,
            boolean guiPaperdoll,
            @Nullable MutableSnapshot out
    ) {
        if (out == null) {
            return false;
        }
        out.clear();
        if (state == null || parentModel == null || !isAvailable()
                || skinRendererKey == null || wornActiveGetter == null
                || (wornPoseDetailInvoker == null && wornPoseInvoker == null)
                || activeSkinInvoker == null || skinInstanceModelGetter == null
                || poseMatricesGetter == null) {
            return false;
        }
        try {
            Object worn = state.getRenderData((ContextKey<Object>) skinRendererKey);
            if (worn == null) {
                return false;
            }
            boolean replaces = wornReplacesBody != null && (boolean) wornReplacesBody.invokeExact(worn);
            if (!replaces) {
                return false;
            }
            boolean occluded = !guiPaperdoll && wornOccludedGetter != null && (boolean) wornOccludedGetter.invokeExact(worn);
            if (occluded) {
                // Never trigger Worn.pose(...) + physics on an avatar SkinRenderer intentionally occlusion-culled!
                return false;
            }
            int lodLevel = guiPaperdoll ? 0 : (wornLodGetter != null ? (int) wornLodGetter.invokeExact(worn) : 0);

            Object active = (Object) wornActiveGetter.invokeExact(worn);
            if (active == null) {
                return false;
            }
            Object skinInstance = (Object) activeSkinInvoker.invokeExact(active);
            if (skinInstance == null) {
                return false;
            }
            Object skinModel = (Object) skinInstanceModelGetter.invokeExact(skinInstance);
            if (skinModel == null) {
                return false;
            }

            CachedModelMeta meta = getOrBuildModelMeta(skinModel);
            if (meta == null || meta.opaqueParts().isEmpty() || meta.boneCount() <= 0) {
                return false;
            }

            // Fast-path: reuse matrices already computed by SkinLayer.submit(...) without re-posing or upgrading LOD!
            float[] matrices = wornMatricesInvoker != null ? (float[]) wornMatricesInvoker.invokeExact(worn) : null;
            if (matrices == null) {
                int poseDetail = guiPaperdoll ? 0 : Math.clamp(lodLevel, 0, 2);
                Object skinPose = wornPoseDetailInvoker != null
                        ? (Object) wornPoseDetailInvoker.invokeExact(worn, state, parentModel, poseDetail)
                        : (Object) wornPoseInvoker.invokeExact(worn, state, parentModel);
                if (skinPose == null) {
                    return false;
                }
                matrices = (float[]) poseMatricesGetter.invokeExact(skinPose);
            }
            if (matrices == null || matrices.length < 12) {
                return false;
            }

            float blink = (lodLevel == 0 && wornBlinkGetter != null) ? (float) wornBlinkGetter.invokeExact(worn) : 0.0f;
            float mouth = (lodLevel == 0 && wornMouthGetter != null) ? (float) wornMouthGetter.invokeExact(worn) : 0.0f;
            if (!Float.isFinite(blink)) {
                blink = 0.0f;
            }
            if (!Float.isFinite(mouth)) {
                mouth = 0.0f;
            }

            boolean fpAnimated = false;
            if (!guiPaperdoll && animatedFirstPersonInvoker != null) {
                try {
                    fpAnimated = (boolean) animatedFirstPersonInvoker.invokeExact(state);
                } catch (Throwable ignored) {
                }
            }

            out.meta = meta;
            out.boneMatrices = matrices;
            out.blink = blink;
            out.mouth = mouth;
            out.lodLevel = lodLevel;
            out.occluded = false;
            out.replacesBody = true;
            out.firstPersonAnimated = fpAnimated;
            return true;
        } catch (Throwable t) {
            LatexCraft.LOGGER.debug("FbxGooReflectionBridge.fillAvatarMesh failed cleanly: {}", t.toString());
            out.clear();
            return false;
        }
    }

    /**
     * Extracts the live {@code fbxskins} avatar mesh metadata and current frame's posed bone
     * matrices, or returns {@code null} for non-FBX players or when {@code fbxskins} is absent.
     */
    public static @Nullable AvatarMeshSnapshot extractAvatarMesh(
            @Nullable AvatarRenderState state,
            @Nullable PlayerModel parentModel
    ) {
        MutableSnapshot tmp = new MutableSnapshot();
        if (!fillAvatarMesh(state, parentModel, false, tmp) || tmp.meta == null || tmp.boneMatrices == null) {
            return null;
        }
        return new AvatarMeshSnapshot(
                tmp.meta, tmp.boneMatrices, tmp.blink, tmp.mouth,
                tmp.lodLevel, tmp.occluded, tmp.replacesBody, tmp.firstPersonAnimated
        );
    }

    /** Returns true when Iris/Bliss level shaders are currently active AND triangle pipelines are supported. */
    public static boolean useIrisTrianglePipelines() {
        if (!isAvailable() || irisRenderingLevelHandle == null || irisSupportsTriHandle == null) {
            return false;
        }
        try {
            return (boolean) irisRenderingLevelHandle.invokeExact()
                    && (boolean) irisSupportsTriHandle.invokeExact();
        } catch (Throwable ignored) {
            return false;
        }
    }

    public static boolean isIrisShadowPass() {
        if (!isAvailable() || irisShadowPassHandle == null) {
            return false;
        }
        try {
            return (boolean) irisShadowPassHandle.invokeExact();
        } catch (Throwable ignored) {
            return false;
        }
    }

    /** Returns a cached Iris smooth-normal TRIANGLES translucent {@link RenderType}, or {@code null}. */
    public static @Nullable RenderType getIrisTranslucent(Identifier texture) {
        if (texture == null || !isAvailable() || irisTranslucentHandle == null) {
            return null;
        }
        RenderType cached = IRIS_TRANSLUCENT_CACHE.get(texture);
        if (cached != null) {
            return cached;
        }
        try {
            RenderType created = (RenderType) irisTranslucentHandle.invokeExact(texture, false);
            if (created != null) {
                RenderType existing = IRIS_TRANSLUCENT_CACHE.putIfAbsent(texture, created);
                return existing != null ? existing : created;
            }
        } catch (Throwable ignored) {
        }
        return null;
    }

    /** Returns a cached Iris smooth-normal TRIANGLES additive emissive {@link RenderType}, or {@code null}. */
    public static @Nullable RenderType getIrisEmissive(Identifier texture) {
        if (texture == null || !isAvailable() || irisEmissiveHandle == null) {
            return null;
        }
        RenderType cached = IRIS_EMISSIVE_CACHE.get(texture);
        if (cached != null) {
            return cached;
        }
        try {
            RenderType created = (RenderType) irisEmissiveHandle.invokeExact(texture, false);
            if (created != null) {
                RenderType existing = IRIS_EMISSIVE_CACHE.putIfAbsent(texture, created);
                return existing != null ? existing : created;
            }
        } catch (Throwable ignored) {
        }
        return null;
    }

    /** Records an entity's live FBX avatar height (blocks) with zero steady-state autoboxing. */
    public static void recordAvatarHeight(int entityId, float heightBlocks) {
        if (!Float.isFinite(heightBlocks) || heightBlocks <= 0.4f || heightBlocks >= 4.5f) {
            return;
        }
        int slot = entityId & HEIGHT_FAST_MASK;
        if (HEIGHT_FAST_IDS[slot] == entityId && Math.abs(HEIGHT_FAST_VALS[slot] - heightBlocks) < 1.0e-4f) {
            return;
        }
        HEIGHT_FAST_IDS[slot] = entityId;
        HEIGHT_FAST_VALS[slot] = heightBlocks;
        LIVE_AVATAR_HEIGHT.put(entityId, heightBlocks);
    }

    /** Returns the recorded live FBX avatar height for {@code entityId}, or {@code fallback}. */
    public static float getAvatarHeight(int entityId, float fallback) {
        int slot = entityId & HEIGHT_FAST_MASK;
        if (HEIGHT_FAST_IDS[slot] == entityId) {
            return HEIGHT_FAST_VALS[slot];
        }
        Float h = LIVE_AVATAR_HEIGHT.get(entityId);
        return h != null ? h : fallback;
    }

    public static void removeAvatarHeight(int entityId) {
        int slot = entityId & HEIGHT_FAST_MASK;
        if (HEIGHT_FAST_IDS[slot] == entityId) {
            HEIGHT_FAST_IDS[slot] = Integer.MIN_VALUE;
        }
        LIVE_AVATAR_HEIGHT.remove(entityId);
    }

    /** Clears all transient reflection/model/RenderType caches on disconnect or reload. */
    public static void clearCaches() {
        MODEL_META_CACHE.clear();
        IRIS_TRANSLUCENT_CACHE.clear();
        IRIS_EMISSIVE_CACHE.clear();
        LIVE_AVATAR_HEIGHT.clear();
        Arrays.fill(HEIGHT_FAST_IDS, Integer.MIN_VALUE);
    }

    private static @Nullable CachedModelMeta getOrBuildModelMeta(Object skinModel) {
        CachedModelMeta existing = MODEL_META_CACHE.get(skinModel);
        if (existing != null) {
            return existing;
        }
        try {
            float[] vertices = (float[]) modelVerticesGetter.invokeExact(skinModel);
            short[] boneIndices = (short[]) modelBoneIndicesGetter.invokeExact(skinModel);
            float[] boneWeights = (float[]) modelBoneWeightsGetter.invokeExact(skinModel);
            float[] pivots = (float[]) modelPivotsGetter.invokeExact(skinModel);
            int[] roles = (int[]) modelRolesGetter.invokeExact(skinModel);
            int[] parents = (int[]) modelParentsGetter.invokeExact(skinModel);
            List<?> rawParts = (List<?>) modelPartsGetter.invokeExact(skinModel);
            Object extras = (Object) modelExtrasGetter.invokeExact(skinModel);

            if (vertices == null || boneIndices == null || boneWeights == null
                    || pivots == null || roles == null || parents == null || rawParts == null) {
                return null;
            }

            int boneCount = parents.length;
            List<PartSlice> opaqueParts = new ArrayList<>(rawParts.size());
            float minY = Float.POSITIVE_INFINITY;
            float maxY = Float.NEGATIVE_INFINITY;
            int vertCount = vertices.length / 8;

            for (Object rawPart : rawParts) {
                if (rawPart == null) {
                    continue;
                }
                boolean translucent = (boolean) partTranslucentInvoker.invokeExact(rawPart);
                if (translucent) {
                    // Skip transparent eyelash/hair/blush cards so the goo shell never creates alpha halos!
                    continue;
                }
                int first = (int) partFirstVertexInvoker.invokeExact(rawPart);
                int count = (int) partVertexCountInvoker.invokeExact(rawPart);
                int[] quads = (int[]) partQuadsInvoker.invokeExact(rawPart);
                if (count <= 0 || quads == null || quads.length < 4) {
                    continue;
                }
                opaqueParts.add(new PartSlice(first, count, quads, false));
                int end = Math.min(vertCount, first + count);
                for (int v = first; v < end; v++) {
                    float y = vertices[v * 8 + 1];
                    if (Float.isFinite(y)) {
                        if (y < minY) minY = y;
                        if (y > maxY) maxY = y;
                    }
                }
            }

            float avatarHeight = (Float.isFinite(minY) && Float.isFinite(maxY) && maxY > minY)
                    ? Math.max(0.75f, Math.min(3.2f, (maxY - minY) * 0.9375f))
                    : 1.75f;

            boolean[] headSubtree = buildHeadSubtree(parents, roles);

            int[] blinkVerts = new int[0];
            float[] blinkOffs = new float[0];
            int[] mouthVerts = new int[0];
            float[] mouthOffs = new float[0];
            if (extras != null) {
                if (extrasBlinkVertsInvoker != null && extrasBlinkOffsetsInvoker != null) {
                    int[] bv = (int[]) extrasBlinkVertsInvoker.invokeExact(extras);
                    float[] bo = (float[]) extrasBlinkOffsetsInvoker.invokeExact(extras);
                    if (bv != null && bo != null) {
                        blinkVerts = bv;
                        blinkOffs = bo;
                    }
                }
                if (extrasMouthVertsInvoker != null && extrasMouthOffsetsInvoker != null) {
                    int[] mv = (int[]) extrasMouthVertsInvoker.invokeExact(extras);
                    float[] mo = (float[]) extrasMouthOffsetsInvoker.invokeExact(extras);
                    if (mv != null && mo != null) {
                        mouthVerts = mv;
                        mouthOffs = mo;
                    }
                }
            }

            CachedModelMeta built = new CachedModelMeta(
                    vertices, boneIndices, boneWeights, pivots, roles, boneCount,
                    blinkVerts, blinkOffs, mouthVerts, mouthOffs,
                    List.copyOf(opaqueParts), headSubtree, avatarHeight
            );
            MODEL_META_CACHE.put(skinModel, built);
            return built;
        } catch (Throwable t) {
            LatexCraft.LOGGER.debug("Failed building FBX goo model metadata: {}", t.toString());
            return null;
        }
    }

    /** Marks all bones belonging to NECK/HEAD subtree (used for face-safe extrusion &amp; 1st-person head hide). */
    public static boolean[] buildHeadSubtree(int[] parents, int[] roles) {
        int n = parents != null ? parents.length : 0;
        boolean[] mark = new boolean[n];
        if (n == 0 || roles == null) {
            return mark;
        }
        int neck = ROLE_NECK < roles.length ? roles[ROLE_NECK] : -1;
        int head = ROLE_HEAD < roles.length ? roles[ROLE_HEAD] : -1;
        for (int i = 0; i < n; i++) {
            if (i == neck || i == head) {
                mark[i] = true;
            } else {
                int p = parents[i];
                if (p >= 0 && p < i && mark[p]) {
                    mark[i] = true;
                }
            }
        }
        return mark;
    }

    private static boolean initReflection() {
        try {
            ModList modList = ModList.get();
            if (modList == null || !modList.isLoaded(ModIds.MOD_FBXSKINS)) {
                return false;
            }

            ClassLoader cl = FbxGooReflectionBridge.class.getClassLoader();
            Class<?> skinRendererCls = Class.forName("dev.fbxskins.client.SkinRenderer", false, cl);
            Class<?> wornCls = Class.forName("dev.fbxskins.client.SkinRenderer$Worn", false, cl);
            Class<?> activeCls = Class.forName("dev.fbxskins.client.ClientSkins$Active", false, cl);
            Class<?> instanceCls = Class.forName("dev.fbxskins.client.SkinInstance", false, cl);
            Class<?> modelCls = Class.forName("dev.fbxskins.model.SkinModel", false, cl);
            Class<?> partCls = Class.forName("dev.fbxskins.model.SkinModel$Part", false, cl);
            Class<?> extrasCls = Class.forName("dev.fbxskins.model.SkinModel$Extras", false, cl);
            Class<?> poseCls = Class.forName("dev.fbxskins.model.SkinPose", false, cl);

            Field keyField = skinRendererCls.getField("KEY");
            Object keyObj = keyField.get(null);
            if (!(keyObj instanceof ContextKey<?> ck)) {
                return false;
            }
            skinRendererKey = ck;

            MethodHandles.Lookup lookup = MethodHandles.lookup();

            Method replacesMethod = wornCls.getMethod("replacesBody");
            wornReplacesBody = lookup.unreflect(replacesMethod)
                    .asType(MethodType.methodType(boolean.class, Object.class));

            Field activeField = wornCls.getDeclaredField("active");
            activeField.setAccessible(true);
            wornActiveGetter = lookup.unreflectGetter(activeField)
                    .asType(MethodType.methodType(Object.class, Object.class));

            try {
                Method matricesMethod = wornCls.getDeclaredMethod("matrices");
                matricesMethod.setAccessible(true);
                wornMatricesInvoker = lookup.unreflect(matricesMethod)
                        .asType(MethodType.methodType(float[].class, Object.class));
            } catch (Throwable ignored) {
                wornMatricesInvoker = null;
            }

            try {
                Method poseDetailMethod = wornCls.getDeclaredMethod("pose", AvatarRenderState.class, PlayerModel.class, int.class);
                poseDetailMethod.setAccessible(true);
                wornPoseDetailInvoker = lookup.unreflect(poseDetailMethod)
                        .asType(MethodType.methodType(Object.class, Object.class, AvatarRenderState.class, PlayerModel.class, int.class));
            } catch (Throwable ignored) {
                wornPoseDetailInvoker = null;
            }

            Method poseMethod = wornCls.getDeclaredMethod("pose", AvatarRenderState.class, PlayerModel.class);
            poseMethod.setAccessible(true);
            wornPoseInvoker = lookup.unreflect(poseMethod)
                    .asType(MethodType.methodType(Object.class, Object.class, AvatarRenderState.class, PlayerModel.class));

            wornBlinkGetter = tryFieldGetter(lookup, wornCls, "blink", float.class);
            wornMouthGetter = tryFieldGetter(lookup, wornCls, "activeMouth", float.class);
            wornOccludedGetter = tryFieldGetter(lookup, wornCls, "occluded", boolean.class);
            wornLodGetter = tryFieldGetter(lookup, wornCls, "lodLevel", int.class);

            Method skinMethod = activeCls.getDeclaredMethod("skin");
            skinMethod.setAccessible(true);
            activeSkinInvoker = lookup.unreflect(skinMethod)
                    .asType(MethodType.methodType(Object.class, Object.class));

            Field modelField = instanceCls.getDeclaredField("model");
            modelField.setAccessible(true);
            skinInstanceModelGetter = lookup.unreflectGetter(modelField)
                    .asType(MethodType.methodType(Object.class, Object.class));

            Field matricesField = poseCls.getField("matrices");
            poseMatricesGetter = lookup.unreflectGetter(matricesField)
                    .asType(MethodType.methodType(float[].class, Object.class));

            modelVerticesGetter = lookup.unreflectGetter(modelCls.getField("vertices"))
                    .asType(MethodType.methodType(float[].class, Object.class));
            modelBoneIndicesGetter = lookup.unreflectGetter(modelCls.getField("boneIndices"))
                    .asType(MethodType.methodType(short[].class, Object.class));
            modelBoneWeightsGetter = lookup.unreflectGetter(modelCls.getField("boneWeights"))
                    .asType(MethodType.methodType(float[].class, Object.class));
            modelPivotsGetter = lookup.unreflectGetter(modelCls.getField("pivots"))
                    .asType(MethodType.methodType(float[].class, Object.class));
            modelRolesGetter = lookup.unreflectGetter(modelCls.getField("roles"))
                    .asType(MethodType.methodType(int[].class, Object.class));
            modelParentsGetter = lookup.unreflectGetter(modelCls.getField("parents"))
                    .asType(MethodType.methodType(int[].class, Object.class));
            modelPartsGetter = lookup.unreflectGetter(modelCls.getField("parts"))
                    .asType(MethodType.methodType(List.class, Object.class));
            modelExtrasGetter = lookup.unreflectGetter(modelCls.getField("extras"))
                    .asType(MethodType.methodType(Object.class, Object.class));

            partFirstVertexInvoker = lookup.unreflect(partCls.getMethod("firstVertex"))
                    .asType(MethodType.methodType(int.class, Object.class));
            partVertexCountInvoker = lookup.unreflect(partCls.getMethod("vertexCount"))
                    .asType(MethodType.methodType(int.class, Object.class));
            partQuadsInvoker = lookup.unreflect(partCls.getMethod("quads"))
                    .asType(MethodType.methodType(int[].class, Object.class));
            partTranslucentInvoker = lookup.unreflect(partCls.getMethod("translucent"))
                    .asType(MethodType.methodType(boolean.class, Object.class));

            extrasBlinkVertsInvoker = tryMethod(lookup, extrasCls, "blinkVertices", int[].class);
            extrasBlinkOffsetsInvoker = tryMethod(lookup, extrasCls, "blinkOffsets", float[].class);
            extrasMouthVertsInvoker = tryMethod(lookup, extrasCls, "mouthVertices", int[].class);
            extrasMouthOffsetsInvoker = tryMethod(lookup, extrasCls, "mouthOffsets", float[].class);

            try {
                Class<?> animatedCls = Class.forName("dev.fbxskins.client.Animated", false, cl);
                Method fp = animatedCls.getDeclaredMethod("firstPerson", AvatarRenderState.class);
                fp.setAccessible(true);
                animatedFirstPersonInvoker = lookup.unreflect(fp)
                        .asType(MethodType.methodType(boolean.class, AvatarRenderState.class));
            } catch (Throwable ignored) {
                animatedFirstPersonInvoker = null;
            }

            try {
                Class<?> irisPbrCls = Class.forName("dev.fbxskins.client.IrisPbr", false, cl);
                irisRenderingLevelHandle = lookup.unreflect(irisPbrCls.getMethod("isRenderingLevelWithShaders"))
                        .asType(MethodType.methodType(boolean.class));
                irisSupportsTriHandle = lookup.unreflect(irisPbrCls.getMethod("supportsTrianglePipelines"))
                        .asType(MethodType.methodType(boolean.class));
                irisShadowPassHandle = lookup.unreflect(irisPbrCls.getMethod("isShadowPass"))
                        .asType(MethodType.methodType(boolean.class));
                irisTranslucentHandle = lookup.unreflect(irisPbrCls.getMethod("irisTranslucent", Identifier.class, boolean.class))
                        .asType(MethodType.methodType(RenderType.class, Identifier.class, boolean.class));
                irisEmissiveHandle = lookup.unreflect(irisPbrCls.getMethod("irisEmissive", Identifier.class, boolean.class))
                        .asType(MethodType.methodType(RenderType.class, Identifier.class, boolean.class));
            } catch (Throwable ignored) {
                irisRenderingLevelHandle = null;
                irisSupportsTriHandle = null;
                irisShadowPassHandle = null;
                irisTranslucentHandle = null;
                irisEmissiveHandle = null;
            }

            LatexCraft.LOGGER.info("[LatexCraft] FbxGooReflectionBridge initialized (fbxskins goo shell + bone ribbons ready)");
            return true;
        } catch (Throwable t) {
            LatexCraft.LOGGER.debug("[LatexCraft] FbxGooReflectionBridge disabled (fbxskins absent or incompatible): {}", t.toString());
            return false;
        }
    }

    private static @Nullable MethodHandle tryFieldGetter(
            MethodHandles.Lookup lookup,
            Class<?> cls,
            String fieldName,
            Class<?> retType
    ) {
        try {
            Field f = cls.getDeclaredField(fieldName);
            f.setAccessible(true);
            return lookup.unreflectGetter(f).asType(MethodType.methodType(retType, Object.class));
        } catch (Throwable ignored) {
            return null;
        }
    }

    private static @Nullable MethodHandle tryMethod(
            MethodHandles.Lookup lookup,
            Class<?> cls,
            String methodName,
            Class<?> retType
    ) {
        try {
            Method m = cls.getMethod(methodName);
            return lookup.unreflect(m).asType(MethodType.methodType(retType, Object.class));
        } catch (Throwable ignored) {
            return null;
        }
    }
}
