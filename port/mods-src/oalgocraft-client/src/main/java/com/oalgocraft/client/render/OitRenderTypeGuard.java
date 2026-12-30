package com.oalgocraft.client.render;

import com.mojang.blaze3d.pipeline.RenderPipeline;
import com.oalgocraft.client.mixin.RenderSetupAccessor;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.function.Function;
import net.minecraft.client.renderer.oit.OitStage;
import net.minecraft.client.renderer.rendertype.RenderSetup;
import net.minecraft.client.renderer.rendertype.RenderType;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Guards MC 26.4 Vulkan OIT (Improved Transparency) against {@link RenderType}s created via
 * {@link RenderSetup#nonOitBuilder} (including vanilla {@code banner_pattern} submitted via
 * {@code submitCustomGeometry} by Supplementaries flags/notice boards, and modded blended non-OIT render types).
 *
 * <p>When OIT is active, {@code SubmitNodeCollection} aliases all translucent phases to {@code oitTranslucent},
 * which executes inside {@code LevelRenderer.executeOit} -> {@code PreparedRenderType.drawFromBufferOit}. Any
 * {@link RenderType} whose {@code pipelineProvider} returns {@code null} for an {@link OitStage} throws
 * {@link IllegalStateException} mid-render-pass and leaves the Vulkan OIT render pass unclosed.
 */
public final class OitRenderTypeGuard {
    private static final Logger LOGGER = LoggerFactory.getLogger("oalgocraft_client.oit");
    private static final OitStage[] OIT_STAGES = OitStage.values();
    static final int MAX_LOGGED_NAMES = 1024;
    private static final Set<String> ROUTED_LOGGED = ConcurrentHashMap.newKeySet();
    private static final Set<String> SKIPPED_LOGGED = ConcurrentHashMap.newKeySet();
    private static final Set<String> SKIPPED_NON_OIT_LOGGED = ConcurrentHashMap.newKeySet();
    private static final Set<String> NULL_SUBMIT_LOGGED = ConcurrentHashMap.newKeySet();

    public static final byte OIT_UNKNOWN = 0;
    public static final byte OIT_SUPPORTED = 1;
    public static final byte OIT_UNSUPPORTED = -1;
    public static final byte OIT_UNSUPPORTED_LOGGED = -2;

    private OitRenderTypeGuard() {}

    public interface OitSupportCache {
        RenderSetup oalgocraft$getState();

        String oalgocraft$getName();

        byte oalgocraft$getOitSupport();

        void oalgocraft$setOitSupport(byte state);
    }

    /**
     * Checks whether a {@link RenderType} provides non-null pipelines for all {@link OitStage} values.
     * The result is cached per {@link RenderType} instance via {@link OitSupportCache}.
     */
    public static boolean supportsOit(RenderType renderType) {
        if (renderType == null) {
            return false;
        }
        if (renderType instanceof OitSupportCache cache) {
            byte cached = cache.oalgocraft$getOitSupport();
            if (cached != OIT_UNKNOWN) {
                return cached == OIT_SUPPORTED;
            }
            boolean supported = hasAllOitPipelines(extractProvider(cache.oalgocraft$getState()));
            cache.oalgocraft$setOitSupport(supported ? OIT_SUPPORTED : OIT_UNSUPPORTED);
            return supported;
        }
        return true;
    }

    /**
     * Returns {@code true} when a submission using {@code renderType} must be routed to {@code solid} instead of
     * a translucent/OIT phase:
     * <ul>
     *   <li>Always when {@link RenderType#forceSolidModelPhase()} is set (matches vanilla {@code submitModel}
     *       behaviour across {@code submitCustomGeometry} and {@code submitBlockModel} too).</li>
     *   <li>When Vulkan OIT is active and {@code renderType} does not define OIT pipelines.</li>
     * </ul>
     */
    public static boolean shouldRouteToSolid(RenderType renderType, boolean useOit) {
        if (renderType == null) {
            return false;
        }
        if (renderType.forceSolidModelPhase()) {
            return true;
        }
        if (!useOit) {
            return false;
        }
        return shouldRouteNonOitToSolid(renderType);
    }

    /**
     * Fast path for callers (such as {@code SubmitNodeCollection.submitModel}) that have already
     * confirmed {@code forceSolidModelPhase() == false} and {@code useOit == true}.
     */
    public static boolean shouldRouteNonOitToSolid(RenderType renderType) {
        if (renderType == null) {
            return false;
        }
        if (renderType instanceof OitSupportCache cache) {
            byte state = cache.oalgocraft$getOitSupport();
            if (state == OIT_SUPPORTED) {
                return false;
            }
            if (state == OIT_UNSUPPORTED_LOGGED) {
                return true;
            }
            if (state == OIT_UNKNOWN && hasAllOitPipelines(extractProvider(cache.oalgocraft$getState()))) {
                cache.oalgocraft$setOitSupport(OIT_SUPPORTED);
                return false;
            }
            cache.oalgocraft$setOitSupport(OIT_UNSUPPORTED_LOGGED);
            String name = cache.oalgocraft$getName();
            if (name != null && recordLoggedOnce(ROUTED_LOGGED, name, MAX_LOGGED_NAMES)) {
                LOGGER.debug("Routing non-OIT render type '{}' to solid phase while Vulkan OIT is active", name);
            }
            return true;
        }
        if (!supportsOit(renderType)) {
            String name = renderType.toString();
            if (name != null && recordLoggedOnce(ROUTED_LOGGED, name, MAX_LOGGED_NAMES)) {
                LOGGER.debug("Routing non-OIT render type '{}' to solid phase while Vulkan OIT is active", name);
            }
            return true;
        }
        return false;
    }

    /**
     * Pure pipeline-provider probe used by both runtime guard and unit tests.
     */
    public static boolean hasAllOitPipelines(Function<OitStage, RenderPipeline> provider) {
        if (provider == null) {
            return false;
        }
        for (OitStage stage : OIT_STAGES) {
            try {
                if (provider.apply(stage) == null) {
                    return false;
                }
            } catch (RuntimeException ex) {
                return false;
            }
        }
        return true;
    }

    /**
     * Last-resort warning emitted at most once per render type name if a non-OIT {@code PreparedRenderType}
     * still reaches {@code drawFromBufferOit} via a path bypassing {@code SubmitNodeCollection}.
     */
    public static void warnMissingOitPipeline(String name, OitStage stage) {
        String key = name != null ? name : "<unknown>";
        if (recordLoggedOnce(SKIPPED_LOGGED, key, MAX_LOGGED_NAMES)) {
            LOGGER.warn(
                    "Skipped OIT draw for render type '{}' (stage={}): no OIT pipeline configured; prevented Vulkan render pass crash",
                    key,
                    stage);
        }
    }

    /**
     * Last-resort warning emitted at most once per render type name if an OIT-only or broken
     * {@code PreparedRenderType} reaches {@code drawFromBuffer} with no non-OIT pipeline.
     */
    public static void warnMissingNonOitPipeline(String name) {
        String key = name != null ? name : "<unknown>";
        if (recordLoggedOnce(SKIPPED_NON_OIT_LOGGED, key, MAX_LOGGED_NAMES)) {
            LOGGER.warn(
                    "Skipped draw for render type '{}': no non-OIT pipeline configured; prevented Vulkan render pass crash",
                    key);
        }
    }

    /**
     * Emits a one-time warning when a modded renderer submits a {@code null} {@link RenderType}
     * to {@code SubmitNodeCollection}.
     */
    public static void warnNullRenderType(String submitMethod) {
        String key = submitMethod != null ? submitMethod : "<unknown>";
        if (recordLoggedOnce(NULL_SUBMIT_LOGGED, key, MAX_LOGGED_NAMES)) {
            LOGGER.warn(
                    "Ignored null RenderType passed to SubmitNodeCollection.{}; prevented client NPE",
                    key);
        }
    }

    static boolean recordLoggedOnce(Set<String> loggedNames, String key, int maxSize) {
        if (key == null || loggedNames.contains(key)) {
            return false;
        }
        if (loggedNames.size() >= maxSize) {
            return false;
        }
        return loggedNames.add(key);
    }

    private static Function<OitStage, RenderPipeline> extractProvider(RenderSetup setup) {
        if (setup == null) {
            return null;
        }
        return ((RenderSetupAccessor) (Object) setup).oalgocraft$getPipelineProvider();
    }
}
