package com.latexcraft.item.armor;

import com.latexcraft.ModIds;
import java.util.Map;
import java.util.Optional;
import java.util.concurrent.ConcurrentHashMap;
import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.world.entity.EquipmentSlotGroup;
import net.minecraft.world.entity.ai.attributes.AttributeModifier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.ItemAttributeModifiers;
import net.minecraft.world.item.component.TooltipDisplay;
import net.minecraft.world.item.equipment.ArmorType;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.sounds.BlockSoundSet;
import net.minecraft.world.level.block.state.BlockState;

/**
 * Sculpted glossy stiletto heels.
 *
 * <p>Wearable in the vanilla boots slot OR optional Curios {@code feet} slot. Provides full goo
 * trap immunity, bonus jump strength, enhanced critical stomp knockback on falling attacks, and a
 * rhythmic {@code heel_click} audio cue when walking/sprinting on hard surfaces.
 */
public class LatexHeelsItem extends LatexWearableArmorItem {
    public static final double JUMP_STRENGTH_BONUS = 0.08;
    public static final float FALL_DAMAGE_MULTIPLIER = 0.85f;
    public static final float STOMP_CRIT_BONUS_MULTIPLIER = 0.15f;
    public static final double STOMP_KNOCKBACK_HORIZONTAL = 0.65;
    public static final double STOMP_KNOCKBACK_VERTICAL = 0.28;
    public static final double CURIO_ARMOR_BONUS = 1.0;

    public static final int HEEL_CLICK_WALK_INTERVAL_TICKS = 10;
    public static final int HEEL_CLICK_SPRINT_INTERVAL_TICKS = 6;
    public static final double HEEL_CLICK_MIN_HORIZONTAL_SPEED_SQ = 0.0025;

    public static final Identifier JUMP_MODIFIER_ID = ModIds.id("latex_heels_jump_strength");
    public static final Identifier CURIO_ARMOR_MODIFIER_ID = ModIds.id("latex_heels_curio_armor");

    /** Thread-safe O(1) cache avoiding repeated registry/string scans on every heel-click tick. */
    private static final Map<Block, Boolean> HARD_BLOCK_CACHE = new ConcurrentHashMap<>(64);

    public LatexHeelsItem(Properties properties) {
        super(properties);
    }

    public static ItemAttributeModifiers createHeelsAttributes() {
        return copyMaterialAttributes(ModArmorMaterials.LATEX, ArmorType.BOOTS)
                .add(
                        Attributes.JUMP_STRENGTH,
                        new AttributeModifier(
                                JUMP_MODIFIER_ID,
                                JUMP_STRENGTH_BONUS,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.FEET
                )
                .build();
    }

    // -------------------------------------------------------------------------
    // Pure-Java heel-click & stomp math helpers (unit-testable without MC init)
    // -------------------------------------------------------------------------

    /**
     * Determines whether a block sound set identifier (e.g., {@code "stone"},
     * {@code "minecraft:metal"}, {@code "wool"}, {@code "grass"}) represents a hard surface that
     * triggers rhythmic heel clicks.
     */
    public static boolean isHardSurfaceSoundId(String soundSetId) {
        return WearableLogic.isHardSurfaceSoundId(soundSetId);
    }

    /**
     * Computes boosted critical hit damage multiplier for a stiletto stomp fall-attack.
     */
    public static float computeStompCritMultiplier(float baseMultiplier) {
        return WearableLogic.computeStompCritMultiplier(baseMultiplier);
    }

    /**
     * Returns heel-click tick cadence based on sprinting state.
     */
    public static int getHeelClickInterval(boolean sprinting) {
        return sprinting ? HEEL_CLICK_SPRINT_INTERVAL_TICKS : HEEL_CLICK_WALK_INTERVAL_TICKS;
    }

    /**
     * Runtime check deciding whether stepping on {@code state} triggers the stiletto click sound.
     */
    @SuppressWarnings("deprecation")
    public static boolean isHardBlockForHeelClick(BlockState state) {
        if (state == null || state.isAir()) {
            return false;
        }
        Block block = state.getBlock();
        Boolean cached = HARD_BLOCK_CACHE.get(block);
        if (cached != null) {
            return cached;
        }
        Identifier blockId = BuiltInRegistries.BLOCK.getKey(block);
        String blockPath = blockId.getPath();
        boolean hard;
        // Explicit soft LatexCraft blocks never click
        if (WearableLogic.isSoftSurfaceToken(blockPath)) {
            hard = false;
        } else if (WearableLogic.isHardSurfaceToken(blockPath)) {
            // Explicit glossy hard LatexCraft blocks always click
            hard = true;
        } else {
            Optional<ResourceKey<BlockSoundSet>> sounds = state.getSounds();
            hard = sounds.isPresent()
                    ? isHardSurfaceSoundId(sounds.get().identifier().getPath())
                    : isHardSurfaceSoundId(blockPath);
        }
        HARD_BLOCK_CACHE.put(block, hard);
        return hard;
    }

    @Override
    public void appendHoverText(
            ItemStack stack,
            TooltipContext context,
            TooltipDisplay tooltipDisplay,
            Consumer<Component> tooltipAdder,
            TooltipFlag flag
    ) {
        tooltipAdder.accept(
                Component.translatableWithFallback(
                                "tooltip.latexcraft.heels.perk",
                                "Goo trap immunity, bonus jump, crit stomp knockback & heel clicks"
                        )
                        .withStyle(ChatFormatting.LIGHT_PURPLE)
        );
        super.appendHoverText(stack, context, tooltipDisplay, tooltipAdder, flag);
    }
}
