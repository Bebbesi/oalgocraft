package com.latexcraft.v2.mob.v8.mount;

import com.latexcraft.v2.ModSoundsV2;
import java.util.Objects;
import java.util.Set;
import java.util.UUID;
import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.core.BlockPos;
import net.minecraft.core.SectionPos;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.network.chat.Component;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundSource;
import net.minecraft.stats.Stats;
import net.minecraft.util.Mth;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntitySpawnReason;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Rarity;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.CustomData;
import net.minecraft.world.item.component.TooltipDisplay;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.border.WorldBorder;
import org.jetbrains.annotations.Nullable;

/**
 * Reusable summon/recall/dismiss item for Wave {@code v1.0.66} (V8) Rideable Mounts:
 * <ul>
 *   <li>{@code latexcraft:velvet_bridle_whistle} — summons, recalls, or dismisses the player's
 *       bonded {@link ObsidianVelvetSteedEntity}.</li>
 *   <li>{@code latexcraft:abyssal_manta_lure} — summons, recalls, or dismisses the player's
 *       bonded {@link AbyssalMantaMountEntity}.</li>
 * </ul>
 *
 * <p>Strictly dedicated-server safe (zero client imports) and zero-GC on particle options.
 */
public final class MountSummonItem extends Item {

    public static final String TAG_MOUNT_UUID = "latexcraft_mount_uuid";
    public static final int SUMMON_COOLDOWN_TICKS = 100;
    public static final int DISMISS_COOLDOWN_TICKS = 20;
    public static final float RECALL_HEAL_AMOUNT = 6.0F;
    public static final double SUMMON_DISTANCE = 2.4;

    private static final DustParticleOptions STEED_GOLD_DUST =
            new DustParticleOptions(0xE8B85C, 1.05F);
    private static final DustParticleOptions STEED_VELVET_DUST =
            new DustParticleOptions(0xD85CA8, 0.95F);
    private static final DustParticleOptions MANTA_CYAN_DUST =
            new DustParticleOptions(0x38E2F4, 1.05F);
    private static final DustParticleOptions MANTA_VIOLET_DUST =
            new DustParticleOptions(0xC664EC, 0.95F);

    private static final ThreadLocal<BlockPos.MutableBlockPos> PLACEMENT_PROBE =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    public enum MountKind {
        OBSIDIAN_VELVET_STEED(
                ModMountsV8.VELVET_BRIDLE_WHISTLE_ID,
                ObsidianVelvetSteedEntity.ENTITY_ID,
                "entity.latexcraft.obsidian_velvet_steed",
                "Obsidian Velvet Steed",
                "tooltip.latexcraft.velvet_bridle_whistle.lore",
                "Summons an obsidian-gold spirit steed that gallops cleanly over liquid latex.",
                "tooltip.latexcraft.velvet_bridle_whistle.usage",
                "Right-click: Summon / Recall · Sneak + Right-click: Dismiss",
                ChatFormatting.GOLD,
                STEED_GOLD_DUST,
                STEED_VELVET_DUST,
                1.18F
        ),
        ABYSSAL_MANTA_MOUNT(
                ModMountsV8.ABYSSAL_MANTA_LURE_ID,
                AbyssalMantaMountEntity.ENTITY_ID,
                "entity.latexcraft.abyssal_manta_mount",
                "Abyssal Manta Mount",
                "tooltip.latexcraft.abyssal_manta_lure.lore",
                "Summons a bioluminescent abyssal manta that swims through latex fluids and glides off cliffs.",
                "tooltip.latexcraft.abyssal_manta_lure.usage",
                "Right-click: Summon / Recall · Sneak + Right-click: Dismiss",
                ChatFormatting.AQUA,
                MANTA_CYAN_DUST,
                MANTA_VIOLET_DUST,
                1.04F
        );

        private final String itemId;
        private final String entityId;
        private final String entityLangKey;
        private final String entityFallbackEn;
        private final String loreKey;
        private final String loreFallbackEn;
        private final String usageKey;
        private final String usageFallbackEn;
        private final ChatFormatting accentColor;
        private final DustParticleOptions primaryDust;
        private final DustParticleOptions secondaryDust;
        private final float chimePitch;

        MountKind(
                String itemId,
                String entityId,
                String entityLangKey,
                String entityFallbackEn,
                String loreKey,
                String loreFallbackEn,
                String usageKey,
                String usageFallbackEn,
                ChatFormatting accentColor,
                DustParticleOptions primaryDust,
                DustParticleOptions secondaryDust,
                float chimePitch
        ) {
            this.itemId = itemId;
            this.entityId = entityId;
            this.entityLangKey = entityLangKey;
            this.entityFallbackEn = entityFallbackEn;
            this.loreKey = loreKey;
            this.loreFallbackEn = loreFallbackEn;
            this.usageKey = usageKey;
            this.usageFallbackEn = usageFallbackEn;
            this.accentColor = accentColor;
            this.primaryDust = primaryDust;
            this.secondaryDust = secondaryDust;
            this.chimePitch = chimePitch;
        }

        public String itemId() {
            return this.itemId;
        }

        public String entityId() {
            return this.entityId;
        }

        public String entityLangKey() {
            return this.entityLangKey;
        }

        public String entityFallbackEn() {
            return this.entityFallbackEn;
        }

        public String loreKey() {
            return this.loreKey;
        }

        public String loreFallbackEn() {
            return this.loreFallbackEn;
        }

        public String usageKey() {
            return this.usageKey;
        }

        public String usageFallbackEn() {
            return this.usageFallbackEn;
        }

        public ChatFormatting accentColor() {
            return this.accentColor;
        }

        public DustParticleOptions primaryDust() {
            return this.primaryDust;
        }

        public DustParticleOptions secondaryDust() {
            return this.secondaryDust;
        }

        public float chimePitch() {
            return this.chimePitch;
        }

        public boolean matchesEntity(Entity entity) {
            return switch (this) {
                case OBSIDIAN_VELVET_STEED -> entity instanceof ObsidianVelvetSteedEntity;
                case ABYSSAL_MANTA_MOUNT -> entity instanceof AbyssalMantaMountEntity;
            };
        }
    }

    private final MountKind mountKind;

    public MountSummonItem(MountKind mountKind, Item.Properties properties) {
        super(properties);
        this.mountKind = Objects.requireNonNull(mountKind, "mountKind must not be null");
    }

    public static Item.Properties applyProperties(Item.Properties properties) {
        return properties
                .stacksTo(1)
                .rarity(Rarity.RARE)
                .fireResistant();
    }

    public MountKind getMountKind() {
        return this.mountKind;
    }

    public static @Nullable UUID getBoundMountUuid(ItemStack stack) {
        CustomData customData = stack.get(DataComponents.CUSTOM_DATA);
        if (customData == null || customData.isEmpty()) {
            return null;
        }
        CompoundTag tag = customData.copyTag();
        String raw = tag.getStringOr(TAG_MOUNT_UUID, "");
        if (raw.isEmpty()) {
            return null;
        }
        try {
            return UUID.fromString(raw);
        } catch (IllegalArgumentException ignored) {
            return null;
        }
    }

    public static void setBoundMountUuid(ItemStack stack, @Nullable UUID uuid) {
        CustomData.update(DataComponents.CUSTOM_DATA, stack, tag -> {
            if (uuid == null) {
                tag.remove(TAG_MOUNT_UUID);
            } else {
                tag.putString(TAG_MOUNT_UUID, uuid.toString());
            }
        });
    }

    @Override
    public InteractionResult use(Level level, Player player, InteractionHand hand) {
        ItemStack stack = player.getItemInHand(hand);
        if (player.getCooldowns().isOnCooldown(stack)) {
            return InteractionResult.PASS;
        }

        if (!(level instanceof ServerLevel serverLevel)) {
            return InteractionResult.SUCCESS;
        }

        Component mountName = Component.translatableWithFallback(
                this.mountKind.entityLangKey(),
                this.mountKind.entityFallbackEn()
        ).withStyle(this.mountKind.accentColor(), ChatFormatting.BOLD);

        SummonedMountRegistryV8SavedData registry = SummonedMountRegistryV8SavedData.get(serverLevel);
        UUID stackUuid = getBoundMountUuid(stack);
        UUID registryUuid = registry != null ? registry.getActiveMount(player.getUUID(), this.mountKind) : null;
        UUID lookupUuid = registryUuid != null ? registryUuid : stackUuid;

        Entity existing = findMountAcrossLevels(serverLevel, lookupUuid);
        if (existing == null && stackUuid != null && !stackUuid.equals(lookupUuid)) {
            existing = findMountAcrossLevels(serverLevel, stackUuid);
        }
        boolean validExisting = existing != null && existing.isAlive() && this.mountKind.matchesEntity(existing);

        // Sneak + Right-Click: cleanly dismiss active bonded mount across ALL dimensions (and mark unloaded ones dismissed!)
        if (player.isShiftKeyDown()) {
            boolean hadTrackedMount = validExisting || registryUuid != null || stackUuid != null;
            if (validExisting) {
                existing.ejectPassengers();
                if (existing.level() instanceof ServerLevel existingLevel) {
                    spawnSummonBurst(existingLevel, existing.getX(), existing.getY() + 0.8, existing.getZ());
                }
                existing.discard();
            }
            if (hadTrackedMount) {
                if (registry != null) {
                    registry.markDismissed(player.getUUID(), this.mountKind);
                }
                setBoundMountUuid(stack, null);
                serverLevel.playSound(
                        null, player.getX(), player.getY(), player.getZ(),
                        ModSoundsV2.DIM_CRYSTAL_CHIME.get(), SoundSource.PLAYERS,
                        0.62F, this.mountKind.chimePitch() * 0.82F
                );
                player.sendOverlayMessage(Component.translatableWithFallback(
                        "message.latexcraft.mount.dismissed",
                        "%s dismissed safely.",
                        mountName
                ).withStyle(ChatFormatting.GRAY));
                player.getCooldowns().addCooldown(stack, DISMISS_COOLDOWN_TICKS);
            } else {
                setBoundMountUuid(stack, null);
                player.sendOverlayMessage(Component.translatableWithFallback(
                        "message.latexcraft.mount.none_active",
                        "No active %s to dismiss in this dimension.",
                        mountName
                ).withStyle(ChatFormatting.YELLOW));
            }
            return InteractionResult.SUCCESS;
        }

        // Compute collision-safe spawn point ~2.4 blocks in front of the player
        double spawnX = player.getX() + MountPhysicsV8Math.computeSummonOffsetX(player.getYRot(), SUMMON_DISTANCE);
        double spawnZ = player.getZ() + MountPhysicsV8Math.computeSummonOffsetZ(player.getYRot(), SUMMON_DISTANCE);
        WorldBorder border = serverLevel.getWorldBorder();
        double minBorderX = border.getMinX() + 2.0;
        double maxBorderX = border.getMaxX() - 2.0;
        double minBorderZ = border.getMinZ() + 2.0;
        double maxBorderZ = border.getMaxZ() - 2.0;
        spawnX = minBorderX <= maxBorderX ? Math.clamp(spawnX, minBorderX, maxBorderX) : border.getCenterX();
        spawnZ = minBorderZ <= maxBorderZ ? Math.clamp(spawnZ, minBorderZ, maxBorderZ) : border.getCenterZ();
        double spawnY = resolveSafeSummonY(serverLevel, spawnX, player.getY(), spawnZ);
        if (!Double.isFinite(spawnY)) {
            spawnX = player.getX();
            spawnY = player.getY();
            spawnZ = player.getZ();
        }

        float facingYaw = player.getYRot();

        // Recall existing bonded mount if alive in the current or any other loaded dimension
        if (validExisting && existing instanceof Mob existingMob) {
            existingMob.ejectPassengers();
            boolean recalled = true;
            if (existingMob.level() == serverLevel) {
                existingMob.snapTo(spawnX, spawnY, spawnZ, facingYaw, 0.0F);
                existingMob.setDeltaMovement(0.0, 0.0, 0.0);
                existingMob.resetFallDistance();
                existingMob.heal(RECALL_HEAL_AMOUNT);
                if (registry != null) {
                    registry.setActiveMount(player.getUUID(), this.mountKind, existingMob.getUUID());
                }
                setBoundMountUuid(stack, existingMob.getUUID());
            } else {
                boolean moved = existingMob.teleportTo(
                        serverLevel, spawnX, spawnY, spawnZ, Set.of(), facingYaw, 0.0F, false);
                if (moved) {
                    Entity movedEntity = serverLevel.getEntity(existingMob.getUUID());
                    if (movedEntity instanceof Mob movedMob) {
                        movedMob.setDeltaMovement(0.0, 0.0, 0.0);
                        movedMob.resetFallDistance();
                        movedMob.heal(RECALL_HEAL_AMOUNT);
                    }
                    if (registry != null) {
                        registry.setActiveMount(player.getUUID(), this.mountKind, existingMob.getUUID());
                    }
                    setBoundMountUuid(stack, existingMob.getUUID());
                } else {
                    // Discard old cross-dimension instance cleanly and fall through to summon fresh
                    existingMob.discard();
                    recalled = false;
                }
            }
            if (recalled) {
                spawnSummonBurst(serverLevel, spawnX, spawnY + 0.85, spawnZ);
                serverLevel.playSound(
                        null, spawnX, spawnY, spawnZ,
                        ModSoundsV2.DIM_CRYSTAL_CHIME.get(), SoundSource.PLAYERS,
                        0.78F, this.mountKind.chimePitch()
                );
                player.sendOverlayMessage(Component.translatableWithFallback(
                        "message.latexcraft.mount.recalled",
                        "%s answers your call — right-click to mount!",
                        mountName
                ).withStyle(this.mountKind.accentColor()));
                player.getCooldowns().addCooldown(stack, SUMMON_COOLDOWN_TICKS);
                player.awardStat(Stats.ITEM_USED.get(this));
                return InteractionResult.SUCCESS;
            }
        }

        // Summon a fresh bonded mount (registering in SavedData so any older unloaded copy discards on reload)
        EntityType<? extends Mob> entityType = ModMountsV8.resolveEntityType(this.mountKind);
        if (entityType == null) {
            player.sendOverlayMessage(Component.translatableWithFallback(
                    "message.latexcraft.mount.no_space",
                    "Cannot summon %s here.",
                    mountName
            ).withStyle(ChatFormatting.RED));
            return InteractionResult.FAIL;
        }

        Mob freshMount = entityType.create(serverLevel, EntitySpawnReason.SPAWN_ITEM_USE);
        if (freshMount == null) {
            return InteractionResult.FAIL;
        }
        freshMount.snapTo(spawnX, spawnY, spawnZ, facingYaw, 0.0F);
        if (freshMount instanceof ObsidianVelvetSteedEntity steed) {
            steed.bindOwner(player.getUUID(), true);
        } else if (freshMount instanceof AbyssalMantaMountEntity manta) {
            manta.bindOwner(player.getUUID(), true);
        }

        if (!serverLevel.addFreshEntity(freshMount)) {
            return InteractionResult.FAIL;
        }
        if (registry != null) {
            registry.setActiveMount(player.getUUID(), this.mountKind, freshMount.getUUID());
        }
        setBoundMountUuid(stack, freshMount.getUUID());
        spawnSummonBurst(serverLevel, spawnX, spawnY + 0.85, spawnZ);
        serverLevel.playSound(
                null, spawnX, spawnY, spawnZ,
                ModSoundsV2.DIM_CRYSTAL_CHIME.get(), SoundSource.PLAYERS,
                0.82F, this.mountKind.chimePitch()
        );
        player.sendOverlayMessage(Component.translatableWithFallback(
                "message.latexcraft.mount.summoned",
                "%s summoned — right-click to mount!",
                mountName
        ).withStyle(this.mountKind.accentColor()));
        player.getCooldowns().addCooldown(stack, SUMMON_COOLDOWN_TICKS);
        player.awardStat(Stats.ITEM_USED.get(this));
        return InteractionResult.SUCCESS;
    }

    /** Searches all loaded server dimensions for the live mount matching {@code uuid}. */
    private @Nullable Entity findMountAcrossLevels(ServerLevel currentLevel, @Nullable UUID uuid) {
        if (uuid == null) {
            return null;
        }
        Entity local = currentLevel.getEntity(uuid);
        if (local != null && local.isAlive() && this.mountKind.matchesEntity(local)) {
            return local;
        }
        MinecraftServer server = currentLevel.getServer();
        if (server == null) {
            return null;
        }
        for (ServerLevel lvl : server.getAllLevels()) {
            if (lvl == currentLevel) {
                continue;
            }
            Entity found = lvl.getEntity(uuid);
            if (found != null && found.isAlive() && this.mountKind.matchesEntity(found)) {
                return found;
            }
        }
        return null;
    }

    private double resolveSafeSummonY(ServerLevel level, double x, double refY, double z) {
        int bx = Mth.floor(x);
        int bz = Mth.floor(z);
        if (!level.hasChunk(SectionPos.blockToSectionCoord(bx), SectionPos.blockToSectionCoord(bz))) {
            return Double.NaN;
        }
        BlockPos.MutableBlockPos probe = PLACEMENT_PROBE.get();
        int baseY = Mth.floor(refY);
        for (int dy = 0; dy <= 2; dy++) {
            int testY = baseY + dy;
            probe.set(bx, testY, bz);
            if (level.isOutsideBuildHeight(probe) || !level.isLoaded(probe)) {
                continue;
            }
            boolean feetOpen = !level.getBlockState(probe).isSuffocating(level, probe);
            probe.set(bx, testY + 1, bz);
            boolean headOpen = !level.isOutsideBuildHeight(probe)
                    && level.isLoaded(probe)
                    && !level.getBlockState(probe).isSuffocating(level, probe);
            if (feetOpen && headOpen) {
                return testY + 0.05;
            }
        }
        return Double.NaN;
    }

    private void spawnSummonBurst(ServerLevel level, double x, double y, double z) {
        level.sendParticles(
                this.mountKind.primaryDust(),
                x, y, z, 20, 0.55, 0.45, 0.55, 0.05
        );
        level.sendParticles(
                this.mountKind.secondaryDust(),
                x, y + 0.25, z, 14, 0.45, 0.35, 0.45, 0.04
        );
    }

    @Override
    public void appendHoverText(
            ItemStack stack,
            Item.TooltipContext context,
            TooltipDisplay tooltipDisplay,
            Consumer<Component> tooltipAdder,
            TooltipFlag flag
    ) {
        tooltipAdder.accept(Component.translatableWithFallback(
                this.mountKind.loreKey(),
                this.mountKind.loreFallbackEn()
        ).withStyle(this.mountKind.accentColor()));
        tooltipAdder.accept(Component.translatableWithFallback(
                this.mountKind.usageKey(),
                this.mountKind.usageFallbackEn()
        ).withStyle(ChatFormatting.GRAY));
    }
}
