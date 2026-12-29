package com.latexcraft.leash;

import com.mojang.serialization.Codec;
import com.mojang.serialization.MapCodec;
import com.mojang.serialization.codecs.RecordCodecBuilder;
import net.minecraft.core.UUIDUtil;

import java.util.Collection;
import java.util.Collections;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Objects;
import java.util.Set;
import java.util.UUID;

/**
 * Immutable opt-in consent configuration for player leashing.
 * <p>
 * Safe by default: {@code allowAll} is {@code false} and {@code trustedUuids} is empty, so
 * no player can be leashed until they explicitly opt in via {@code /latexcraft leash allow}
 * or {@code /latexcraft leash trust <player>}.
 */
public final class LeashConsentData {

    public static final LeashConsentData EMPTY = new LeashConsentData(false, Set.of());

    public static final MapCodec<LeashConsentData> MAP_CODEC = RecordCodecBuilder.mapCodec(instance -> instance.group(
            Codec.BOOL.optionalFieldOf("allow_all", false).forGetter(LeashConsentData::allowAll),
            UUIDUtil.STRING_CODEC.listOf().optionalFieldOf("trusted_uuids", List.of())
                    .forGetter(data -> List.copyOf(data.trustedUuids))
    ).apply(instance, LeashConsentData::new));

    public static final Codec<LeashConsentData> CODEC = MAP_CODEC.codec();

    private final boolean allowAll;
    private final Set<UUID> trustedUuids;

    public LeashConsentData(boolean allowAll, Collection<UUID> trustedUuids) {
        this.allowAll = allowAll;
        if (trustedUuids == null || trustedUuids.isEmpty()) {
            this.trustedUuids = Set.of();
        } else {
            LinkedHashSet<UUID> copy = new LinkedHashSet<>();
            for (UUID id : trustedUuids) {
                if (id != null) {
                    copy.add(id);
                }
            }
            this.trustedUuids = Collections.unmodifiableSet(copy);
        }
    }

    public boolean allowAll() {
        return allowAll;
    }

    public Set<UUID> trustedUuids() {
        return trustedUuids;
    }

    public boolean isTrusted(UUID uuid) {
        return uuid != null && trustedUuids.contains(uuid);
    }

    /**
     * Returns true iff this player has any active opt-in consent (either open {@code allowAll}
     * or at least one trusted player UUID).
     */
    public boolean hasAnyConsent() {
        return allowAll || !trustedUuids.isEmpty();
    }

    /**
     * Returns true iff {@code requesterUuid} is explicitly permitted to leash this player.
     */
    public boolean canBeLeashedBy(UUID requesterUuid) {
        if (requesterUuid == null) {
            return false;
        }
        return allowAll || trustedUuids.contains(requesterUuid);
    }

    /**
     * Enables open opt-in ({@code /latexcraft leash allow}), preserving any trusted UUID list.
     */
    public LeashConsentData allow() {
        return withAllowAll(true);
    }

    /**
     * Full safety opt-out ({@code /latexcraft leash deny}): disables open opt-in and clears trusted UUIDs.
     */
    public LeashConsentData deny() {
        return EMPTY;
    }

    /**
     * Updates only the {@code allowAll} flag while keeping the existing {@code trustedUuids}.
     */
    public LeashConsentData withAllowAll(boolean allowAll) {
        if (this.allowAll == allowAll) {
            return this;
        }
        return new LeashConsentData(allowAll, trustedUuids);
    }

    /**
     * Adds a specific player UUID to the trusted list ({@code /latexcraft leash trust <player>}).
     */
    public LeashConsentData trust(UUID uuid) {
        Objects.requireNonNull(uuid, "uuid");
        if (trustedUuids.contains(uuid)) {
            return this;
        }
        LinkedHashSet<UUID> updated = new LinkedHashSet<>(trustedUuids);
        updated.add(uuid);
        return new LeashConsentData(allowAll, updated);
    }

    /**
     * Removes a specific player UUID from the trusted list ({@code /latexcraft leash untrust <player>}).
     */
    public LeashConsentData untrust(UUID uuid) {
        if (uuid == null || !trustedUuids.contains(uuid)) {
            return this;
        }
        LinkedHashSet<UUID> updated = new LinkedHashSet<>(trustedUuids);
        updated.remove(uuid);
        return new LeashConsentData(allowAll, updated);
    }

    @Override
    public boolean equals(Object o) {
        if (this == o) return true;
        if (!(o instanceof LeashConsentData other)) return false;
        return allowAll == other.allowAll && trustedUuids.equals(other.trustedUuids);
    }

    @Override
    public int hashCode() {
        return Objects.hash(allowAll, trustedUuids);
    }

    @Override
    public String toString() {
        return "LeashConsentData[allowAll=" + allowAll + ", trustedUuids=" + trustedUuids + "]";
    }
}
