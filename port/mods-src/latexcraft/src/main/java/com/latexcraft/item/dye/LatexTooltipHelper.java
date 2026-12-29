package com.latexcraft.item.dye;

import com.latexcraft.ModDataComponents;
import com.latexcraft.ModIds;
import com.latexcraft.item.armor.RubberSteelArmorItem;
import com.latexcraft.item.armor.WearableHelper;
import java.util.List;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.ChatFormatting;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.chat.Component;
import net.minecraft.network.chat.MutableComponent;
import net.minecraft.network.chat.contents.TranslatableContents;
import net.minecraft.resources.Identifier;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.DyedItemColor;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.event.entity.player.ItemTooltipEvent;
import org.jetbrains.annotations.Nullable;

/**
 * Enriches LatexCraft wearable tooltips with localized color name + hex swatch, 4-tier gloss
 * finish label, optional Curios slot badge, 3D FBX avatar model badge, and live Rubber-Insulation
 * set synergy progress.
 *
 * <p><strong>Dedicated-server &amp; optional-mod isolation:</strong> Contains ZERO client-side
 * rendering/UI, FBX-skins, or Curios package imports. Uses only common NeoForge
 * {@link ItemTooltipEvent} and {@link WearableHelper}.
 */
public final class LatexTooltipHelper {
    private static final String LEGACY_COLOR_TOOLTIP_KEY = "tooltip.latexcraft.latex_color";
    private static final String LEGACY_GLOSS_TOOLTIP_KEY = "tooltip.latexcraft.latex_gloss";

    public static final String KEY_COLOR_LINE = "tooltip.latexcraft.dye.color";
    public static final String KEY_GLOSS_TIER_LINE = "tooltip.latexcraft.dye.gloss_tier";
    public static final String KEY_BADGE_CURIOS = "tooltip.latexcraft.badge.curios";
    public static final String KEY_BADGE_FBX_3D = "tooltip.latexcraft.badge.fbx_3d";
    public static final String KEY_SYNERGY_COUNT = "tooltip.latexcraft.synergy.rubber_insulation_count";
    public static final String KEY_SYNERGY_HINT = "tooltip.latexcraft.synergy.rubber_insulation_hint";
    public static final String KEY_ADVANCED_HINT = "tooltip.latexcraft.dye.hint_advanced";

    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);

    private LatexTooltipHelper() {}

    /** Idempotently attaches tooltip enrichment to {@code NeoForge.EVENT_BUS}. */
    public static void register(IEventBus gameEventBus) {
        if (gameEventBus != null && REGISTERED.compareAndSet(false, true)) {
            gameEventBus.addListener(LatexTooltipHelper::onItemTooltip);
        }
    }

    /** Resolves the display ARGB color for a latex wearable stack. */
    public static int resolveDisplayColor(ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return ModDataComponents.DEFAULT_LATEX_COLOR;
        }
        DyedItemColor dyed = stack.get(DataComponents.DYED_COLOR);
        if (dyed != null) {
            return ModDataComponents.normalizeArgb(dyed.rgb());
        }
        Integer custom = stack.get(ModDataComponents.LATEX_COLOR.get());
        if (custom != null) {
            return ModDataComponents.normalizeArgb(custom);
        }
        return ModDataComponents.DEFAULT_LATEX_COLOR;
    }

    /** Resolves the clamped gloss intensity ({@code 0.0f..1.0f}) for a latex wearable stack. */
    public static float resolveDisplayGloss(ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return ModDataComponents.DEFAULT_LATEX_GLOSS;
        }
        Float gloss = stack.get(ModDataComponents.LATEX_GLOSS.get());
        return gloss != null ? ModDataComponents.clampGloss(gloss) : ModDataComponents.DEFAULT_LATEX_GLOSS;
    }

    /** Returns {@code true} if {@code stack} belongs to the 14-piece Rubber Insulation Set. */
    public static boolean isInsulationSetStack(@Nullable ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return false;
        }
        Item item = stack.getItem();
        if (item instanceof RubberSteelArmorItem) {
            return true;
        }
        Identifier key = BuiltInRegistries.ITEM.getKey(item);
        return ModIds.MOD_ID.equals(key.getNamespace())
                && LatexDyeMath.INSULATION_SET_IDS.contains(key.getPath());
    }

    /** Returns the optional Curios slot identifier for {@code stack}, or {@code null} if none. */
    public static @Nullable String getCuriosSlotForStack(@Nullable ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return null;
        }
        Identifier key = BuiltInRegistries.ITEM.getKey(stack.getItem());
        if (!ModIds.MOD_ID.equals(key.getNamespace())) {
            return null;
        }
        return LatexDyeMath.CURIOS_SLOT_BY_ITEM_ID.get(key.getPath());
    }

    /** Returns {@code true} if {@code stack} has a dedicated 3D FBX avatar model. */
    public static boolean hasFbx3dModel(@Nullable ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return false;
        }
        Identifier key = BuiltInRegistries.ITEM.getKey(stack.getItem());
        return ModIds.MOD_ID.equals(key.getNamespace())
                && LatexDyeMath.FBX_3D_WEARABLE_IDS.contains(key.getPath());
    }

    /**
     * Counts equipped Rubber-Insulation pieces on {@code entity} across armor slots, optional
     * Curios slots, and offhand fallbacks via {@link WearableHelper#findEquippedWearables}.
     */
    public static int countEquippedInsulationPieces(@Nullable LivingEntity entity) {
        if (entity == null) {
            return 0;
        }
        int count = 0;
        for (ItemStack equipped : WearableHelper.findEquippedWearables(entity)) {
            if (isInsulationSetStack(equipped)) {
                count++;
            }
        }
        return count;
    }

    /** Builds the rich localized color tooltip line (color name + uppercase {@code #RRGGBB} hex). */
    public static Component buildColorLine(int argb) {
        String hex = LatexDyeMath.formatHexRgb(argb);
        int readableRgb = LatexDyeMath.computeReadableTooltipRgb(argb);
        Component colorName = Component.translatableWithFallback(
                        LatexDyeMath.getColorTranslationKey(argb),
                        LatexDyeMath.getColorFallbackName(argb)
                )
                .withStyle(style -> style.withColor(readableRgb));
        Component hexPart = Component.literal(hex)
                .withStyle(style -> style.withColor(readableRgb));
        return Component.translatableWithFallback(
                        KEY_COLOR_LINE,
                        "Color: %s (%s)",
                        colorName,
                        hexPart
                )
                .withStyle(ChatFormatting.GRAY);
    }

    /** Builds the rich localized 4-tier gloss finish tooltip line (tier label + percentage). */
    public static Component buildGlossTierLine(float gloss) {
        float clamped = ModDataComponents.clampGloss(gloss);
        GlossTier tier = GlossTier.fromGloss(clamped);
        int pct = Math.round(clamped * 100.0f);
        Component tierLabel = Component.translatableWithFallback(
                        tier.translationKey(),
                        tier.fallbackLabel()
                )
                .withStyle(style -> style.withColor(tier.accentRgb()));
        return Component.translatableWithFallback(
                        KEY_GLOSS_TIER_LINE,
                        "Finish: %s (%s%%)",
                        tierLabel,
                        pct
                )
                .withStyle(ChatFormatting.GRAY);
    }

    /**
     * Builds the compact badge row combining the optional Curios slot badge and 3D FBX avatar
     * model badge, or returns {@code null} when neither badge applies.
     */
    public static @Nullable Component buildBadgeLine(@Nullable String curiosSlot, boolean hasFbx3d) {
        if (curiosSlot == null && !hasFbx3d) {
            return null;
        }
        MutableComponent row = Component.empty();
        if (curiosSlot != null) {
            Component slotName = Component.translatableWithFallback(
                    LatexDyeMath.getCuriosSlotTranslationKey(curiosSlot),
                    LatexDyeMath.getCuriosSlotFallbackName(curiosSlot)
            );
            row.append(
                    Component.translatableWithFallback(
                                    KEY_BADGE_CURIOS,
                                    "[Curios: %s]",
                                    slotName
                            )
                            .withStyle(ChatFormatting.GOLD)
            );
        }
        if (hasFbx3d) {
            if (curiosSlot != null) {
                row.append(Component.literal(" "));
            }
            row.append(
                    Component.translatableWithFallback(
                                    KEY_BADGE_FBX_3D,
                                    "[3D FBX Avatar]"
                            )
                            .withStyle(ChatFormatting.LIGHT_PURPLE)
            );
        }
        return row;
    }

    /** Builds the Rubber-Insulation set synergy hint line (live equipped count when player present). */
    public static Component buildSynergyLine(@Nullable Player player) {
        if (player != null) {
            int equipped = countEquippedInsulationPieces(player);
            boolean active = equipped >= LatexDyeMath.RUBBER_INSULATION_THRESHOLD;
            return Component.translatableWithFallback(
                            KEY_SYNERGY_COUNT,
                            "Rubber Insulation (%s/3+): -40% shock & poison resistance",
                            equipped
                    )
                    .withStyle(active ? ChatFormatting.GREEN : ChatFormatting.DARK_GRAY);
        }
        return Component.translatableWithFallback(
                        KEY_SYNERGY_HINT,
                        "Set Synergy (3+ pcs): -40% shock & poison resistance"
                )
                .withStyle(ChatFormatting.DARK_GRAY);
    }

    private static void onItemTooltip(ItemTooltipEvent event) {
        ItemStack stack = event.getItemStack();
        if (stack.isEmpty()) {
            return;
        }
        boolean dyeable = LatexDyeRecipe.isDyeableLatexWearable(stack);
        boolean insulation = isInsulationSetStack(stack);
        if (!dyeable && !insulation) {
            return;
        }

        List<Component> tooltip = event.getToolTip();
        Player player = event.getEntity();
        TooltipFlag flags = event.getFlags();

        if (dyeable) {
            int argb = resolveDisplayColor(stack);
            float gloss = resolveDisplayGloss(stack);
            Component colorLine = buildColorLine(argb);
            Component glossLine = buildGlossTierLine(gloss);

            int colorIdx = findTranslatableLineIndex(tooltip, LEGACY_COLOR_TOOLTIP_KEY);
            int glossIdx = findTranslatableLineIndex(tooltip, LEGACY_GLOSS_TOOLTIP_KEY);

            if (colorIdx >= 0) {
                tooltip.set(colorIdx, colorLine);
                if (glossIdx >= 0) {
                    tooltip.set(glossIdx, glossLine);
                } else {
                    tooltip.add(Math.min(colorIdx + 1, tooltip.size()), glossLine);
                }
            } else if (glossIdx >= 0) {
                tooltip.set(glossIdx, glossLine);
                tooltip.add(glossIdx, colorLine);
            } else {
                int insertAt = Math.min(1, tooltip.size());
                tooltip.add(insertAt, colorLine);
                tooltip.add(insertAt + 1, glossLine);
            }

            Component badges = buildBadgeLine(getCuriosSlotForStack(stack), hasFbx3dModel(stack));
            if (badges != null) {
                tooltip.add(badges);
            }
        }

        if (insulation) {
            tooltip.add(buildSynergyLine(player));
        }

        if (dyeable && flags.isAdvanced()) {
            tooltip.add(
                    Component.translatableWithFallback(
                                    KEY_ADVANCED_HINT,
                                    "Dye with dyes · Polish with Honeycomb/Raw Latex · Wash in Water Cauldron"
                            )
                            .withStyle(ChatFormatting.DARK_GRAY, ChatFormatting.ITALIC)
            );
        }
    }

    private static int findTranslatableLineIndex(List<Component> lines, String translationKey) {
        for (int i = 0; i < lines.size(); i++) {
            Component line = lines.get(i);
            if (line != null && line.getContents() instanceof TranslatableContents tc
                    && translationKey.equals(tc.getKey())) {
                return i;
            }
        }
        return -1;
    }
}
