package com.latexcraft.v2.utility;

import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.decor.ObsidianPortalWaystoneBlock;
import com.latexcraft.v2.dimension.ModDimensionV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v2.utility.ExplorationToolsMath.IntOffset;
import java.util.Set;
import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.core.BlockPos;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.network.chat.Component;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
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
import net.minecraft.world.level.block.state.BlockState;
import org.jetbrains.annotations.Nullable;

/**
 * Resonance Return Shard ({@code latexcraft:resonance_return_shard}).
 *
 * <p>Right-clicking teleports the wielder safely back to their bound
 * {@link ObsidianResonanceObeliskBlock} inside {@code latexcraft:latex_dimension} with crystal-chime
 * audio, violet-cyan arrival/departure particle spirals, and a 30-second ({@code 600}-tick)
 * cooldown.
 */
public final class ResonanceReturnShardItem extends Item {

    /** Return teleport cooldown in ticks (30 seconds). */
    public static final int RETURN_COOLDOWN_TICKS = 600;

    private static final DustParticleOptions WARP_VIOLET = new DustParticleOptions(0xB442FF, 1.25F);
    private static final DustParticleOptions WARP_CYAN = new DustParticleOptions(0x3CF2FF, 1.15F);
    private static final ThreadLocal<BlockPos.MutableBlockPos> LANDING_PROBE =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    public ResonanceReturnShardItem(Item.Properties properties) {
        super(properties);
    }

    public static Item.Properties applyProperties(Item.Properties properties) {
        return properties
                .stacksTo(1)
                .rarity(Rarity.RARE)
                .fireResistant();
    }

    /** Stores a bound obelisk coordinate inside the shard's {@link DataComponents#CUSTOM_DATA}. */
    public static void writeBinding(ItemStack stack, BlockPos pos, String dimensionId) {
        CustomData.update(DataComponents.CUSTOM_DATA, stack, tag -> {
            tag.putBoolean(ObsidianResonanceObeliskBlock.TAG_OBELISK_BOUND, true);
            tag.putInt(ObsidianResonanceObeliskBlock.TAG_OBELISK_X, pos.getX());
            tag.putInt(ObsidianResonanceObeliskBlock.TAG_OBELISK_Y, pos.getY());
            tag.putInt(ObsidianResonanceObeliskBlock.TAG_OBELISK_Z, pos.getZ());
            tag.putString(ObsidianResonanceObeliskBlock.TAG_OBELISK_DIM, dimensionId);
        });
    }

    /** Reads the shard's bound obelisk coordinate from {@link DataComponents#CUSTOM_DATA}, or {@code null}. */
    public static @Nullable BlockPos readBinding(ItemStack stack) {
        CustomData customData = stack.get(DataComponents.CUSTOM_DATA);
        if (customData == null || customData.isEmpty()) {
            return null;
        }
        CompoundTag tag = customData.copyTag();
        if (!tag.getBooleanOr(ObsidianResonanceObeliskBlock.TAG_OBELISK_BOUND, false)) {
            return null;
        }
        String dim = tag.getStringOr(ObsidianResonanceObeliskBlock.TAG_OBELISK_DIM, "");
        if (!ModDimensionV2.LATEX_DIMENSION_KEY.identifier().toString().equals(dim)) {
            return null;
        }
        return new BlockPos(
                tag.getIntOr(ObsidianResonanceObeliskBlock.TAG_OBELISK_X, 0),
                tag.getIntOr(ObsidianResonanceObeliskBlock.TAG_OBELISK_Y, 64),
                tag.getIntOr(ObsidianResonanceObeliskBlock.TAG_OBELISK_Z, 0)
        );
    }

    @Override
    public boolean isFoil(ItemStack stack) {
        return readBinding(stack) != null;
    }

    @Override
    public InteractionResult use(Level level, Player player, InteractionHand hand) {
        ItemStack stack = player.getItemInHand(hand);
        if (player.getCooldowns().isOnCooldown(stack)) {
            return InteractionResult.PASS;
        }

        if (level instanceof ServerLevel sourceLevel && player instanceof ServerPlayer serverPlayer) {
            if (ModEffectsV2.isRubberCaged(serverPlayer)) {
                serverPlayer.sendOverlayMessage(Component.translatableWithFallback(
                        "message.latexcraft.resonance_return_shard.caged",
                        "Cannot warp while trapped in a Rubber Cage!"
                ).withStyle(ChatFormatting.RED));
                return InteractionResult.SUCCESS;
            }

            BlockPos boundPos = readBinding(stack);
            if (boundPos == null) {
                boundPos = ObsidianResonanceObeliskBlock.readPlayerBinding(serverPlayer);
            }
            if (boundPos == null) {
                serverPlayer.sendOverlayMessage(Component.translatableWithFallback(
                        "message.latexcraft.resonance_return_shard.unbound",
                        "No Resonance Obelisk bound — right-click an Obsidian Resonance Obelisk in The Latex Dimension."
                ).withStyle(ChatFormatting.YELLOW));
                return InteractionResult.SUCCESS;
            }

            MinecraftServer server = sourceLevel.getServer();
            ServerLevel targetLevel = server.getLevel(ModDimensionV2.LATEX_DIMENSION_KEY);
            if (targetLevel == null) {
                serverPlayer.sendOverlayMessage(Component.translatableWithFallback(
                        "message.latexcraft.resonance_return_shard.dimension_unavailable",
                        "The Latex Dimension is currently unavailable."
                ).withStyle(ChatFormatting.RED));
                return InteractionResult.SUCCESS;
            }

            // Guard build height & world border BEFORE loading the anchor chunk to block OOB/tampered NBT
            if (targetLevel.isOutsideBuildHeight(boundPos)
                    || !targetLevel.getWorldBorder().isWithinBounds(boundPos)) {
                serverPlayer.sendOverlayMessage(Component.translatableWithFallback(
                        "message.latexcraft.resonance_return_shard.missing_obelisk",
                        "Your bound Obsidian Resonance Obelisk at [%s, %s, %s] is missing or destroyed.",
                        boundPos.getX(),
                        boundPos.getY(),
                        boundPos.getZ()
                ).withStyle(ChatFormatting.RED));
                return InteractionResult.SUCCESS;
            }

            // Load anchor chunk and confirm the obelisk or portal waystone block is still intact before teleporting
            targetLevel.getChunk(boundPos.getX() >> 4, boundPos.getZ() >> 4);
            BlockState anchorState = targetLevel.getBlockState(boundPos);
            if (!(anchorState.getBlock() instanceof ObsidianResonanceObeliskBlock
                    || anchorState.getBlock() instanceof ObsidianPortalWaystoneBlock)) {
                serverPlayer.sendOverlayMessage(Component.translatableWithFallback(
                        "message.latexcraft.resonance_return_shard.missing_obelisk",
                        "Your bound Obsidian Resonance Obelisk at [%s, %s, %s] is missing or destroyed.",
                        boundPos.getX(),
                        boundPos.getY(),
                        boundPos.getZ()
                ).withStyle(ChatFormatting.RED));
                return InteractionResult.SUCCESS;
            }

            BlockPos landingPos = findSafeLandingSpot(targetLevel, boundPos);
            double departX = serverPlayer.getX();
            double departY = serverPlayer.getY();
            double departZ = serverPlayer.getZ();

            // Departure resonance burst & chime
            spawnWarpSpiral(sourceLevel, departX, departY + 1.0, departZ);
            sourceLevel.playSound(
                    null,
                    departX,
                    departY,
                    departZ,
                    ModSoundsV2.DIM_CRYSTAL_CHIME.get(),
                    SoundSource.PLAYERS,
                    0.85F,
                    0.96F
            );

            double destX = landingPos.getX() + 0.5;
            double destY = landingPos.getY();
            double destZ = landingPos.getZ() + 0.5;
            serverPlayer.teleportTo(
                    targetLevel,
                    destX,
                    destY,
                    destZ,
                    Set.of(),
                    serverPlayer.getYRot(),
                    serverPlayer.getXRot(),
                    false
            );
            serverPlayer.resetFallDistance();

            // Sync shard tooltip binding if it came from player persistent data
            if (readBinding(stack) == null) {
                writeBinding(stack, boundPos, ModDimensionV2.LATEX_DIMENSION_KEY.identifier().toString());
            }

            // Arrival crystal-chime VFX & SFX
            spawnWarpSpiral(targetLevel, destX, destY + 1.0, destZ);
            targetLevel.playSound(
                    null,
                    destX,
                    destY,
                    destZ,
                    ModSoundsV2.DIM_CRYSTAL_CHIME.get(),
                    SoundSource.PLAYERS,
                    0.90F,
                    1.14F
            );
            targetLevel.playSound(
                    null,
                    destX,
                    destY,
                    destZ,
                    ModSoundsV2.PORTAL_HUM.get(),
                    SoundSource.PLAYERS,
                    0.55F,
                    1.18F
            );

            serverPlayer.sendOverlayMessage(Component.translatableWithFallback(
                    "message.latexcraft.resonance_return_shard.teleported",
                    "Returned to Resonance Obelisk [%s, %s, %s].",
                    boundPos.getX(),
                    boundPos.getY(),
                    boundPos.getZ()
            ).withStyle(ChatFormatting.AQUA, ChatFormatting.BOLD));

            serverPlayer.awardStat(Stats.ITEM_USED.get(this));
            serverPlayer.getCooldowns().addCooldown(stack, RETURN_COOLDOWN_TICKS);
        }

        return InteractionResult.SUCCESS;
    }

    private static BlockPos findSafeLandingSpot(ServerLevel level, BlockPos obeliskPos) {
        BlockPos.MutableBlockPos probe = LANDING_PROBE.get();
        int ox = obeliskPos.getX();
        int oy = obeliskPos.getY();
        int oz = obeliskPos.getZ();
        for (IntOffset offset : ExplorationToolsMath.OBELISK_LANDING_OFFSETS) {
            int x = ox + offset.dx();
            int y = oy + offset.dy();
            int z = oz + offset.dz();
            probe.set(x, y, z);
            if (level.isOutsideBuildHeight(probe)
                    || !level.getWorldBorder().isWithinBounds(probe)
                    || !level.isLoaded(probe)
                    || !isPassableSafe(level, probe)) {
                continue;
            }
            probe.set(x, y + 1, z);
            if (level.isOutsideBuildHeight(probe)
                    || !level.isLoaded(probe)
                    || !isPassableSafe(level, probe)) {
                continue;
            }
            probe.set(x, y - 1, z);
            if (level.isOutsideBuildHeight(probe)
                    || !level.isLoaded(probe)
                    || level.getBlockState(probe).getCollisionShape(level, probe).isEmpty()) {
                continue;
            }
            return probe.set(x, y, z).immutable();
        }
        int safeFallbackY = Math.min(oy + 1, level.getMaxY() - 2);
        return new BlockPos(ox, safeFallbackY, oz);
    }

    private static boolean isPassableSafe(ServerLevel level, BlockPos pos) {
        BlockState state = level.getBlockState(pos);
        return state.getCollisionShape(level, pos).isEmpty() && state.getFluidState().isEmpty();
    }

    private static void spawnWarpSpiral(ServerLevel level, double cx, double cy, double cz) {
        int steps = 20;
        for (int i = 0; i < steps; i++) {
            double angle = (Math.PI * 2.0 * i) / 10.0;
            double radius = 0.95 * (1.0 - (double) i / (steps * 1.4));
            double px = cx + Math.cos(angle) * radius;
            double py = cy - 0.7 + (i / (double) steps) * 1.8;
            double pz = cz + Math.sin(angle) * radius;
            DustParticleOptions dust = (i & 1) == 0 ? WARP_VIOLET : WARP_CYAN;
            level.sendParticles(dust, px, py, pz, 2, 0.04, 0.04, 0.04, 0.01);
            if (i % 4 == 0) {
                level.sendParticles(ParticleTypes.END_ROD, px, py, pz, 1, 0.05, 0.08, 0.05, 0.02);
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
        BlockPos bound = readBinding(stack);
        if (bound != null) {
            tooltipAdder.accept(Component.translatableWithFallback(
                    "tooltip.latexcraft.resonance_return_shard.bound",
                    "Bound Anchor: [%s, %s, %s]",
                    bound.getX(),
                    bound.getY(),
                    bound.getZ()
            ).withStyle(ChatFormatting.AQUA));
        } else {
            tooltipAdder.accept(Component.translatableWithFallback(
                    "tooltip.latexcraft.resonance_return_shard.unbound",
                    "Unbound — right-click an Obsidian Resonance Obelisk."
            ).withStyle(ChatFormatting.GRAY));
        }
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.resonance_return_shard.use",
                "Right-click to warp back to your bound obelisk in The Latex Dimension (30s cooldown)."
        ).withStyle(ChatFormatting.LIGHT_PURPLE));
    }
}
