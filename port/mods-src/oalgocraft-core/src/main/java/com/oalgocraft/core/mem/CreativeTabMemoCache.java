package com.oalgocraft.core.mem;

import java.lang.ref.WeakReference;
import java.util.Objects;
import net.minecraft.core.HolderLookup;
import net.minecraft.world.flag.FeatureFlagSet;

/**
 * Epoch-scoped memoization helper for {@code CreativeModeTab#buildContents}.
 *
 * <p>Stores only a {@link WeakReference} to {@link HolderLookup.Provider} so world registries are
 * never strongly retained across disconnects or datapack reloads, and increments a global epoch
 * whenever caches are invalidated.
 */
public final class CreativeTabMemoCache {
    private static final java.util.concurrent.atomic.AtomicInteger EPOCH =
            new java.util.concurrent.atomic.AtomicInteger(1);

    private CreativeTabMemoCache() {}

    public static int currentEpoch() {
        return EPOCH.get();
    }

    public static void invalidateAll() {
        EPOCH.incrementAndGet();
    }

    public static TabMemoState capture(
            FeatureFlagSet enabledFeatures,
            boolean hasPermissions,
            HolderLookup.Provider holders) {
        return new TabMemoState(EPOCH.get(), enabledFeatures, hasPermissions, holders);
    }

    public static final class TabMemoState {
        private final int capturedEpoch;
        private final FeatureFlagSet enabledFeatures;
        private final boolean hasPermissions;
        private final WeakReference<HolderLookup.Provider> holdersRef;

        TabMemoState(
                int capturedEpoch,
                FeatureFlagSet enabledFeatures,
                boolean hasPermissions,
                HolderLookup.Provider holders) {
            this.capturedEpoch = capturedEpoch;
            this.enabledFeatures = enabledFeatures;
            this.hasPermissions = hasPermissions;
            this.holdersRef = new WeakReference<>(holders);
        }

        public boolean matches(
                int currentEpoch,
                FeatureFlagSet enabledFeatures,
                boolean hasPermissions,
                HolderLookup.Provider holders) {
            if (this.capturedEpoch != currentEpoch || this.hasPermissions != hasPermissions) {
                return false;
            }
            if (holders == null || this.holdersRef.get() != holders) {
                return false;
            }
            return Objects.equals(this.enabledFeatures, enabledFeatures);
        }
    }
}
