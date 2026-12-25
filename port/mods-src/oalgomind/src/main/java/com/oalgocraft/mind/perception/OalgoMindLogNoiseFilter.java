package com.oalgocraft.mind.perception;

import java.util.List;
import java.util.Locale;

/**
 * Pure-Java classifier that tags harmless offline-account authentication noise observed on local
 * QA clients (e.g. {@code authAccessToken=0}, {@code userType=legacy}) without ever hiding,
 * suppressing, or bypassing real authentication checks or modpack/OalgoMind bugs.
 *
 * <p>Callers that have the formatted stacktrace/throwable text should prefer
 * {@link #classifyNoise(String, String, String, String)} so that real failures sharing an outer
 * Mojang log message (for example {@code NullPointerException} or network timeouts) remain
 * untagged.
 */
public final class OalgoMindLogNoiseFilter {
    /** Noise tag assigned to expected Mojang/Realms/Signaling failures under an offline QA token. */
    public static final String TAG_OFFLINE_AUTH = "offline_auth";

    /** Immutable descriptor for a single noise classification rule. */
    public record NoiseRule(String id, String tag, String description) {}

    private interface RuleMatcher {
        boolean matches(String loggerLower, String levelUpper, String msgLower, String stackLower, boolean hasStack);
    }

    private record CompiledRule(NoiseRule meta, RuleMatcher matcher) {}

    private static final List<CompiledRule> RULES = List.of(
            new CompiledRule(
                    new NoiseRule(
                            "user_properties_offline_401",
                            TAG_OFFLINE_AUTH,
                            "Offline QA token rejected by Mojang /player/attributes (InvalidCredentialsException: Status: 401)"
                    ),
                    (logger, level, msg, stack, hasStack) ->
                            isWarnOrErrorOrEmpty(level)
                                    && isMinecraftOrDownloadLogger(logger)
                                    && msg.contains("failed to fetch user properties")
                                    && (!hasStack
                                            || stack.contains("invalidcredentialsexception")
                                            || hasStatus401(stack))
                                    && (hasStack || !hasUnexpectedFailureKeyword(msg))
            ),
            new CompiledRule(
                    new NoiseRule(
                            "realms_feature_flags_signed_jwt",
                            TAG_OFFLINE_AUTH,
                            "Realms feature flag request rejected for offline placeholder token (SignedJWT: 0)"
                    ),
                    (logger, level, msg, stack, hasStack) ->
                            isWarnOrErrorOrEmpty(level)
                                    && isRealmsOrDownloadLogger(logger)
                                    && msg.contains("failed to fetch realms feature flags")
                                    && (!hasStack || isRealmsOfflineAuthDetail(stack))
            ),
            new CompiledRule(
                    new NoiseRule(
                            "realms_connect_signed_jwt",
                            TAG_OFFLINE_AUTH,
                            "Realms availability check rejected for offline placeholder token (SignedJWT: 0)"
                    ),
                    (logger, level, msg, stack, hasStack) ->
                            isWarnOrErrorOrEmpty(level)
                                    && isRealmsOrDownloadLogger(logger)
                                    && msg.contains("couldn't connect to realms")
                                    && (!hasStack || isRealmsOfflineAuthDetail(stack))
            ),
            new CompiledRule(
                    new NoiseRule(
                            "realms_authorize_signed_jwt_info",
                            TAG_OFFLINE_AUTH,
                            "Realms client auth log for offline placeholder token (Failed to parse into SignedJWT: 0)"
                    ),
                    (logger, level, msg, stack, hasStack) ->
                            isInfoOrWarnOrEmpty(level)
                                    && isRealmsOrDownloadLogger(logger)
                                    && msg.contains("could not authorize you against realms server")
                                    && isRealmsOfflineAuthDetail(hasStack ? msg + "\n" + stack : msg)
            ),
            new CompiledRule(
                    new NoiseRule(
                            "signaling_auth_rejected_401",
                            TAG_OFFLINE_AUTH,
                            "MinecraftServicesSignalingService rejected offline token (HTTP 401)"
                    ),
                    (logger, level, msg, stack, hasStack) ->
                            isWarnOrErrorOrEmpty(level)
                                    && isSignalingOrAuthlibLogger(logger)
                                    && msg.contains("signaling authentication rejected")
                                    && (!hasStack
                                            || hasStatus401(stack)
                                            || stack.contains("invalidcredentialsexception"))
            ),
            new CompiledRule(
                    new NoiseRule(
                            "authlib_invalid_credentials_401",
                            TAG_OFFLINE_AUTH,
                            "Mojang authlib InvalidCredentialsException Status: 401 on client auth/download logger"
                    ),
                    (logger, level, msg, stack, hasStack) -> {
                        if (!isWarnOrErrorOrEmpty(level) || !isMojangClientAuthLogger(logger)) {
                            return false;
                        }
                        String combined = hasStack ? msg + "\n" + stack : msg;
                        return combined.contains("invalidcredentialsexception") && hasStatus401(combined);
                    }
            )
    );

    private static final List<NoiseRule> RULE_METADATA =
            RULES.stream().map(CompiledRule::meta).toList();

    private OalgoMindLogNoiseFilter() {
    }

    /**
     * Classifies a log entry using logger/thread name, level, and message only.
     *
     * @return {@link #TAG_OFFLINE_AUTH} if the entry matches a known offline-account auth noise
     *         rule, or {@code null} otherwise (real errors and unknown logs are never tagged).
     */
    public static String classifyNoise(String logger, String level, String message) {
        return classifyNoise(logger, level, message, null);
    }

    /**
     * Classifies a log entry using logger/thread name, level, message, and optional stacktrace.
     * When {@code stacktrace} is non-blank, rules verify that the underlying failure matches an
     * expected offline-auth exception so genuine bugs sharing an outer message stay untagged.
     *
     * @return {@link #TAG_OFFLINE_AUTH} if the entry matches a known offline-account auth noise
     *         rule, or {@code null} otherwise.
     */
    public static String classifyNoise(String logger, String level, String message, String stacktrace) {
        if (message == null || message.isBlank()) {
            return null;
        }
        String levelUpper = level == null ? "" : level.trim().toUpperCase(Locale.ROOT);
        if ("FATAL".equals(levelUpper) || "OFF".equals(levelUpper)) {
            return null;
        }
        String loggerLower = logger == null ? "" : logger.trim().toLowerCase(Locale.ROOT);
        if (isOalgoLogger(loggerLower)) {
            return null;
        }
        String msgLower = message.toLowerCase(Locale.ROOT);
        boolean hasStack = stacktrace != null && !stacktrace.isBlank();
        String stackLower = hasStack ? stacktrace.toLowerCase(Locale.ROOT) : "";

        for (CompiledRule rule : RULES) {
            if (rule.matcher().matches(loggerLower, levelUpper, msgLower, stackLower, hasStack)) {
                return rule.meta().tag();
            }
        }
        return null;
    }

    /** Returns {@code true} iff {@link #classifyNoise(String, String, String)} yields {@link #TAG_OFFLINE_AUTH}. */
    public static boolean isKnownOfflineNoise(String logger, String level, String message) {
        return TAG_OFFLINE_AUTH.equals(classifyNoise(logger, level, message));
    }

    /** Returns {@code true} iff {@link #classifyNoise(String, String, String, String)} yields {@link #TAG_OFFLINE_AUTH}. */
    public static boolean isKnownOfflineNoise(String logger, String level, String message, String stacktrace) {
        return TAG_OFFLINE_AUTH.equals(classifyNoise(logger, level, message, stacktrace));
    }

    /** Returns an immutable list of rule metadata descriptors. */
    public static List<NoiseRule> rules() {
        return RULE_METADATA;
    }

    /** Returns the number of registered classification rules. */
    public static int ruleCount() {
        return RULES.size();
    }

    private static boolean isOalgoLogger(String loggerLower) {
        return loggerLower.startsWith("com.oalgocraft")
                || loggerLower.startsWith("oalgomind")
                || loggerLower.startsWith("oalgocraft");
    }

    private static boolean isWarnOrErrorOrEmpty(String levelUpper) {
        return levelUpper.isEmpty() || "WARN".equals(levelUpper) || "ERROR".equals(levelUpper);
    }

    private static boolean isInfoOrWarnOrEmpty(String levelUpper) {
        return levelUpper.isEmpty() || "INFO".equals(levelUpper) || "WARN".equals(levelUpper);
    }

    private static boolean isDownloadThreadOrEmpty(String loggerLower) {
        return loggerLower.isEmpty() || loggerLower.startsWith("download-");
    }

    private static boolean isMinecraftOrDownloadLogger(String loggerLower) {
        return isDownloadThreadOrEmpty(loggerLower)
                || "net.minecraft.client.minecraft".equals(loggerLower)
                || "minecraft".equals(loggerLower)
                || loggerLower.startsWith("com.mojang.authlib");
    }

    private static boolean isRealmsOrDownloadLogger(String loggerLower) {
        return isDownloadThreadOrEmpty(loggerLower)
                || loggerLower.startsWith("com.mojang.realmsclient")
                || "realms".equals(loggerLower);
    }

    private static boolean isSignalingOrAuthlibLogger(String loggerLower) {
        return loggerLower.isEmpty()
                || "signaling".equals(loggerLower)
                || loggerLower.startsWith("signaling/")
                || loggerLower.startsWith("com.mojang.authlib.services.signaling")
                || loggerLower.startsWith("com.mojang.authlib");
    }

    private static boolean isMojangClientAuthLogger(String loggerLower) {
        return isMinecraftOrDownloadLogger(loggerLower)
                || isRealmsOrDownloadLogger(loggerLower)
                || isSignalingOrAuthlibLogger(loggerLower);
    }

    private static boolean isRealmsOfflineAuthDetail(String textLower) {
        return textLower.contains("failed to parse into signedjwt: 0")
                || textLower.contains("signedjwt: 0")
                || (textLower.contains("realms authentication error") && textLower.contains("signedjwt"));
    }

    private static boolean hasStatus401(String textLower) {
        return textLower.contains("status: 401")
                || textLower.contains("status=401")
                || textLower.contains("status 401");
    }

    private static boolean hasUnexpectedFailureKeyword(String textLower) {
        return textLower.contains("nullpointerexception")
                || textLower.contains("outofmemoryerror")
                || textLower.contains("stackoverflowerror")
                || textLower.contains("classcastexception")
                || textLower.contains("nosuchmethoderror");
    }
}
