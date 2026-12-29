package com.latexcraft.leash;

import com.latexcraft.ModDataComponents;
import com.mojang.serialization.Codec;
import com.mojang.serialization.MapCodec;
import com.mojang.serialization.codecs.RecordCodecBuilder;
import net.minecraft.core.BlockPos;
import net.minecraft.core.UUIDUtil;

import java.util.Objects;
import java.util.Optional;
import java.util.UUID;

/**
 * NeoForge entity attachment storing both opt-in consent rules ({@link LeashConsentData})
 * and any currently active leash link (either a holder entity UUID or a world {@link BlockPos} tether).
 * <p>
 * Immutable value object so state updates via {@code entity.setData(...)} are clean and atomic.
 */
public final class LeashAttachment {

    /** Default glossy obsidian-black latex cord ARGB tint. */
    public static final int DEFAULT_LEASH_COLOR = ModDataComponents.DEFAULT_LATEX_COLOR;

    public static final LeashAttachment EMPTY = new LeashAttachment(
            LeashConsentData.EMPTY,
            Optional.empty(),
            Optional.empty(),
            LeashPhysics.DEFAULT_MAX_LENGTH,
            DEFAULT_LEASH_COLOR
    );

    public static final MapCodec<LeashAttachment> MAP_CODEC = RecordCodecBuilder.mapCodec(instance -> instance.group(
            LeashConsentData.CODEC.optionalFieldOf("consent", LeashConsentData.EMPTY)
                    .forGetter(LeashAttachment::consent),
            UUIDUtil.STRING_CODEC.optionalFieldOf("holder_uuid")
                    .forGetter(LeashAttachment::holderUuid),
            BlockPos.CODEC.optionalFieldOf("tether_pos")
                    .forGetter(LeashAttachment::tetherPos),
            Codec.DOUBLE.optionalFieldOf("max_length", LeashPhysics.DEFAULT_MAX_LENGTH)
                    .forGetter(LeashAttachment::maxLength),
            Codec.INT.optionalFieldOf("color_argb", DEFAULT_LEASH_COLOR)
                    .forGetter(LeashAttachment::colorArgb)
    ).apply(instance, LeashAttachment::new));

    public static final Codec<LeashAttachment> CODEC = MAP_CODEC.codec();

    private final LeashConsentData consent;
    private final Optional<UUID> holderUuid;
    private final Optional<BlockPos> tetherPos;
    private final double maxLength;
    private final int colorArgb;

    public LeashAttachment(
            LeashConsentData consent,
            Optional<UUID> holderUuid,
            Optional<BlockPos> tetherPos,
            double maxLength,
            int colorArgb
    ) {
        this.consent = consent != null ? consent : LeashConsentData.EMPTY;
        this.holderUuid = holderUuid != null ? holderUuid : Optional.empty();
        // Never allow both holder and tether to be set simultaneously; holder takes precedence if deserialized oddly.
        if (this.holderUuid.isPresent()) {
            this.tetherPos = Optional.empty();
        } else {
            this.tetherPos = tetherPos != null ? tetherPos.map(BlockPos::immutable) : Optional.empty();
        }
        this.maxLength = LeashPhysics.clampMaxLength(maxLength);
        this.colorArgb = colorArgb;
    }

    public LeashConsentData consent() {
        return consent;
    }

    public Optional<UUID> holderUuid() {
        return holderUuid;
    }

    public Optional<BlockPos> tetherPos() {
        return tetherPos;
    }

    public double maxLength() {
        return maxLength;
    }

    public int colorArgb() {
        return colorArgb;
    }

    public boolean isLeashed() {
        return holderUuid.isPresent() || tetherPos.isPresent();
    }

    public boolean isHeldByEntity() {
        return holderUuid.isPresent();
    }

    public boolean isHeldBy(UUID uuid) {
        return uuid != null && holderUuid.map(uuid::equals).orElse(false);
    }

    public boolean isTetheredToBlock() {
        return tetherPos.isPresent();
    }

    public boolean isTetheredAt(BlockPos pos) {
        return pos != null && tetherPos.map(pos::equals).orElse(false);
    }

    public boolean canBeLeashedBy(UUID requesterUuid) {
        return consent.canBeLeashedBy(requesterUuid);
    }

    public LeashAttachment withConsent(LeashConsentData newConsent) {
        LeashConsentData safe = newConsent != null ? newConsent : LeashConsentData.EMPTY;
        // If currently held by a player who is no longer permitted, automatically release the leash.
        if (holderUuid.isPresent() && !safe.canBeLeashedBy(holderUuid.get())) {
            return new LeashAttachment(safe, Optional.empty(), Optional.empty(), maxLength, colorArgb);
        }
        return new LeashAttachment(safe, holderUuid, tetherPos, maxLength, colorArgb);
    }

    public LeashAttachment attachToHolder(UUID holder, double length, int argb) {
        Objects.requireNonNull(holder, "holder");
        return new LeashAttachment(consent, Optional.of(holder), Optional.empty(), length, argb);
    }

    public LeashAttachment anchorToTether(BlockPos pos, double length, int argb) {
        Objects.requireNonNull(pos, "pos");
        return new LeashAttachment(consent, Optional.empty(), Optional.of(pos.immutable()), length, argb);
    }

    /**
     * Immediately breaks any active leash link while preserving consent preferences.
     */
    public LeashAttachment release() {
        if (!isLeashed()) {
            return this;
        }
        return new LeashAttachment(consent, Optional.empty(), Optional.empty(), maxLength, colorArgb);
    }

    /**
     * Used on player death/respawn: preserves opt-in consent settings while clearing active leash links.
     */
    public LeashAttachment copyPreservingConsentOnly() {
        return new LeashAttachment(consent, Optional.empty(), Optional.empty(), LeashPhysics.DEFAULT_MAX_LENGTH, DEFAULT_LEASH_COLOR);
    }

    @Override
    public boolean equals(Object o) {
        if (this == o) return true;
        if (!(o instanceof LeashAttachment other)) return false;
        return Double.compare(maxLength, other.maxLength) == 0
                && colorArgb == other.colorArgb
                && consent.equals(other.consent)
                && holderUuid.equals(other.holderUuid)
                && tetherPos.equals(other.tetherPos);
    }

    @Override
    public int hashCode() {
        return Objects.hash(consent, holderUuid, tetherPos, maxLength, colorArgb);
    }

    @Override
    public String toString() {
        return "LeashAttachment[consent=" + consent
                + ", holderUuid=" + holderUuid
                + ", tetherPos=" + tetherPos
                + ", maxLength=" + maxLength
                + ", colorArgb=0x" + Integer.toHexString(colorArgb) + "]";
    }
}
