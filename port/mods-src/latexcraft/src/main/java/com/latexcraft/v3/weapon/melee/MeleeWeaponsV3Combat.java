package com.latexcraft.v3.weapon.melee;

import com.latexcraft.item.weapon.RubberSteelMaterial;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.ArrayList;
import java.util.List;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Holder;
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
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.MobCategory;
import net.minecraft.world.entity.TamableAnimal;
import net.minecraft.world.entity.monster.Enemy;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.Rarity;
import net.minecraft.world.item.component.ItemAttributeModifiers;
import net.minecraft.world.item.component.Weapon;
import net.minecraft.world.item.enchantment.Repairable;
import net.minecraft.world.phys.Vec3;

/**
 * Dedicated-server-safe combat, targeting, velocity sync, property builder, and throttled audio
 * helpers shared across all 5 Wave 2 heavy V3 melee weapons.
 */
public final class MeleeWeaponsV3Combat {

    private static final ThreadLocal<BlockPos.MutableBlockPos> GROUND_PROBE_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private MeleeWeaponsV3Combat() {}

    /**
     * Configures standard MC 26.4 melee weapon components ({@code ToolMaterial}, durability,
     * attributes, shield disable, rarity, fire-resistance, and multi-ingot repairability supporting
     * both the weapon's Wave 1 mineral ingot and {@code latexcraft:rubber_steel_ingot}).
     */
    public static Item.Properties applyHeavyMeleeProperties(
            Item.Properties properties,
            int durability,
            float baseDamageModifier,
            float attackSpeedModifier,
            ItemAttributeModifiers attributes,
            float shieldDisableSeconds,
            boolean fireResistant,
            ResourceKey<Item> primaryRepairItemKey
    ) {
        properties.rarity(Rarity.RARE);
        if (fireResistant) {
            properties.fireResistant();
        }
        properties.sword(
                RubberSteelMaterial.MATERIAL,
                baseDamageModifier - RubberSteelMaterial.ATTACK_DAMAGE_BONUS,
                attackSpeedModifier
        );
        properties.durability(durability);
        properties.delayedComponent(DataComponents.REPAIRABLE, registries -> {
            var itemLookup = registries.lookupOrThrow(Registries.ITEM);
            List<Holder<Item>> repairHolders = new ArrayList<>(2);
            if (primaryRepairItemKey != null) {
                itemLookup.get(primaryRepairItemKey).ifPresent(repairHolders::add);
            }
            itemLookup.get(RubberSteelMaterial.REPAIR_ITEM_KEY).ifPresent(holder -> {
                if (!repairHolders.contains(holder)) {
                    repairHolders.add(holder);
                }
            });
            if (!repairHolders.isEmpty()) {
                return new Repairable(HolderSet.direct(repairHolders));
            }
            return new Repairable(itemLookup.getOrThrow(RubberSteelMaterial.REPAIR_ITEMS_TAG));
        });
        properties.attributes(attributes);
        properties.component(DataComponents.WEAPON, new Weapon(1, shieldDisableSeconds));
        return properties;
    }

    /**
     * Strict Audit-68 compliant hostile/PvP target filter for AoE melee weapon abilities.
     * Excludes self, dead, spectators, allies, Creative players, PvP-protected players, and owned
     * pets; targets hostiles, monsters, mobs targeting/hurt by wielder, and recent attackers.
     */
    public static boolean isValidAbilityTarget(LivingEntity candidate, Player wielder) {
        if (candidate == null
                || wielder == null
                || candidate == wielder
                || !candidate.isAlive()
                || candidate.isSpectator()
                || candidate.isAlliedTo(wielder)) {
            return false;
        }
        if (candidate instanceof Player other) {
            return !other.isCreative() && wielder.canHarmPlayer(other);
        }
        if (candidate instanceof TamableAnimal pet && pet.isOwnedBy(wielder)) {
            return false;
        }
        if (candidate instanceof Enemy || candidate.getType().getCategory() == MobCategory.MONSTER) {
            return true;
        }
        if (candidate instanceof Mob mob
                && (mob.getTarget() == wielder || mob.getLastHurtByMob() == wielder)) {
            return true;
        }
        return candidate == wielder.getLastHurtByMob();
    }

    /**
     * Checks whether the player is grounded or within {@code 1.5} blocks of solid loaded terrain
     * so ground-slam fall-distance resets never cancel mid-air falls.
     */
    public static boolean isNearGroundForSlam(ServerLevel level, Player player) {
        if (player.onGround()) {
            return true;
        }
        BlockPos.MutableBlockPos probe = GROUND_PROBE_POS.get();
        int bx = Mth.floor(player.getX());
        int bz = Mth.floor(player.getZ());
        int footY = Mth.floor(player.getY());
        for (int dy = 0; dy <= 2; dy++) {
            probe.set(bx, footY - dy, bz);
            if (level.isOutsideBuildHeight(probe) || !level.isLoaded(probe)) {
                continue;
            }
            if (!level.getBlockState(probe).getCollisionShape(level, probe).isEmpty()) {
                double blockTopY = (footY - dy) + 1.0;
                if (player.getY() - blockTopY <= 1.5) {
                    return true;
                }
            }
        }
        return false;
    }

    /** Computes a clean unit horizontal forward direction from the player's look vector or yaw. */
    public static double[] horizontalLookUnit(Player player) {
        Vec3 look = player.getLookAngle();
        double fx = look.x;
        double fz = look.z;
        double len = Math.hypot(fx, fz);
        if (len < 1.0e-5) {
            double yawRad = Math.toRadians(player.getYRot());
            fx = -Math.sin(yawRad);
            fz = Math.cos(yawRad);
        } else {
            fx /= len;
            fz /= len;
        }
        return new double[]{fx, fz};
    }

    /** Applies a knockback/launch impulse and synchronizes velocity immediately for ServerPlayers. */
    public static void applyImpulseAndSync(LivingEntity target, double vx, double vy, double vz) {
        Vec3 cur = target.getDeltaMovement();
        target.setDeltaMovement(
                cur.x * 0.25 + vx,
                Math.max(cur.y * 0.25, vy),
                cur.z * 0.25 + vz
        );
        target.needsSync = true;
        if (target instanceof ServerPlayer serverPlayer) {
            serverPlayer.connection.send(new ClientboundSetEntityMotionPacket(serverPlayer));
        }
    }

    /**
     * Plays a gentle, OpenAL-calibrated combat SFX gated through {@link LatexSoundThrottle}
     * (per-entity + 8x8x8 spatial cooldown) so rapid melee combos or multi-player brawls never
     * clip or stack audio.
     */
    public static boolean playThrottledCombatSound(
            ServerLevel level,
            Entity sourceEntity,
            double x,
            double y,
            double z,
            SoundEvent sound,
            int channelId,
            long entityCooldownTicks,
            long spatialCooldownTicks,
            float rawVolume,
            float pitch
    ) {
        if (level == null || sourceEntity == null || sound == null) {
            return false;
        }
        if (!LatexSoundThrottle.tryAcquireEntityCooldown(sourceEntity, channelId, entityCooldownTicks)) {
            return false;
        }
        int dimHash = level.dimension().identifier().hashCode();
        if (!LatexSoundThrottle.tryAcquireServerSpatialCooldown(
                dimHash,
                Mth.floor(x),
                Mth.floor(y),
                Mth.floor(z),
                3,
                channelId,
                level.getGameTime(),
                spatialCooldownTicks)) {
            return false;
        }
        float safeVolume = MeleeWeaponsV3Math.clampCombatSfxVolume(rawVolume);
        float safePitch = Float.isFinite(pitch) ? Math.clamp(pitch, 0.55F, 1.65F) : 1.0F;
        level.playSound(null, x, y, z, sound, SoundSource.PLAYERS, safeVolume, safePitch);
        return true;
    }

    public static EquipmentSlot slotForHand(InteractionHand hand) {
        return hand == InteractionHand.MAIN_HAND ? EquipmentSlot.MAINHAND : EquipmentSlot.OFFHAND;
    }
}
