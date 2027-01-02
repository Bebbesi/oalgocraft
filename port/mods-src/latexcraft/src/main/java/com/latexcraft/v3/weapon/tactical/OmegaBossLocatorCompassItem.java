package com.latexcraft.v3.weapon.tactical;

import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.dimension.ModDimensionV2;
import com.latexcraft.v2.utility.ExplorationToolsMath;
import com.latexcraft.v2.utility.ExplorationToolsMath.CompassOctant;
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
 * Omega Boss Locator Compass ({@code latexcraft:v3_omega_boss_locator_compass}).
 *
 * <ul>
 *   <li><b>Shift + Right-Click:</b> Cycles smoothly through all 15 Wave 2 destinations (6 Boss
 *       Mega-Arenas, 3 Colossal Fanatic Cathedrals, and 6 Underground Dungeons).</li>
 *   <li><b>Right-Click:</b> Locates the nearest matching structure inside
 *       {@code latexcraft:latex_dimension} via
 *       {@link ServerLevel#findNearestMapStructure(HolderSet, BlockPos, int, boolean)} on a gentle
 *       8-second ({@code 160}-tick) cooldown, displays a clean EN/IT distance &amp; direction
 *       actionbar message, and emits a themed guiding particle beam.</li>
 * </ul>
 */
public final class OmegaBossLocatorCompassItem extends Item {

    public static final String TAG_TARGET_INDEX = "latexcraft_omega_target";

    // Pre-allocated static guiding beam particles per category (zero per-use allocation)
    private static final DustParticleOptions BEAM_BOSS_GOLD = new DustParticleOptions(0xE6A834, 1.15F);
    private static final DustParticleOptions BEAM_BOSS_CRIMSON = new DustParticleOptions(0xDF3858, 1.10F);
    private static final DustParticleOptions BEAM_CATHEDRAL_VIOLET = new DustParticleOptions(0xB442F0, 1.12F);
    private static final DustParticleOptions BEAM_DUNGEON_CYAN = new DustParticleOptions(0x32DCE8, 1.08F);

    public OmegaBossLocatorCompassItem(Item.Properties properties) {
        super(properties);
    }

    public static Item.Properties applyProperties(Item.Properties properties) {
        return properties
                .stacksTo(1)
                .rarity(Rarity.EPIC)
                .fireResistant();
    }

    /** Reads the currently selected {@link OmegaBossTarget} from {@link DataComponents#CUSTOM_DATA}. */
    public static OmegaBossTarget getSelectedTarget(ItemStack stack) {
        CustomData customData = stack.get(DataComponents.CUSTOM_DATA);
        if (customData == null || customData.isEmpty()) {
            return OmegaBossTarget.byIndex(0);
        }
        CompoundTag tag = customData.copyTag();
        int idx = tag.getIntOr(TAG_TARGET_INDEX, 0);
        return OmegaBossTarget.byIndex(idx);
    }

    /** Persists the selected {@link OmegaBossTarget} index into {@link DataComponents#CUSTOM_DATA}. */
    public static void setSelectedTarget(ItemStack stack, OmegaBossTarget target) {
        CustomData.update(DataComponents.CUSTOM_DATA, stack,
                tag -> tag.putInt(TAG_TARGET_INDEX, target.ordinal()));
    }

    @Override
    public InteractionResult use(Level level, Player player, InteractionHand hand) {
        ItemStack stack = player.getItemInHand(hand);

        // Shift + Right-Click: cycle through all 15 Wave 2 Boss Mega-Arenas, Cathedrals & Dungeons
        if (player.isShiftKeyDown()) {
            if (level instanceof ServerLevel serverLevel) {
                OmegaBossTarget current = getSelectedTarget(stack);
                int total = OmegaBossTarget.values().length;
                int nextIdx = TacticalGearMath.cycleTargetIndex(current.ordinal(), total);
                OmegaBossTarget next = OmegaBossTarget.byIndex(nextIdx);
                setSelectedTarget(stack, next);

                serverLevel.playSound(
                        null,
                        player.getX(),
                        player.getY(),
                        player.getZ(),
                        ModSoundsV2.DIM_CRYSTAL_CHIME.get(),
                        SoundSource.PLAYERS,
                        0.60F,
                        0.88F + (next.ordinal() * 0.035F)
                );

                Component categoryComp = Component.translatableWithFallback(
                        next.category().langKey(),
                        next.category().fallbackEn()
                ).withStyle(next.category().color());
                Component targetComp = Component.translatableWithFallback(
                        next.nameKey(),
                        next.fallbackEn()
                ).withStyle(next.accentColor(), ChatFormatting.BOLD);

                player.sendOverlayMessage(Component.translatableWithFallback(
                        "message.latexcraft.v3_omega_boss_locator_compass.cycled",
                        "Omega Target [%s/%s] (%s): %s",
                        next.ordinal() + 1,
                        total,
                        categoryComp,
                        targetComp
                ).withStyle(ChatFormatting.GOLD));
            }
            return InteractionResult.SUCCESS;
        }

        if (player.getCooldowns().isOnCooldown(stack)) {
            return InteractionResult.PASS;
        }

        if (level instanceof ServerLevel serverLevel) {
            if (!serverLevel.dimension().equals(ModDimensionV2.LATEX_DIMENSION_KEY)) {
                player.sendOverlayMessage(Component.translatableWithFallback(
                        "message.latexcraft.v3_omega_boss_locator_compass.wrong_dimension",
                        "The Omega Boss Locator Compass only resonates inside The Latex Dimension."
                ).withStyle(ChatFormatting.RED));
                return InteractionResult.SUCCESS;
            }

            OmegaBossTarget target = getSelectedTarget(stack);
            BlockPos foundPos = null;
            Optional<Registry<Structure>> registryOpt = serverLevel.registryAccess().lookup(Registries.STRUCTURE);
            if (registryOpt.isPresent()) {
                Optional<Holder.Reference<Structure>> holderOpt = registryOpt.get().get(target.structureKey());
                if (holderOpt.isPresent() && serverLevel.isLoaded(player.blockPosition())) {
                    HolderSet<Structure> targetSet = HolderSet.direct(holderOpt.get());
                    foundPos = serverLevel.findNearestMapStructure(
                            targetSet,
                            player.blockPosition(),
                            TacticalGearMath.OMEGA_COMPASS_SEARCH_RADIUS_CHUNKS,
                            false
                    );
                }
            }

            Component targetComp = Component.translatableWithFallback(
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
                        0.50F,
                        0.72F
                );
                player.sendOverlayMessage(Component.translatableWithFallback(
                        "message.latexcraft.v3_omega_boss_locator_compass.not_found",
                        "No %s detected within search range.",
                        targetComp
                ).withStyle(ChatFormatting.YELLOW));
                player.getCooldowns().addCooldown(stack, TacticalGearMath.OMEGA_COMPASS_NOT_FOUND_COOLDOWN_TICKS);
                return InteractionResult.SUCCESS;
            }

            int px = player.blockPosition().getX();
            int pz = player.blockPosition().getZ();
            int tx = foundPos.getX();
            int tz = foundPos.getZ();
            int distance = ExplorationToolsMath.computeHorizontalDistance(px, pz, tx, tz);
            CompassOctant octant = ExplorationToolsMath.computeCompassOctant(
                    (double) tx - px,
                    (double) tz - pz
            );

            Component dirComp = Component.translatableWithFallback(
                    octant.langKey(),
                    octant.fallbackEn()
            ).withStyle(ChatFormatting.AQUA, ChatFormatting.BOLD);

            player.sendOverlayMessage(Component.translatableWithFallback(
                    "message.latexcraft.v3_omega_boss_locator_compass.located",
                    "%s — %s (%s blocks)",
                    targetComp,
                    dirComp,
                    distance
            ).withStyle(ChatFormatting.GOLD));

            spawnGuidingBeam(serverLevel, player, target.category(), tx + 0.5, tz + 0.5);

            serverLevel.playSound(
                    null,
                    player.getX(),
                    player.getY(),
                    player.getZ(),
                    ModSoundsV2.DIM_CRYSTAL_CHIME.get(),
                    SoundSource.PLAYERS,
                    0.78F,
                    1.16F
            );

            player.awardStat(Stats.ITEM_USED.get(this));
            player.getCooldowns().addCooldown(stack, TacticalGearMath.OMEGA_COMPASS_LOCATE_COOLDOWN_TICKS);
        }

        return InteractionResult.SUCCESS;
    }

    private static void spawnGuidingBeam(
            ServerLevel level,
            Player player,
            OmegaBossTarget.Category category,
            double targetX,
            double targetZ
    ) {
        DustParticleOptions primary = switch (category) {
            case BOSS_ARENA -> BEAM_BOSS_GOLD;
            case FANATIC_CATHEDRAL -> BEAM_CATHEDRAL_VIOLET;
            case UNDERGROUND_DUNGEON -> BEAM_DUNGEON_CYAN;
        };
        DustParticleOptions secondary = switch (category) {
            case BOSS_ARENA -> BEAM_BOSS_CRIMSON;
            case FANATIC_CATHEDRAL -> BEAM_BOSS_GOLD;
            case UNDERGROUND_DUNGEON -> BEAM_CATHEDRAL_VIOLET;
        };

        double ox = player.getX();
        double oy = player.getY() + player.getEyeHeight() * 0.74;
        double oz = player.getZ();
        for (int i = 0; i < TacticalGearMath.OMEGA_COMPASS_BEAM_STEPS; i++) {
            TacticalGearMath.Vec3d pt = TacticalGearMath.sampleGuidingBeamPoint(
                    ox,
                    oy,
                    oz,
                    targetX,
                    targetZ,
                    i,
                    TacticalGearMath.OMEGA_COMPASS_BEAM_STEPS,
                    TacticalGearMath.OMEGA_COMPASS_BEAM_LENGTH_BLOCKS
            );
            DustParticleOptions dust = (i & 1) == 0 ? primary : secondary;
            level.sendParticles(dust, pt.x(), pt.y(), pt.z(), 2, 0.04, 0.04, 0.04, 0.01);
            if ((i & 3) == 0) {
                level.sendParticles(ParticleTypes.END_ROD, pt.x(), pt.y() + 0.08, pt.z(), 1, 0.02, 0.02, 0.02, 0.01);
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
        OmegaBossTarget target = getSelectedTarget(stack);
        Component categoryComp = Component.translatableWithFallback(
                target.category().langKey(),
                target.category().fallbackEn()
        ).withStyle(target.category().color());
        Component targetComp = Component.translatableWithFallback(
                target.nameKey(),
                target.fallbackEn()
        ).withStyle(target.accentColor());

        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.v3_omega_boss_locator_compass.target",
                "Attuned (%s): %s",
                categoryComp,
                targetComp
        ).withStyle(ChatFormatting.GOLD));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.v3_omega_boss_locator_compass.use",
                "Right-click in The Latex Dimension to locate (8s cooldown)."
        ).withStyle(ChatFormatting.AQUA));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.v3_omega_boss_locator_compass.cycle",
                "Shift + Right-click to cycle 6 Boss Mega-Arenas, 3 Cathedrals & 6 Dungeons."
        ).withStyle(ChatFormatting.GRAY));
    }
}
