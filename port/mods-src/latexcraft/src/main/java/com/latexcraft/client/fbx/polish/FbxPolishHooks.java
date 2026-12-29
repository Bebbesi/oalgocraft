package com.latexcraft.client.fbx.polish;

import com.latexcraft.client.fbx.FbxWearableLayer;
import com.latexcraft.client.fbx.FbxWearableSlot;
import com.latexcraft.config.LatexClientConfig;
import com.latexcraft.config.LatexClientConfig.PieceKey;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.fml.ModContainer;
import net.neoforged.neoforge.client.event.RenderFrameEvent;
import org.jetbrains.annotations.Nullable;
import org.joml.Vector3f;

/**
 * Tiny static helper facade bridging {@link FbxWearableLayer} with {@link LatexClientConfig} and
 * {@link FbxMaterialPolisher} in 1–2 lines, plus a convenience client registration hook for
 * {@code lc-integrator-release}.
 *
 * <p><strong>Zero per-frame allocations:</strong> all {@link FbxWearableLayer.TuningHook} methods
 * read directly from cached volatile primitive fields/arrays on {@link LatexClientConfig} and
 * invoke zero-allocation primitive math on {@link FbxMaterialPolisher}.
 */
public final class FbxPolishHooks {
    // O(1) enum-ordinal mapping from FbxWearableSlot -> LatexClientConfig.PieceKey (zero alloc)
    private static final PieceKey[] SLOT_TO_PIECE = buildSlotToPieceTable();

    private static final FbxWearableLayer.TuningHook TUNING_HOOK = new PolishTuningHook();

    private FbxPolishHooks() {}

    /**
     * Installs LatexCraft's Wave-2 tuning &amp; material polish hook onto {@link FbxWearableLayer}.
     * Safe to invoke multiple times (idempotent 1-line hook for {@code FbxClientHooks} or
     * {@link LatexFbxPolishInit}).
     */
    public static void install() {
        FbxWearableLayer.setTuningHook(TUNING_HOOK);
    }

    /** Returns the singleton zero-allocation {@link FbxWearableLayer.TuningHook} instance. */
    public static FbxWearableLayer.TuningHook tuningHook() {
        return TUNING_HOOK;
    }

    /**
     * Single-line client registration helper for {@code lc-integrator-release} delegating cleanly
     * to {@link LatexFbxPolishInit#initClient(IEventBus, ModContainer)}.
     */
    public static void registerClient(IEventBus modEventBus, @Nullable ModContainer modContainer) {
        LatexFbxPolishInit.initClient(modEventBus, modContainer);
    }

    /** Convenience overload when {@link LatexClientConfig#register(ModContainer)} was called separately. */
    public static void registerClient(IEventBus modEventBus) {
        LatexFbxPolishInit.initClient(modEventBus, null);
    }

    /**
     * 1-line shadow-pass guard combining {@link LatexClientConfig#irisSafeShadowPass()} with
     * {@link FbxMaterialPolisher#isShadowPassRendering()} (Iris + Oculus safe).
     */
    public static boolean shouldSkipShadowPass() {
        return FbxMaterialPolisher.shouldSkipShadowPass();
    }

    /**
     * 1-line first-person head-wearable guard preventing camera-inside-gasmask clipping (including
     * with {@code better-camera}).
     */
    public static boolean shouldHideFirstPersonHead(@Nullable FbxWearableSlot slot, boolean localFirstPerson) {
        return slot != null
                && localFirstPerson
                && slot.hideInLocalFirstPerson()
                && LatexClientConfig.firstPersonHideHeadWearables();
    }

    /**
     * 1-line per-draw color &amp; gloss polisher returning the adjusted ARGB tint without mutating
     * shared {@code SkinModel} buffers.
     */
    public static int polishColor(@Nullable FbxWearableSlot slot, int argb, float gloss) {
        return polishColor(slot, argb, gloss, FbxMaterialPolisher.isShadowPassRendering());
    }

    /**
     * Overload accepting an already-computed shadow-pass flag to avoid duplicate reflection probes
     * on the render hot path.
     */
    public static int polishColor(@Nullable FbxWearableSlot slot, int argb, float gloss, boolean shadowPass) {
        boolean inShadow = shadowPass || FbxMaterialPolisher.isShadowPassRendering();
        return FbxMaterialPolisher.computePolishedTintArgb(
                argb,
                gloss,
                LatexClientConfig.glossSpecularBoost(),
                inShadow,
                FbxMaterialPolisher.isShaderPackInUse()
        );
    }

    /** Maps a {@link FbxWearableSlot} to its {@link PieceKey} in O(1) with zero allocation. */
    public static @Nullable PieceKey toPieceKey(@Nullable FbxWearableSlot slot) {
        if (slot == null) {
            return null;
        }
        int ord = slot.ordinal();
        return ord >= 0 && ord < SLOT_TO_PIECE.length ? SLOT_TO_PIECE[ord] : null;
    }

    /** Frame-start event listener refreshing cached Iris shader-pack state once per frame. */
    static void onRenderFramePre(RenderFrameEvent.Pre event) {
        FbxMaterialPolisher.refreshFrameState();
    }

    private static PieceKey[] buildSlotToPieceTable() {
        FbxWearableSlot[] slots = FbxWearableSlot.values();
        PieceKey[] table = new PieceKey[slots.length];
        for (FbxWearableSlot slot : slots) {
            table[slot.ordinal()] = switch (slot) {
                case CATSUIT -> PieceKey.CATSUIT;
                case BOOTS -> PieceKey.BOOTS;
                case HEELS -> PieceKey.HEELS;
                case HARNESS -> PieceKey.HARNESS;
                case GLOVES -> PieceKey.GLOVES;
                case GAS_MASK -> PieceKey.GAS_MASK;
                case TACTICAL_GAS_MASK -> PieceKey.TACTICAL_GAS_MASK;
                case COLLAR -> PieceKey.COLLAR;
                case REINFORCED_COLLAR -> PieceKey.REINFORCED_COLLAR;
                case RUBBER_STEEL_HELMET -> PieceKey.RUBBER_STEEL_HELMET;
                case RUBBER_STEEL_CHESTPLATE -> PieceKey.RUBBER_STEEL_CHESTPLATE;
                case RUBBER_STEEL_LEGGINGS -> PieceKey.RUBBER_STEEL_LEGGINGS;
                case RUBBER_STEEL_BOOTS -> PieceKey.RUBBER_STEEL_BOOTS;
            };
        }
        return table;
    }

    private static final class PolishTuningHook implements FbxWearableLayer.TuningHook {
        @Override
        public boolean isEnabled() {
            return LatexClientConfig.enableFbxWearables();
        }

        @Override
        public boolean isSlotVisible(FbxWearableSlot slot) {
            return LatexClientConfig.isPieceVisible(toPieceKey(slot));
        }

        @Override
        public boolean hideHeadWearablesInFirstPerson() {
            return LatexClientConfig.firstPersonHideHeadWearables();
        }

        @Override
        public boolean skipInIrisShadowPass() {
            return LatexClientConfig.irisSafeShadowPass();
        }

        @Override
        public float glossSpecularBoost() {
            return LatexClientConfig.glossSpecularBoost();
        }

        @Override
        public float scaleFor(FbxWearableSlot slot) {
            return LatexClientConfig.pieceScale(toPieceKey(slot));
        }

        @Override
        public void offsetFor(FbxWearableSlot slot, Vector3f outOffset) {
            PieceKey key = toPieceKey(slot);
            if (key == null) {
                outOffset.set(0.0f, 0.0f, 0.0f);
                return;
            }
            outOffset.set(
                    LatexClientConfig.pieceOffsetX(key),
                    LatexClientConfig.pieceOffsetY(key),
                    LatexClientConfig.pieceOffsetZ(key)
            );
        }

        @Override
        public int adjustColor(FbxWearableSlot slot, int argb, float gloss, boolean irisShadowPass) {
            return polishColor(slot, argb, gloss, irisShadowPass);
        }
    }
}
