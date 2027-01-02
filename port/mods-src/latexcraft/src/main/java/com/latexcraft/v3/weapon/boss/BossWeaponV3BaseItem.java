package com.latexcraft.v3.weapon.boss;

import com.latexcraft.fluid.FluidRegistry;
import com.latexcraft.item.weapon.RubberSteelMaterial;
import com.latexcraft.v2.fluid.ModFluidsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import com.latexcraft.v3.fluid.ModMoltenFluidV3;
import net.minecraft.core.BlockPos;
import net.minecraft.core.HolderSet;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.registries.Registries;
import net.minecraft.network.protocol.game.ClientboundSetEntityMotionPacket;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.sounds.SoundSource;
import net.minecraft.util.Mth;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.MobCategory;
import net.minecraft.world.entity.TamableAnimal;
import net.minecraft.world.entity.monster.Enemy;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Rarity;
import net.minecraft.world.item.component.ItemAttributeModifiers;
import net.minecraft.world.item.enchantment.Repairable;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.material.FluidState;

/**
 * Shared dedicated-server-safe base class for all 6 LatexCraft V3 Endgame Giant-Boss Signature
 * Weapons.
 *
 * <p>Provides fireproof {@link Rarity#EPIC} + {@code aether_elastomer_ingot} repairable component
 * setup, safe hostile targeting, zero-GC ray/ground probing via {@link ThreadLocal} mutable block
 * positions, velocity packet sync, and {@link LatexSoundThrottle}-gated gentle combat SFX.
 */
public abstract class BossWeaponV3BaseItem extends Item {

    protected static final ResourceKey<Item> AETHER_REPAIR_ITEM_KEY =
            ResourceKey.create(Registries.ITEM, BossWeaponIdsV3.id(BossWeaponIdsV3.AETHER_ELASTOMER_INGOT));

    private static final ThreadLocal<BlockPos.MutableBlockPos> PROBE_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    protected BossWeaponV3BaseItem(Item.Properties properties) {
        super(properties);
    }

    /**
     * Applies fire-resistant {@link Rarity#EPIC} weapon components, custom attributes, shield
     * disable timing, and anvil repairability via {@code latexcraft:aether_elastomer_ingot}
     * (falling back safely to {@code #latexcraft:repairs_rubber_steel}).
     */
    protected static Item.Properties applyBossWeaponProperties(
            Item.Properties properties,
            int durability,
            float attackDamageMod,
            float attackSpeedMod,
            ItemAttributeModifiers attributes,
            float shieldDisableSeconds
    ) {
        properties.stacksTo(1).rarity(Rarity.EPIC).fireResistant();
        RubberSteelMaterial.applyMeleeWeaponProperties(
                properties,
                durability,
                attackDamageMod,
                attackSpeedMod,
                attributes,
                shieldDisableSeconds
        );
        properties.delayedComponent(DataComponents.REPAIRABLE, registries -> {
            var itemLookup = registries.lookupOrThrow(Registries.ITEM);
            return itemLookup.get(AETHER_REPAIR_ITEM_KEY)
                    .<Repairable>map(holder -> new Repairable(HolderSet.direct(holder)))
                    .orElseGet(() -> new Repairable(itemLookup.getOrThrow(RubberSteelMaterial.REPAIR_ITEMS_TAG)));
        });
        return properties;
    }

    @Override
    public boolean isFoil(ItemStack stack) {
        return true;
    }

    /**
     * Plays a gentle, volume-clamped weapon sound gated by {@link LatexSoundThrottle} to prevent
     * voice stacking on rapid sweeps or multi-target hits.
     */
    protected static void playThrottledWeaponSound(
            ServerLevel level,
            LivingEntity actor,
            int channelId,
            long cooldownTicks,
            double x,
            double y,
            double z,
            SoundEvent sound,
            float volume,
            float pitch
    ) {
        if (!LatexSoundThrottle.tryAcquireEntityCooldown(actor, channelId, cooldownTicks)) {
            return;
        }
        float safeVol = BossWeaponsV3Math.clampWeaponSoundVolume(
                LatexSoundThrottle.clampBossVolume(volume));
        level.playSound(null, x, y, z, sound, SoundSource.PLAYERS, safeVol, pitch);
    }

    /**
     * Plays an accompanying secondary layer for an active ability without re-checking the primary
     * cooldown gate (still strictly clamped to gentle volume limits).
     */
    protected static void playAccentWeaponSound(
            ServerLevel level,
            double x,
            double y,
            double z,
            SoundEvent sound,
            float volume,
            float pitch
    ) {
        float safeVol = BossWeaponsV3Math.clampWeaponSoundVolume(
                LatexSoundThrottle.clampBossVolume(volume));
        level.playSound(null, x, y, z, sound, SoundSource.PLAYERS, safeVol, pitch);
    }

    /**
     * Safe hostile combat filter: never harms the wielder, spectators, allies, creative players,
     * owned pets, or passive non-aggroed creatures.
     */
    protected static boolean isValidBossWeaponTarget(LivingEntity target, Player wielder) {
        if (target == null
                || target == wielder
                || !target.isAlive()
                || target.isSpectator()
                || target.isAlliedTo(wielder)) {
            return false;
        }
        if (target instanceof Player otherPlayer) {
            return !otherPlayer.isCreative() && wielder.canHarmPlayer(otherPlayer);
        }
        if (target instanceof TamableAnimal pet && pet.isOwnedBy(wielder)) {
            return false;
        }
        if (target instanceof Enemy || target.getType().getCategory() == MobCategory.MONSTER) {
            return true;
        }
        if (target instanceof Mob mob
                && (mob.getTarget() == wielder || mob.getLastHurtByMob() == wielder)) {
            return true;
        }
        return target == wielder.getLastHurtByMob();
    }

    /** Returns {@code true} if {@code entity} is standing in water or any LatexCraft liquid. */
    protected static boolean isInWaterOrAnyLatexFluid(ServerLevel level, LivingEntity entity) {
        if (entity.isInWater()) {
            return true;
        }
        BlockPos.MutableBlockPos probe = PROBE_POS.get();
        probe.set(entity.getBlockX(), entity.getBlockY(), entity.getBlockZ());
        if (level.isOutsideBuildHeight(probe) || !level.isLoaded(probe)) {
            return false;
        }
        FluidState feetFluid = level.getFluidState(probe);
        if (feetFluid.isEmpty()) {
            return false;
        }
        Fluid fluid = feetFluid.getType();
        return ModFluidsV2.isAnyV2Fluid(fluid)
                || FluidRegistry.isLatexFluid(fluid)
                || ModMoltenFluidV3.isMoltenLatexFluid(fluid);
    }

    /**
     * Zero-GC solid-block &amp; unloaded-chunk ray clipper using a {@link ThreadLocal} mutable block
     * position.
     */
    protected static double traceSolidRayLength(
            ServerLevel level,
            double ox,
            double oy,
            double oz,
            double dx,
            double dy,
            double dz,
            double maxRange,
            double step
    ) {
        BlockPos.MutableBlockPos probe = PROBE_POS.get();
        double safeStep = Math.max(0.25, step);
        for (double d = 0.75; d <= maxRange; d += safeStep) {
            int bx = Mth.floor(ox + dx * d);
            int by = Mth.floor(oy + dy * d);
            int bz = Mth.floor(oz + dz * d);
            probe.set(bx, by, bz);
            if (level.isOutsideBuildHeight(probe) || !level.isLoaded(probe)) {
                return Math.max(0.75, d - safeStep);
            }
            if (!level.getBlockState(probe).getCollisionShape(level, probe).isEmpty()) {
                return Math.max(0.75, d - safeStep * 0.5);
            }
        }
        return maxRange;
    }

    /**
     * Probes near {@code refY} for the local solid terrain surface height so ground fissures,
     * binding stakes, and hive tendrils hug slopes cleanly without allocating {@link BlockPos}.
     */
    protected static double findGroundSurfaceY(ServerLevel level, double x, double refY, double z) {
        BlockPos.MutableBlockPos probe = PROBE_POS.get();
        int bx = Mth.floor(x);
        int bz = Mth.floor(z);
        int baseY = Mth.floor(refY);
        for (int dy = 2; dy >= -3; dy--) {
            int y = baseY + dy;
            probe.set(bx, y, bz);
            if (level.isOutsideBuildHeight(probe) || !level.isLoaded(probe)) {
                continue;
            }
            if (!level.getBlockState(probe).getCollisionShape(level, probe).isEmpty()) {
                probe.set(bx, y + 1, bz);
                if (!level.isOutsideBuildHeight(probe)
                        && level.getBlockState(probe).getCollisionShape(level, probe).isEmpty()) {
                    return y + 1.02;
                }
            }
        }
        return refY;
    }

    /** Syncs entity velocity changes cleanly to both mobs and {@link ServerPlayer} clients. */
    protected static void syncVelocity(LivingEntity entity) {
        entity.needsSync = true;
        if (entity instanceof ServerPlayer serverPlayer) {
            serverPlayer.connection.send(new ClientboundSetEntityMotionPacket(serverPlayer));
        }
    }

    protected static EquipmentSlot slotForHand(InteractionHand hand) {
        return hand == InteractionHand.MAIN_HAND ? EquipmentSlot.MAINHAND : EquipmentSlot.OFFHAND;
    }

    /** Applies standard non-creative durability wear cleanly. */
    protected static void damageWeapon(ItemStack stack, Player player, InteractionHand hand, int amount) {
        if (!player.getAbilities().instabuild && amount > 0) {
            stack.hurtAndBreak(amount, player, slotForHand(hand));
        }
    }
}
