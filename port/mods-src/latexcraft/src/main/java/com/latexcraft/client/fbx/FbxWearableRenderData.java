package com.latexcraft.client.fbx;

import com.latexcraft.ModConfig;
import com.latexcraft.ModDataComponents;
import com.latexcraft.ModIds;
import com.latexcraft.item.armor.WearableRegistry;
import java.util.Arrays;
import net.minecraft.client.entity.ClientAvatarEntity;
import net.minecraft.client.renderer.entity.state.AvatarRenderState;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.util.context.ContextKey;
import net.minecraft.world.entity.Avatar;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.component.DyedItemColor;
import net.neoforged.fml.ModList;
import net.neoforged.neoforge.client.renderstate.AvatarRenderStateModifier;
import net.neoforged.neoforge.client.renderstate.RegisterRenderStateModifiersEvent;
import org.jetbrains.annotations.Nullable;

/**
 * Per-avatar equipped LatexCraft wearable snapshot attached to {@link AvatarRenderState} during
 * render-state extraction.
 *
 * <p>Uses fixed enum-indexed primitive arrays instead of {@code HashMap}/{@code ArrayList} to avoid
 * per-frame GC allocations on the render thread, while seamlessly aggregating equipment from:
 * <ol>
 *   <li>Vanilla armor slots ({@code HEAD}, {@code CHEST}, {@code LEGS}, {@code FEET})</li>
 *   <li>Optional Curios API slots ({@code head}, {@code necklace}, {@code body}, {@code hands},
 *       {@code feet}) via the classload-isolated {@link CuriosWearableReader}</li>
 *   <li>Offhand fallback for {@code latex_gloves} / {@code latex_collar} when Curios is absent</li>
 * </ol>
 */
public final class FbxWearableRenderData {
    public static final ContextKey<FbxWearableRenderData> KEY =
            new ContextKey<>(ModIds.id("fbx_wearables"));

    private static final int SLOT_COUNT = FbxWearableSlot.values().length;

    /** Neutral white tint preserving the handcrafted dark latex + bright chrome base texture. */
    public static final int UNTINTED_WHITE = 0xFFFFFFFF;

    private final boolean[] equipped = new boolean[SLOT_COUNT];
    private final int[] tintArgb = new int[SLOT_COUNT];
    private final float[] gloss = new float[SLOT_COUNT];

    private boolean catsuitChestEquipped;
    private boolean catsuitLeggingsEquipped;
    private int catsuitChestTint = UNTINTED_WHITE;
    private int catsuitLeggingsTint = UNTINTED_WHITE;
    private float catsuitChestGloss = ModDataComponents.DEFAULT_LATEX_GLOSS;
    private float catsuitLeggingsGloss = ModDataComponents.DEFAULT_LATEX_GLOSS;
    private boolean tacticalNightVisionActive;
    private boolean anyEquipped;

    public FbxWearableRenderData() {
        Arrays.fill(tintArgb, UNTINTED_WHITE);
        Arrays.fill(gloss, ModDataComponents.DEFAULT_LATEX_GLOSS);
    }

    /** Registers the {@link AvatarRenderStateModifier} populating {@link #KEY} for every avatar. */
    public static void onRegisterModifiers(RegisterRenderStateModifiersEvent event) {
        event.registerAvatarEntityModifier(new AvatarRenderStateModifier() {
            @Override
            public <T extends Avatar & ClientAvatarEntity> void accept(T avatar, AvatarRenderState state) {
                FbxWearableRenderData data = extractFromEntity(avatar);
                if (data != null && data.hasAnyEquipped()) {
                    state.setRenderData(KEY, data);
                }
            }
        });
    }

    /**
     * Collects all equipped LatexCraft 3D wearables from {@code entity} across armor, Curios, and
     * offhand fallback slots. Allocates ZERO objects when no LatexCraft wearables are equipped.
     */
    public static @Nullable FbxWearableRenderData extractFromEntity(@Nullable LivingEntity entity) {
        if (entity == null) {
            return null;
        }
        FbxWearableRenderData data = null;

        // 1. Vanilla armor slots
        data = recordStackInto(data, entity.getItemBySlot(EquipmentSlot.HEAD));
        data = recordStackInto(data, entity.getItemBySlot(EquipmentSlot.CHEST));
        data = recordStackInto(data, entity.getItemBySlot(EquipmentSlot.LEGS));
        data = recordStackInto(data, entity.getItemBySlot(EquipmentSlot.FEET));

        // 2. Optional Curios slots (strictly guarded by ModList.get().isLoaded("curios"))
        if (isCuriosLoaded()) {
            try {
                data = CuriosWearableReader.collectEquippedCurios(entity, data);
            } catch (Throwable ignored) {
            }
        }

        // 3. Offhand fallback (gloves / collars when Curios is absent or slot not already equipped)
        ItemStack offhand = entity.getOffhandItem();
        if (!offhand.isEmpty()) {
            Identifier id = BuiltInRegistries.ITEM.getKey(offhand.getItem());
            FbxWearableSlot slot = FbxWearableSlot.fromItemId(id);
            if ((slot == FbxWearableSlot.GLOVES || (slot != null && slot.isCollarSlot()))
                    && (data == null || !data.isEquipped(slot))) {
                data = recordStackInto(data, offhand);
            }
        }

        return data;
    }

    /**
     * Lightweight fallback extracting wearables directly from {@link AvatarRenderState}'s vanilla
     * armor fields if the render state modifier was not populated (e.g. mannequin/custom preview).
     */
    public static @Nullable FbxWearableRenderData extractFallbackFromState(AvatarRenderState state) {
        FbxWearableRenderData data = null;
        data = recordStackInto(data, state.headEquipment);
        data = recordStackInto(data, state.chestEquipment);
        data = recordStackInto(data, state.legsEquipment);
        data = recordStackInto(data, state.feetEquipment);
        return data;
    }

    /**
     * Checks whether {@code entity} is currently wearing a {@code gas_mask} or
     * {@code tactical_gas_mask} in either its helmet slot or an optional Curios slot.
     */
    public static ItemStack findEquippedGasMask(@Nullable LivingEntity entity) {
        if (entity == null) {
            return ItemStack.EMPTY;
        }
        ItemStack head = entity.getItemBySlot(EquipmentSlot.HEAD);
        if (!head.isEmpty() && FbxWearableSlot.isGasMaskItem(BuiltInRegistries.ITEM.getKey(head.getItem()))) {
            return head;
        }
        if (isCuriosLoaded()) {
            try {
                return CuriosWearableReader.findEquippedGasMask(entity);
            } catch (Throwable ignored) {
            }
        }
        return ItemStack.EMPTY;
    }

    public boolean hasAnyEquipped() {
        return anyEquipped;
    }

    public boolean isEquipped(FbxWearableSlot slot) {
        return equipped[slot.ordinal()];
    }

    public int tintArgb(FbxWearableSlot slot) {
        return tintArgb[slot.ordinal()];
    }

    public float gloss(FbxWearableSlot slot) {
        return gloss[slot.ordinal()];
    }

    public boolean isCatsuitChestEquipped() {
        return catsuitChestEquipped;
    }

    public boolean isCatsuitLeggingsEquipped() {
        return catsuitLeggingsEquipped;
    }

    public int catsuitChestTint() {
        return catsuitChestTint;
    }

    public int catsuitLeggingsTint() {
        return catsuitLeggingsTint;
    }

    public float catsuitChestGloss() {
        return catsuitChestGloss;
    }

    public float catsuitLeggingsGloss() {
        return catsuitLeggingsGloss;
    }

    /**
     * Returns {@code true} iff an equipped {@code tactical_gas_mask} (vanilla {@code HEAD} or
     * Curios {@code head} slot) currently has {@link WearableRegistry#TACTICAL_NIGHT_VISION}
     * enabled, triggering full-bright cyan emissive NV optics.
     */
    public boolean isTacticalNightVisionActive() {
        return tacticalNightVisionActive;
    }

    static @Nullable FbxWearableRenderData recordStackInto(
            @Nullable FbxWearableRenderData existing,
            @Nullable ItemStack stack
    ) {
        if (stack == null || stack.isEmpty()) {
            return existing;
        }
        Identifier id = BuiltInRegistries.ITEM.getKey(stack.getItem());
        FbxWearableSlot slot = FbxWearableSlot.fromItemId(id);
        if (slot == null) {
            return existing;
        }
        FbxWearableRenderData data = existing != null ? existing : new FbxWearableRenderData();

        int tint = resolveRenderTint(stack);
        float glossVal = resolveGloss(stack);

        if (slot == FbxWearableSlot.CATSUIT) {
            if (FbxWearableSlot.isCatsuitChestItem(id)) {
                data.catsuitChestEquipped = true;
                data.catsuitChestTint = tint;
                data.catsuitChestGloss = glossVal;
            } else if (FbxWearableSlot.isCatsuitLeggingsItem(id)) {
                data.catsuitLeggingsEquipped = true;
                data.catsuitLeggingsTint = tint;
                data.catsuitLeggingsGloss = glossVal;
            }
        }

        if (slot == FbxWearableSlot.TACTICAL_GAS_MASK && resolveTacticalNightVision(stack)) {
            data.tacticalNightVisionActive = true;
        }

        int idx = slot.ordinal();
        data.equipped[idx] = true;
        data.tintArgb[idx] = tint;
        data.gloss[idx] = glossVal;
        data.anyEquipped = true;
        return data;
    }

    /**
     * Safely reads {@link WearableRegistry#TACTICAL_NIGHT_VISION} from a wearable stack, returning
     * {@code false} if absent or unbound.
     */
    public static boolean resolveTacticalNightVision(@Nullable ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return false;
        }
        try {
            return Boolean.TRUE.equals(stack.get(WearableRegistry.TACTICAL_NIGHT_VISION.get()));
        } catch (Throwable ignored) {
            return false;
        }
    }

    /**
     * Resolves the ARGB dye multiplier for a wearable stack.
     *
     * <p>When no custom dye has been applied (or the color equals the default obsidian black
     * {@link ModDataComponents#DEFAULT_LATEX_COLOR}), returns {@link #UNTINTED_WHITE} so the
     * handcrafted dark latex + bright steel hardware textures render at full fidelity without being
     * crushed to pitch black.
     */
    public static int resolveRenderTint(ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return UNTINTED_WHITE;
        }
        Integer custom = stack.get(ModDataComponents.LATEX_COLOR.get());
        if (custom != null) {
            int argb = ModDataComponents.normalizeArgb(custom);
            if (argb != ModDataComponents.DEFAULT_LATEX_COLOR && argb != UNTINTED_WHITE) {
                return argb;
            }
        }
        DyedItemColor vanillaDyed = stack.get(DataComponents.DYED_COLOR);
        if (vanillaDyed != null) {
            int argb = ModDataComponents.normalizeArgb(vanillaDyed.rgb());
            if (argb != ModDataComponents.DEFAULT_LATEX_COLOR && argb != UNTINTED_WHITE) {
                return argb;
            }
        }
        return UNTINTED_WHITE;
    }

    public static float resolveGloss(ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return ModDataComponents.DEFAULT_LATEX_GLOSS;
        }
        Float g = stack.get(ModDataComponents.LATEX_GLOSS.get());
        return g != null ? ModDataComponents.clampGloss(g) : ModDataComponents.DEFAULT_LATEX_GLOSS;
    }

    private static volatile Boolean curiosModPresent;

    private static boolean isCuriosLoaded() {
        if (!ModConfig.enableCuriosCompat()) {
            return false;
        }
        Boolean cached = curiosModPresent;
        if (cached != null) {
            return cached;
        }
        try {
            ModList list = ModList.get();
            if (list != null) {
                boolean loaded = list.isLoaded(ModIds.MOD_CURIOS);
                curiosModPresent = loaded;
                return loaded;
            }
            return false;
        } catch (Throwable ignored) {
            return false;
        }
    }
}
