package com.oalgocraft.client.mixin;

import com.seibel.distanthorizons.api.enums.worldGeneration.EDhApiGeneratorPlan;
import com.seibel.distanthorizons.core.config.Config;
import com.seibel.distanthorizons.core.config.types.ConfigEntry;
import com.seibel.distanthorizons.core.multiplayer.client.ClientNetworkState;
import com.seibel.distanthorizons.core.multiplayer.config.SessionConfig;
import com.seibel.distanthorizons.core.network.messages.base.SessionConfigMessage;
import com.seibel.distanthorizons.core.network.session.NetworkSession;
import java.lang.reflect.Field;
import java.util.Map;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Makes the dedicated server's Distant Horizons {@code [server]} transfer limits authoritative
 * during multiplayer session negotiation instead of letting stale local client {@code [server]}
 * entries (or {@code ClientCongestionControl} idle collapse) silently throttle downloads.
 *
 * <p>Set {@code -Doalgocraft.dh.adaptiveTransfer=true} to restore DH's native client-side
 * congestion-control constriction.
 */
@Mixin(value = ClientNetworkState.class, remap = false)
public abstract class DhSessionConfigMixin {
    @Unique
    private static final Logger OALGO_DH_NET_LOGGER = LoggerFactory.getLogger("oalgocraft-dh");

    @Unique
    private static final boolean OALGO$USE_NATIVE_ADAPTIVE =
            Boolean.getBoolean("oalgocraft.dh.adaptiveTransfer");

    @Unique
    private static volatile Field oalgo$sessionValuesField;

    @Unique
    private static volatile boolean oalgo$valuesLookupAttempted;

    @Shadow(remap = false)
    private volatile boolean configReceived;

    @Shadow(remap = false)
    public abstract NetworkSession getSession();

    @Inject(
            method = "sendConfigMessage(Z)V",
            at = @At("HEAD"),
            cancellable = true,
            remap = false,
            require = 0
    )
    private void oalgocraft$sendServerAuthoritativeSessionConfig(
            boolean resetConfigReceived, CallbackInfo ci) {
        if (OALGO$USE_NATIVE_ADAPTIVE) {
            return;
        }
        try {
            SessionConfig config = new SessionConfig();
            Map<String, Object> values = oalgo$getValuesMap(config);
            if (values == null) {
                return;
            }
            // Populate unconstrained ceilings so ServerPlayerState's min(client, server) constrainer
            // adopts the dedicated server's configured [server] limits verbatim.
            oalgo$putIfPresent(values, Config.Common.WorldGenerator.generatorPlan, EDhApiGeneratorPlan.SURFACE_THEN_CHUNKS);
            oalgo$putIfPresent(values, Config.Server.maxGenerationRequestDistance, 4096);
            oalgo$putIfPresent(values, Config.Server.generationRequestRateLimit, 100);
            oalgo$putIfPresent(values, Config.Server.enableRealTimeUpdates, Boolean.TRUE);
            oalgo$putIfPresent(values, Config.Server.realTimeUpdateDistanceRadiusInChunks, 4096);
            oalgo$putIfPresent(values, Config.Server.synchronizeOnLoad, Boolean.TRUE);
            oalgo$putIfPresent(values, Config.Server.maxSyncOnLoadRequestDistance, 4096);
            oalgo$putIfPresent(values, Config.Server.syncOnLoadRateLimit, 100);
            // SessionConfig.lambda$static$4 treats 0 as unlimited -> min(MAX_VALUE, serverLimit) = serverLimit.
            oalgo$putIfPresent(values, Config.Server.playerBandwidthLimit, 0);

            if (resetConfigReceived) {
                this.configReceived = false;
            }
            NetworkSession session = this.getSession();
            if (session != null) {
                session.sendMessage(new SessionConfigMessage(config));
            }
            ci.cancel();
        } catch (Throwable t) {
            OALGO_DH_NET_LOGGER.warn(
                    "[oalgocraft-dh] Falling back to native DH SessionConfig send: {}", t.toString());
        }
    }

    @Unique
    @SuppressWarnings("unchecked")
    private static Map<String, Object> oalgo$getValuesMap(SessionConfig config) {
        Field f = oalgo$sessionValuesField;
        if (f == null && !oalgo$valuesLookupAttempted) {
            try {
                Field found = SessionConfig.class.getDeclaredField("values");
                found.setAccessible(true);
                oalgo$sessionValuesField = found;
                f = found;
            } catch (Throwable t) {
                OALGO_DH_NET_LOGGER.warn(
                        "[oalgocraft-dh] Could not access SessionConfig.values: {}", t.toString());
                return null;
            } finally {
                oalgo$valuesLookupAttempted = true;
            }
        }
        if (f == null) {
            return null;
        }
        try {
            Object raw = f.get(config);
            return (raw instanceof Map<?, ?>) ? (Map<String, Object>) raw : null;
        } catch (Throwable t) {
            return null;
        }
    }

    @Unique
    private static void oalgo$putIfPresent(
            Map<String, Object> values, ConfigEntry<?> entry, Object value) {
        if (entry == null || value == null) {
            return;
        }
        String key = entry.getChatCommandName();
        if (key != null && !key.isEmpty()) {
            values.put(key, value);
        }
    }
}
