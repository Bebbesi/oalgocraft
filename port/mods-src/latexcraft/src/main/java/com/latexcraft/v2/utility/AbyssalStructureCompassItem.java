package com.latexcraft.v2.utility;

import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.dimension.ModDimensionV2;
import com.latexcraft.v2.utility.ExplorationToolsMath.CompassOctant;
import com.latexcraft.v2.utility.ExplorationToolsMath.Vec3Point;
import com.latexcraft.v2.utility.ModExplorationToolsV4.MegaDungeonTarget;
import java.util.Optional;
import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Holder;
import net.minecraft.core.HolderSet;
import net.minecraft.core.Registry;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.core.registries.Registries;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.network.chat.Component;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundSource;
import net.minecraft.stats.Stats;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Rarity;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.CustomData;
import net.minecraft.world.item.component.TooltipDisplay;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.levelgen.structure.Structure;

/**
 * Mega-Dungeon Locator Compass ({@code latexcraft:abyssal_structure_compass}).
 *
 * <ul>
 *   <li><b>Sneak + Right-Click:</b> Cycles the active target across all 6 Latex Dimension
 *       Mega-Dungeons.</li>
 *   <li><b>Right-Click:</b> Locates the nearest matching Mega-Dungeon via
 *       {@link ServerLevel#findNearestMapStructure(HolderSet, BlockPos, int, boolean)} on a
 *       10-second ({@code 200}-tick) cooldown, displays exact compass direction &amp; distance in
 *       the action bar, and fires a guiding purple-and-cyan particle beam toward the destination.</li>
 * </ul>
 */
public final class AbyssalStructureCompassItem extends Item {

    public static final String TAG_TARGET_INDEX = "latexcraft_mega_target";

    /** Locate cooldown in ticks (10 seconds). */
    public static final int LOCATE_COOLDOWN_TICKS = 200;

    /** Short retry cooldown when no structure is found inside search radius (3 seconds). */
    public static final int NOT_FOUND_COOLDOWN_TICKS = 60;

    /** Chunk search radius passed to {@link ServerLevel#findNearestMapStructure}. */
    public static final int SEARCH_RADIUS_CHUNKS = 100;

    /** Length (blocks) and step count of the guiding particle beam. */
    public static final double BEAM_LENGTH_BLOCKS = 14.0;
    public static final int BEAM_STEPS = 24;

    // Static pre-allocated guiding beam DustParticleOptions (zero per-use GC churn)
    private static final DustParticleOptions BEAM_PURPLE = new DustParticleOptions(0xA838F4, 1.15F);
    private static final DustParticleOptions BEAM_CYAN = new DustParticleOptions(0x38F2FF, 1.05F);

    public AbyssalStructureCompassItem(Item.Properties properties) {
        super(properties);
    }

    public static Item.Properties applyProperties(Item.Properties properties) {
        return properties
                .stacksTo(1)
                .rarity(Rarity.RARE)
                .fireResistant();
    }

    /** Reads the selected {@link MegaDungeonTarget} from {@link DataComponents#CUSTOM_DATA}. */
    public static MegaDungeonTarget getSelectedTarget(ItemStack stack) {
        CustomData customData = stack.get(DataComponents.CUSTOM_DATA);
        if (customData == null || customData.isEmpty()) {
            return MegaDungeonTarget.byIndex(0);
        }
        CompoundTag tag = customData.copyTag();
        int idx = tag.getIntOr(TAG_TARGET_INDEX, 0);
        return MegaDungeonTarget.byIndex(idx);
    }

    /** Writes the selected {@link MegaDungeonTarget} index into {@link DataComponents#CUSTOM_DATA}. */
    public static void setSelectedTarget(ItemStack stack, MegaDungeonTarget target) {
        CustomData.update(DataComponents.CUSTOM_DATA, stack,
                tag -> tag.putInt(TAG_TARGET_INDEX, target.ordinal()));
    }

    @Override
    public InteractionResult use(Level level, Player player, InteractionHand hand) {
        ItemStack stack = player.getItemInHand(hand);

        // Sneak + Right-Click: cycle through all 6 Mega-Dungeon targets instantly
        if (player.isShiftKeyDown()) {
            if (level instanceof ServerLevel serverLevel) {
                MegaDungeonTarget current = getSelectedTarget(stack);
                int nextIdx = ExplorationToolsMath.cycleTargetIndex(
                        current.ordinal(),
                        MegaDungeonTarget.values().length
                );
                MegaDungeonTarget next = MegaDungeonTarget.byIndex(nextIdx);
                setSelectedTarget(stack, next);

                serverLevel.playSound(
                        null,
                        player.getX(),
                        player.getY(),
                        player.getZ(),
                        ModSoundsV2.DIM_CRYSTAL_CHIME.get(),
                        SoundSource.PLAYERS,
                        0.65F,
                        0.92F + next.ordinal() * 0.06F
                );
                Component dungeonName = Component.translatableWithFallback(
                        next.nameKey(),
                        next.fallbackEn()
                ).withStyle(next.accentColor(), ChatFormatting.BOLD);
                player.sendOverlayMessage(Component.translatableWithFallback(
                        "message.latexcraft.abyssal_structure_compass.cycled",
                        "Compass Target [%s/%s]: %s",
                        next.ordinal() + 1,
                        MegaDungeonTarget.values().length,
                        dungeonName
                ).withStyle(ChatFormatting.LIGHT_PURPLE));
            }
            return InteractionResult.SUCCESS;
        }

        if (player.getCooldowns().isOnCooldown(stack)) {
            return InteractionResult.PASS;
        }

        if (level instanceof ServerLevel serverLevel) {
            if (!serverLevel.dimension().equals(ModDimensionV2.LATEX_DIMENSION_KEY)) {
                player.sendOverlayMessage(Component.translatableWithFallback(
                        "message.latexcraft.abyssal_structure_compass.wrong_dimension",
                        "The Abyssal Structure Compass only resonates inside The Latex Dimension."
                ).withStyle(ChatFormatting.RED));
                return InteractionResult.SUCCESS;
            }

            MegaDungeonTarget target = getSelectedTarget(stack);
            BlockPos foundPos = null;
            Optional<Registry<Structure>> registryOpt = serverLevel.registryAccess().lookup(Registries.STRUCTURE);
            if (registryOpt.isPresent()) {
                Optional<Holder.Reference<Structure>> holderOpt = registryOpt.get().get(target.structureKey());
                if (holderOpt.isPresent() && serverLevel.isLoaded(player.blockPosition())) {
                    HolderSet<Structure> targetSet = HolderSet.direct(holderOpt.get());
                    foundPos = serverLevel.findNearestMapStructure(
                            targetSet,
                            player.blockPosition(),
                            SEARCH_RADIUS_CHUNKS,
                            false
                    );
                }
            }

            Component dungeonName = Component.translatableWithFallback(
                    target.nameKey(),
                    target.fallbackEn()
            ).withStyle(target.accentColor(), ChatFormatting.BOLD);

            if (foundPos == null) {
                serverLevel.playSound(
                        null,
                        player.getX(),
                        player.getY(),
                        player.getZ(),
                        ModSoundsV2.PORTAL_HUM.get(),
                        SoundSource.PLAYERS,
                        0.55F,
                        0.68F
                );
                player.sendOverlayMessage(Component.translatableWithFallback(
                        "message.latexcraft.abyssal_structure_compass.not_found",
                        "No %s detected within range.",
                        dungeonName
                ).withStyle(ChatFormatting.YELLOW));
                player.getCooldowns().addCooldown(stack, NOT_FOUND_COOLDOWN_TICKS);
                return InteractionResult.SUCCESS;
            }

            int playerX = player.blockPosition().getX();
            int playerZ = player.blockPosition().getZ();
            int targetX = foundPos.getX();
            int targetZ = foundPos.getZ();
            int distance = ExplorationToolsMath.computeHorizontalDistance(playerX, playerZ, targetX, targetZ);
            CompassOctant octant = ExplorationToolsMath.computeCompassOctant(
                    (double) targetX - playerX,
                    (double) targetZ - playerZ
            );

            Component dirComponent = Component.translatableWithFallback(
                    octant.langKey(),
                    octant.fallbackEn()
            ).withStyle(ChatFormatting.AQUA, ChatFormatting.BOLD);

            player.sendOverlayMessage(Component.translatableWithFallback(
                    "message.latexcraft.abyssal_structure_compass.located",
                    "%s — %s (%s blocks)",
                    dungeonName,
                    dirComponent,
                    distance
            ).withStyle(ChatFormatting.LIGHT_PURPLE));

            spawnGuidingBeam(serverLevel, player, targetX + 0.5, targetZ + 0.5);

            serverLevel.playSound(
                    null,
                    player.getX(),
                    player.getY(),
                    player.getZ(),
                    ModSoundsV2.DIM_CRYSTAL_CHIME.get(),
                    SoundSource.PLAYERS,
                    0.85F,
                    1.12F
            );

            player.awardStat(Stats.ITEM_USED.get(this));
            player.getCooldowns().addCooldown(stack, LOCATE_COOLDOWN_TICKS);
        }

        return InteractionResult.SUCCESS;
    }

    private static void spawnGuidingBeam(
            ServerLevel level,
            Player player,
            double targetX,
            double targetZ
    ) {
        double originX = player.getX();
        double originY = player.getY() + player.getEyeHeight() * 0.72;
        double originZ = player.getZ();
        for (int i = 0; i < BEAM_STEPS; i++) {
            Vec3Point pt = ExplorationToolsMath.sampleGuidingBeamPoint(
                    originX,
                    originY,
                    originZ,
                    targetX,
                    targetZ,
                    i,
                    BEAM_STEPS,
                    BEAM_LENGTH_BLOCKS
            );
            DustParticleOptions dust = (i & 1) == 0 ? BEAM_PURPLE : BEAM_CYAN;
            level.sendParticles(dust, pt.x(), pt.y(), pt.z(), 2, 0.05, 0.05, 0.05, 0.01);
            if (i % 4 == 0) {
                level.sendParticles(ParticleTypes.END_ROD, pt.x(), pt.y() + 0.08, pt.z(), 1, 0.03, 0.03, 0.03, 0.01);
            }
        }
    }

    @Override
    @SuppressWarnings("deprecation")
    public void appendHoverText(
            ItemStack stack,
            TooltipContext context,
            TooltipDisplay tooltipDisplay,
            Consumer<Component> tooltipAdder,
            TooltipFlag flag
    ) {
        super.appendHoverText(stack, context, tooltipDisplay, tooltipAdder, flag);
        MegaDungeonTarget target = getSelectedTarget(stack);
        Component dungeonName = Component.translatableWithFallback(
                target.nameKey(),
                target.fallbackEn()
        ).withStyle(target.accentColor());
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.abyssal_structure_compass.target",
                "Attuned Target: %s",
                dungeonName
        ).withStyle(ChatFormatting.LIGHT_PURPLE));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.abyssal_structure_compass.use",
                "Right-click in The Latex Dimension to locate (10s cooldown)."
        ).withStyle(ChatFormatting.AQUA));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.abyssal_structure_compass.cycle",
                "Sneak + Right-click to cycle all 10 Mega-Dungeons."
        ).withStyle(ChatFormatting.GRAY));
    }
}
