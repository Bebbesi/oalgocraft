package com.latexcraft.client.fbx;

import java.util.Arrays;
import java.util.Collections;
import java.util.List;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;
import org.jetbrains.annotations.Nullable;
import org.joml.Matrix4f;
import org.joml.Vector3f;

/**
 * Immutable runtime container for a single baked 3D FBX wearable piece.
 *
 * <p>Holds the baked {@code dev.fbxskins.model.SkinModel} (stored as an opaque {@link Object} so
 * this class can be loaded safely even when {@code fbxskins} is absent), pure-Java rest skeleton
 * metadata ({@link FbxRetargeter.RigDescriptor}, rest limb lengths, cached rest-pose inverse bind
 * matrices {@code M_bind^-1}), PBR texture identifiers, and cached vanilla/Iris {@link RenderType}
 * lookups.
 */
public final class FbxWearableAsset {
    private static final String[] EMPTY_PART_NAMES = new String[0];
    private static final boolean[] EMPTY_FLAGS = new boolean[0];

    private final FbxAvatarProfile profile;
    private final FbxWearableSlot slot;
    private final Object bakedSkinModel;
    private final FbxRetargeter.RigDescriptor rigDescriptor;
    private final Matrix4f[] inverseBindMatrices;
    private final float[] restLimbLengths;
    private final int vertexCount;
    private final int quadCount;
    private final int boneCount;
    private final int mappedRoleCount;
    private final Identifier baseTexture;
    private final Identifier normalTexture;
    private final Identifier specularTexture;
    private final Identifier activeTextureId;
    private final boolean hasPbrMaps;
    private final @Nullable Vector3f collarDRingRestLocal;
    private final @Nullable int[][] catsuitUpperQuads;
    private final @Nullable int[][] catsuitLowerQuads;
    private final String[] partNames;
    private final boolean[] partDyeable;
    private final boolean[] partEmissive;

    private volatile @Nullable RenderType vanillaCutoutType;
    private volatile @Nullable RenderType vanillaTranslucentType;
    private volatile @Nullable RenderType irisCutoutType;
    private volatile @Nullable RenderType irisTranslucentType;

    public FbxWearableAsset(
            FbxWearableSlot slot,
            Object bakedSkinModel,
            FbxRetargeter.RigDescriptor rigDescriptor,
            int vertexCount,
            int quadCount,
            Identifier activeTextureId,
            boolean hasPbrMaps,
            @Nullable Vector3f collarDRingRestLocal,
            @Nullable int[][] catsuitUpperQuads,
            @Nullable int[][] catsuitLowerQuads
    ) {
        this(
                slot,
                bakedSkinModel,
                rigDescriptor,
                vertexCount,
                quadCount,
                activeTextureId,
                hasPbrMaps,
                collarDRingRestLocal,
                catsuitUpperQuads,
                catsuitLowerQuads,
                EMPTY_PART_NAMES,
                EMPTY_FLAGS,
                EMPTY_FLAGS
        );
    }

    public FbxWearableAsset(
            FbxWearableSlot slot,
            Object bakedSkinModel,
            FbxRetargeter.RigDescriptor rigDescriptor,
            int vertexCount,
            int quadCount,
            Identifier activeTextureId,
            boolean hasPbrMaps,
            @Nullable Vector3f collarDRingRestLocal,
            @Nullable int[][] catsuitUpperQuads,
            @Nullable int[][] catsuitLowerQuads,
            @Nullable String[] partNames,
            @Nullable boolean[] partDyeable,
            @Nullable boolean[] partEmissive
    ) {
        this(
                FbxAvatarProfile.DEFAULT,
                slot,
                bakedSkinModel,
                rigDescriptor,
                vertexCount,
                quadCount,
                activeTextureId,
                hasPbrMaps,
                collarDRingRestLocal,
                catsuitUpperQuads,
                catsuitLowerQuads,
                partNames,
                partDyeable,
                partEmissive
        );
    }

    public FbxWearableAsset(
            @Nullable FbxAvatarProfile profile,
            FbxWearableSlot slot,
            Object bakedSkinModel,
            FbxRetargeter.RigDescriptor rigDescriptor,
            int vertexCount,
            int quadCount,
            Identifier activeTextureId,
            boolean hasPbrMaps,
            @Nullable Vector3f collarDRingRestLocal,
            @Nullable int[][] catsuitUpperQuads,
            @Nullable int[][] catsuitLowerQuads,
            @Nullable String[] partNames,
            @Nullable boolean[] partDyeable,
            @Nullable boolean[] partEmissive
    ) {
        this.profile = profile != null ? profile : FbxAvatarProfile.DEFAULT;
        this.slot = slot;
        this.bakedSkinModel = bakedSkinModel;
        this.rigDescriptor = rigDescriptor;
        this.inverseBindMatrices = FbxRetargeter.computeInverseBindMatrices(rigDescriptor);
        this.restLimbLengths = FbxRetargeter.computeRestLimbLengths(rigDescriptor);
        this.vertexCount = vertexCount;
        this.quadCount = quadCount;
        this.boneCount = rigDescriptor.boneCount();
        this.mappedRoleCount = rigDescriptor.mappedRoleCount();
        this.baseTexture = slot.baseTexturePath(this.profile);
        this.normalTexture = slot.normalTexturePath(this.profile);
        this.specularTexture = slot.specularTexturePath(this.profile);
        this.activeTextureId = activeTextureId;
        this.hasPbrMaps = hasPbrMaps;
        this.collarDRingRestLocal = collarDRingRestLocal != null ? new Vector3f(collarDRingRestLocal) : null;
        this.catsuitUpperQuads = catsuitUpperQuads;
        this.catsuitLowerQuads = catsuitLowerQuads;
        this.partNames = partNames != null ? partNames.clone() : EMPTY_PART_NAMES;
        this.partDyeable = partDyeable != null ? partDyeable.clone() : EMPTY_FLAGS;
        this.partEmissive = partEmissive != null ? partEmissive.clone() : EMPTY_FLAGS;
    }

    private FbxWearableAsset(
            FbxWearableAsset src,
            Identifier newActiveTextureId
    ) {
        this.profile = src.profile;
        this.slot = src.slot;
        this.bakedSkinModel = src.bakedSkinModel;
        this.rigDescriptor = src.rigDescriptor;
        this.inverseBindMatrices = src.inverseBindMatrices;
        this.restLimbLengths = src.restLimbLengths;
        this.vertexCount = src.vertexCount;
        this.quadCount = src.quadCount;
        this.boneCount = src.boneCount;
        this.mappedRoleCount = src.mappedRoleCount;
        this.baseTexture = src.baseTexture;
        this.normalTexture = src.normalTexture;
        this.specularTexture = src.specularTexture;
        this.activeTextureId = newActiveTextureId;
        this.hasPbrMaps = src.hasPbrMaps;
        this.collarDRingRestLocal = src.collarDRingRestLocal;
        this.catsuitUpperQuads = src.catsuitUpperQuads;
        this.catsuitLowerQuads = src.catsuitLowerQuads;
        this.partNames = src.partNames;
        this.partDyeable = src.partDyeable;
        this.partEmissive = src.partEmissive;
    }

    /** Creates a GPU-promoted copy bound to {@code newActiveTextureId} preserving all part flags and cached bind math. */
    FbxWearableAsset withActiveTextureId(Identifier newActiveTextureId) {
        return new FbxWearableAsset(this, newActiveTextureId);
    }

    public FbxAvatarProfile profile() {
        return profile;
    }

    public FbxWearableSlot slot() {
        return slot;
    }

    /**
     * Opaque handle to the baked {@code dev.fbxskins.model.SkinModel}. Unwrapped only inside
     * {@code FbxSkinsRuntime} after {@link FbxSkinsBridge#isAvailable()} succeeds.
     */
    public Object rawSkinModel() {
        return bakedSkinModel;
    }

    /** Pure-Java rest-pose skeleton metadata used by {@link FbxRetargeter}. */
    public FbxRetargeter.RigDescriptor rigDescriptor() {
        return rigDescriptor;
    }

    /** Cached rest-pose inverse bind matrices ({@code M_bind^-1 = T(-pivot)}) per bone. */
    public Matrix4f[] inverseBindMatrices() {
        return inverseBindMatrices;
    }

    /** Cached rest-pose limb segment lengths indexed by {@link FbxRetargeter.BoneRole#ordinal()}. */
    public float[] restLimbLengths() {
        return restLimbLengths;
    }

    public int vertexCount() {
        return vertexCount;
    }

    public int quadCount() {
        return quadCount;
    }

    public int boneCount() {
        return boneCount;
    }

    public int mappedRoleCount() {
        return mappedRoleCount;
    }

    public Identifier baseTexture() {
        return baseTexture;
    }

    public Identifier normalTexture() {
        return normalTexture;
    }

    public Identifier specularTexture() {
        return specularTexture;
    }

    /**
     * Active texture ID registered in {@code TextureManager} (bound with LabPBR normal+specular
     * maps when available, or directly pointing to {@link #baseTexture()}).
     */
    public Identifier activeTextureId() {
        return activeTextureId;
    }

    public boolean hasPbrMaps() {
        return hasPbrMaps;
    }

    /**
     * Model-space rest position of the anterior collar steel D-ring (populated for
     * {@link FbxWearableSlot#COLLAR}), or {@code null} for other wearables.
     */
    public @Nullable Vector3f collarDRingRestLocal() {
        return collarDRingRestLocal != null ? new Vector3f(collarDRingRestLocal) : null;
    }

    /**
     * Zero-allocation copy of the collar D-ring rest position into {@code dest}.
     *
     * @return {@code true} if present and copied, {@code false} otherwise
     */
    public boolean copyCollarDRingRestLocal(Vector3f dest) {
        if (collarDRingRestLocal == null) {
            return false;
        }
        dest.set(collarDRingRestLocal);
        return true;
    }

    /** Optional per-part quad subsets for rendering only the upper half of {@link FbxWearableSlot#CATSUIT}. */
    public @Nullable int[][] catsuitUpperQuads() {
        return catsuitUpperQuads;
    }

    /** Optional per-part quad subsets for rendering only the lower half of {@link FbxWearableSlot#CATSUIT}. */
    public @Nullable int[][] catsuitLowerQuads() {
        return catsuitLowerQuads;
    }

    /** Number of pre-classified material parts captured from {@code SkinBaker.Result.looks()}. */
    public int partCount() {
        return partNames.length;
    }

    /** Material name for {@code partIndex}, or {@code null} if unknown/out-of-bounds. */
    public @Nullable String partName(int partIndex) {
        return partIndex >= 0 && partIndex < partNames.length ? partNames[partIndex] : null;
    }

    /**
     * Zero-allocation O(1) lookup of whether {@code partIndex} should receive wearable dye tinting.
     * Hardware/steel/chrome/sole/crimson-outsole/visor/emissive parts return {@code false}.
     */
    public boolean isPartDyeable(int partIndex) {
        return partIndex >= 0 && partIndex < partDyeable.length ? partDyeable[partIndex] : true;
    }

    /**
     * Zero-allocation O(1) lookup of whether {@code partIndex} is an emissive optics/LED part
     * (e.g. {@code TactMask_Emissive}).
     */
    public boolean isPartEmissive(int partIndex) {
        return partIndex >= 0 && partIndex < partEmissive.length && partEmissive[partIndex];
    }

    /** Unmodifiable list of baked material names in part-index order (for diagnostics/tests). */
    public List<String> partNames() {
        return Collections.unmodifiableList(Arrays.asList(partNames));
    }

    /**
     * Returns the vanilla quad-topology {@link RenderType} for this wearable texture.
     * Compatible with both vanilla rendering and Iris quad fallback pipelines.
     */
    public RenderType vanillaRenderType(boolean translucent) {
        if (translucent) {
            RenderType rt = vanillaTranslucentType;
            if (rt == null) {
                rt = RenderTypes.entityTranslucent(activeTextureId);
                vanillaTranslucentType = rt;
            }
            return rt;
        }
        RenderType rt = vanillaCutoutType;
        if (rt == null) {
            rt = RenderTypes.entityCutout(activeTextureId);
            vanillaCutoutType = rt;
        }
        return rt;
    }

    /**
     * Returns the Iris-compatible triangle-pipeline {@link RenderType} when {@code fbxskins}'s
     * {@code IrisPbr} triangle pipelines are active, falling back safely to
     * {@link #vanillaRenderType(boolean)}.
     */
    public RenderType irisRenderType(boolean translucent) {
        if (translucent) {
            RenderType rt = irisTranslucentType;
            if (rt == null) {
                rt = FbxSkinsBridge.createIrisRenderType(activeTextureId, true);
                if (rt == null) {
                    rt = vanillaRenderType(true);
                }
                irisTranslucentType = rt;
            }
            return rt;
        }
        RenderType rt = irisCutoutType;
        if (rt == null) {
            rt = FbxSkinsBridge.createIrisRenderType(activeTextureId, false);
            if (rt == null) {
                rt = vanillaRenderType(false);
            }
            irisCutoutType = rt;
        }
        return rt;
    }

    /** Releases any dynamically registered GPU texture when assets reload. */
    public void releaseGpuResources() {
        if (!activeTextureId.equals(baseTexture)) {
            FbxSkinsBridge.releaseTexture(activeTextureId);
        }
    }
}
