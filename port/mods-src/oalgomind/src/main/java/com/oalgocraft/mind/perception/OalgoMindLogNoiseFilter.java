package com.oalgocraft.mind.perception;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.regex.Pattern;

/**
 * Pure-Java classifier that tags harmless offline-account authentication noise observed on local
 * QA clients (e.g. {@code authAccessToken=0}, {@code userType=legacy}) without ever hiding,
 * suppressing, or bypassing real authentication checks or modpack/OalgoMind bugs.
 *
 * <p>Uses a zero-allocation ASCII case-insensitive logger prefix Trie and a precompiled
 * Aho-Corasick DFA over literal rule tokens so non-candidate loggers (99%+ of game logs) are
 * rejected in O(prefix) time with zero allocations, falling back to compiled regex only if a rule
 * explicitly requires one.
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

    // Logger category bitmasks produced by LOGGER_TRIE.
    private static final int MASK_EMPTY = 1 << 0;
    private static final int MASK_MINECRAFT = 1 << 1;
    private static final int MASK_DOWNLOAD = 1 << 2;
    private static final int MASK_REALMS = 1 << 3;
    private static final int MASK_AUTHLIB = 1 << 4;
    private static final int MASK_SIGNALING = 1 << 5;
    private static final int MASK_OALGO = 1 << 6;

    private static final int GROUP_MINECRAFT_OR_DOWNLOAD =
            MASK_EMPTY | MASK_DOWNLOAD | MASK_MINECRAFT | MASK_AUTHLIB;
    private static final int GROUP_REALMS_OR_DOWNLOAD =
            MASK_EMPTY | MASK_DOWNLOAD | MASK_REALMS;
    private static final int GROUP_SIGNALING_OR_AUTHLIB =
            MASK_EMPTY | MASK_SIGNALING | MASK_AUTHLIB;
    private static final int GROUP_MOJANG_CLIENT_AUTH =
            GROUP_MINECRAFT_OR_DOWNLOAD | GROUP_REALMS_OR_DOWNLOAD | GROUP_SIGNALING_OR_AUTHLIB;

    // Level bitmasks.
    private static final int LEVEL_EMPTY = 1 << 0;
    private static final int LEVEL_INFO = 1 << 1;
    private static final int LEVEL_WARN = 1 << 2;
    private static final int LEVEL_ERROR = 1 << 3;
    private static final int LEVEL_WARN_OR_ERROR_OR_EMPTY = LEVEL_EMPTY | LEVEL_WARN | LEVEL_ERROR;
    private static final int LEVEL_INFO_OR_WARN_OR_EMPTY = LEVEL_EMPTY | LEVEL_INFO | LEVEL_WARN;

    // Keyword bitmasks produced in a single O(N) pass by KEYWORD_DFA.
    private static final int BIT_USER_PROPS = 1 << 0;
    private static final int BIT_REALMS_FLAGS = 1 << 1;
    private static final int BIT_REALMS_CONNECT = 1 << 2;
    private static final int BIT_REALMS_AUTH = 1 << 3;
    private static final int BIT_SIGNALING_REJ = 1 << 4;
    private static final int BIT_INVALID_CREDS = 1 << 5;
    private static final int BIT_STATUS_401 = 1 << 6;
    private static final int BIT_SIGNED_JWT_0 = 1 << 7;
    private static final int BIT_REALMS_AUTH_ERR = 1 << 8;
    private static final int BIT_SIGNED_JWT = 1 << 9;
    private static final int BIT_UNEXPECTED_ERR = 1 << 10;

    private static final int REALMS_AUTH_AND_JWT = BIT_REALMS_AUTH_ERR | BIT_SIGNED_JWT;
    private static final int INVALID_CREDS_AND_401 = BIT_INVALID_CREDS | BIT_STATUS_401;
    private static final int ANY_DIRECT_MSG_TRIGGER =
            BIT_USER_PROPS | BIT_REALMS_FLAGS | BIT_REALMS_CONNECT | BIT_REALMS_AUTH | BIT_SIGNALING_REJ;

    private interface FastRuleMatcher {
        boolean matches(int loggerMask, int levelMask, int msgBits, int stackBits, boolean hasStack,
                String message, String stacktrace);
    }

    private record CompiledRule(
            NoiseRule meta,
            int requiredLoggerMask,
            int requiredLevelMask,
            FastRuleMatcher fastMatcher,
            Pattern fallbackRegex
    ) {}

    private static final LoggerPrefixTrie LOGGER_TRIE = buildLoggerTrie();
    private static final KeywordAutomaton KEYWORD_DFA = buildKeywordAutomaton();

    private static final List<CompiledRule> RULES = List.of(
            new CompiledRule(
                    new NoiseRule(
                            "user_properties_offline_401",
                            TAG_OFFLINE_AUTH,
                            "Offline QA token rejected by Mojang /player/attributes (InvalidCredentialsException: Status: 401)"
                    ),
                    GROUP_MINECRAFT_OR_DOWNLOAD,
                    LEVEL_WARN_OR_ERROR_OR_EMPTY,
                    (loggerMask, levelMask, msgBits, stackBits, hasStack, msg, stack) ->
                            (msgBits & BIT_USER_PROPS) != 0
                                    && (hasStack
                                            ? (stackBits & INVALID_CREDS_AND_401) != 0
                                            : (msgBits & BIT_UNEXPECTED_ERR) == 0),
                    null
            ),
            new CompiledRule(
                    new NoiseRule(
                            "realms_feature_flags_signed_jwt",
                            TAG_OFFLINE_AUTH,
                            "Realms feature flag request rejected for offline placeholder token (SignedJWT: 0)"
                    ),
                    GROUP_REALMS_OR_DOWNLOAD,
                    LEVEL_WARN_OR_ERROR_OR_EMPTY,
                    (loggerMask, levelMask, msgBits, stackBits, hasStack, msg, stack) ->
                            (msgBits & BIT_REALMS_FLAGS) != 0
                                    && (!hasStack || isRealmsOfflineAuthDetail(stackBits)),
                    null
            ),
            new CompiledRule(
                    new NoiseRule(
                            "realms_connect_signed_jwt",
                            TAG_OFFLINE_AUTH,
                            "Realms availability check rejected for offline placeholder token (SignedJWT: 0)"
                    ),
                    GROUP_REALMS_OR_DOWNLOAD,
                    LEVEL_WARN_OR_ERROR_OR_EMPTY,
                    (loggerMask, levelMask, msgBits, stackBits, hasStack, msg, stack) ->
                            (msgBits & BIT_REALMS_CONNECT) != 0
                                    && (!hasStack || isRealmsOfflineAuthDetail(stackBits)),
                    null
            ),
            new CompiledRule(
                    new NoiseRule(
                            "realms_authorize_signed_jwt_info",
                            TAG_OFFLINE_AUTH,
                            "Realms client auth log for offline placeholder token (Failed to parse into SignedJWT: 0)"
                    ),
                    GROUP_REALMS_OR_DOWNLOAD,
                    LEVEL_INFO_OR_WARN_OR_EMPTY,
                    (loggerMask, levelMask, msgBits, stackBits, hasStack, msg, stack) ->
                            (msgBits & BIT_REALMS_AUTH) != 0
                                    && isRealmsOfflineAuthDetail(hasStack ? (msgBits | stackBits) : msgBits),
                    null
            ),
            new CompiledRule(
                    new NoiseRule(
                            "signaling_auth_rejected_401",
                            TAG_OFFLINE_AUTH,
                            "MinecraftServicesSignalingService rejected offline token (HTTP 401)"
                    ),
                    GROUP_SIGNALING_OR_AUTHLIB,
                    LEVEL_WARN_OR_ERROR_OR_EMPTY,
                    (loggerMask, levelMask, msgBits, stackBits, hasStack, msg, stack) ->
                            (msgBits & BIT_SIGNALING_REJ) != 0
                                    && (!hasStack || (stackBits & INVALID_CREDS_AND_401) != 0),
                    null
            ),
            new CompiledRule(
                    new NoiseRule(
                            "authlib_invalid_credentials_401",
                            TAG_OFFLINE_AUTH,
                            "Mojang authlib InvalidCredentialsException Status: 401 on client auth/download logger"
                    ),
                    GROUP_MOJANG_CLIENT_AUTH,
                    LEVEL_WARN_OR_ERROR_OR_EMPTY,
                    (loggerMask, levelMask, msgBits, stackBits, hasStack, msg, stack) -> {
                        int combined = hasStack ? (msgBits | stackBits) : msgBits;
                        return (combined & INVALID_CREDS_AND_401) == INVALID_CREDS_AND_401;
                    },
                    null
            )
    );

    private static final CompiledRule[] RULES_ARRAY = RULES.toArray(CompiledRule[]::new);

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
        int levelMask = classifyLevel(level);
        if (levelMask == 0) {
            return null;
        }
        int loggerMask = LOGGER_TRIE.match(logger);
        if (loggerMask == 0 || (loggerMask & MASK_OALGO) != 0) {
            return null;
        }
        return evaluateCandidate(loggerMask, levelMask, message, stacktrace);
    }

    /**
     * Zero-allocation combined logger + thread classifier. Guarantees {@code oalgomind}/
     * {@code com.oalgocraft}/{@code oalgocraft} loggers are never tagged as noise while scanning
     * {@code message} and {@code stacktrace} at most once across both logger and thread identities.
     */
    public static String classifyNoise(
            String logger,
            String thread,
            String level,
            String message,
            String stacktrace
    ) {
        if (message == null || message.isBlank()) {
            return null;
        }
        int levelMask = classifyLevel(level);
        if (levelMask == 0) {
            return null;
        }
        int loggerMask = LOGGER_TRIE.match(logger);
        if ((loggerMask & MASK_OALGO) != 0) {
            return null;
        }
        int threadMask = 0;
        if (thread != null && !thread.isBlank()) {
            int tm = LOGGER_TRIE.match(thread);
            if ((tm & MASK_OALGO) == 0) {
                threadMask = tm;
            }
        }
        int combinedLoggerMask = loggerMask | threadMask;
        if (combinedLoggerMask == 0) {
            return null;
        }
        return evaluateCandidate(combinedLoggerMask, levelMask, message, stacktrace);
    }

    /** Zero-allocation check for {@code com.oalgocraft}, {@code oalgomind}, or {@code oalgocraft} loggers. */
    public static boolean isOalgoLogger(String logger) {
        if (logger == null || logger.isEmpty()) {
            return false;
        }
        return (LOGGER_TRIE.match(logger) & MASK_OALGO) != 0;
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
        return RULES_ARRAY.length;
    }

    /**
     * Zero-allocation ASCII-fast case-insensitive substring check against an already-lowercased needle.
     */
    public static boolean containsIgnoreCaseAscii(String haystack, String needleLower) {
        if (needleLower == null || needleLower.isEmpty()) {
            return true;
        }
        if (haystack == null) {
            return false;
        }
        int nLen = needleLower.length();
        int hLen = haystack.length();
        if (nLen > hLen) {
            return false;
        }
        char first = needleLower.charAt(0);
        int max = hLen - nLen;
        for (int i = 0; i <= max; i++) {
            if (toLowerAsciiFast(haystack.charAt(i)) != first) {
                continue;
            }
            int j = 1;
            while (j < nLen && toLowerAsciiFast(haystack.charAt(i + j)) == needleLower.charAt(j)) {
                j++;
            }
            if (j == nLen) {
                return true;
            }
        }
        return false;
    }

    private static String evaluateCandidate(int loggerMask, int levelMask, String message, String stacktrace) {
        int msgBits = KEYWORD_DFA.scanMask(message);
        boolean hasStack = stacktrace != null && !stacktrace.isBlank();

        if (!hasStack) {
            // Fast rejection when neither a direct rule trigger nor both Rule 6 tokens appeared in message.
            if ((msgBits & ANY_DIRECT_MSG_TRIGGER) == 0
                    && (msgBits & INVALID_CREDS_AND_401) != INVALID_CREDS_AND_401) {
                return null;
            }
            return matchRules(loggerMask, levelMask, msgBits, 0, false, message, null);
        }

        // Fast-path before scanning potentially large stacktrace:
        // If INFO-only level, only Rule 4 can match and it requires BIT_REALMS_AUTH in message.
        if (levelMask == LEVEL_INFO && (msgBits & BIT_REALMS_AUTH) == 0) {
            return null;
        }
        // If Rule 4 or Rule 6 is already satisfied purely by message bits, avoid scanning stacktrace.
        if ((msgBits & BIT_REALMS_AUTH) != 0
                && (levelMask & LEVEL_INFO_OR_WARN_OR_EMPTY) != 0
                && (loggerMask & GROUP_REALMS_OR_DOWNLOAD) != 0
                && isRealmsOfflineAuthDetail(msgBits)) {
            return TAG_OFFLINE_AUTH;
        }
        if ((msgBits & INVALID_CREDS_AND_401) == INVALID_CREDS_AND_401
                && (levelMask & LEVEL_WARN_OR_ERROR_OR_EMPTY) != 0
                && (loggerMask & GROUP_MOJANG_CLIENT_AUTH) != 0) {
            return TAG_OFFLINE_AUTH;
        }

        int stackBits = KEYWORD_DFA.scanMask(stacktrace);
        return matchRules(loggerMask, levelMask, msgBits, stackBits, true, message, stacktrace);
    }

    private static String matchRules(
            int loggerMask,
            int levelMask,
            int msgBits,
            int stackBits,
            boolean hasStack,
            String message,
            String stacktrace
    ) {
        for (CompiledRule rule : RULES_ARRAY) {
            if ((levelMask & rule.requiredLevelMask()) == 0
                    || (loggerMask & rule.requiredLoggerMask()) == 0) {
                continue;
            }
            if (rule.fastMatcher().matches(loggerMask, levelMask, msgBits, stackBits, hasStack, message, stacktrace)) {
                Pattern fallback = rule.fallbackRegex();
                if (fallback == null
                        || fallback.matcher(message).find()
                        || (hasStack && fallback.matcher(stacktrace).find())) {
                    return rule.meta().tag();
                }
            }
        }
        return null;
    }

    private static boolean isRealmsOfflineAuthDetail(int bits) {
        return (bits & BIT_SIGNED_JWT_0) != 0
                || (bits & REALMS_AUTH_AND_JWT) == REALMS_AUTH_AND_JWT;
    }

    private static int classifyLevel(String level) {
        if (level == null || level.isEmpty()) {
            return LEVEL_EMPTY;
        }
        // Fast exact-identity / common uppercase Log4j2 level names without trimming/allocating.
        switch (level) {
            case "INFO":
                return LEVEL_INFO;
            case "WARN":
                return LEVEL_WARN;
            case "ERROR":
                return LEVEL_ERROR;
            case "DEBUG":
            case "TRACE":
            case "FATAL":
            case "OFF":
                return 0;
            default:
                break;
        }
        int start = 0;
        int end = level.length();
        while (start < end && level.charAt(start) <= ' ') {
            start++;
        }
        while (end > start && level.charAt(end - 1) <= ' ') {
            end--;
        }
        int len = end - start;
        if (len == 0) {
            return LEVEL_EMPTY;
        }
        if (len == 4) {
            if (equalsIgnoreCaseAsciiRegion(level, start, "warn")) {
                return LEVEL_WARN;
            }
            if (equalsIgnoreCaseAsciiRegion(level, start, "info")) {
                return LEVEL_INFO;
            }
            return 0;
        }
        if (len == 5 && equalsIgnoreCaseAsciiRegion(level, start, "error")) {
            return LEVEL_ERROR;
        }
        return 0;
    }

    private static boolean equalsIgnoreCaseAsciiRegion(String s, int offset, String lowerTarget) {
        int len = lowerTarget.length();
        for (int i = 0; i < len; i++) {
            if (toLowerAsciiFast(s.charAt(offset + i)) != lowerTarget.charAt(i)) {
                return false;
            }
        }
        return true;
    }

    static char toLowerAsciiFast(char c) {
        if (c <= 0x7F) {
            return (c >= 'A' && c <= 'Z') ? (char) (c + 32) : c;
        }
        return Character.toLowerCase(c);
    }

    // -------------------------------------------------------------------------
    // Compact ASCII case-insensitive Prefix / Exact Trie for logger screening
    // -------------------------------------------------------------------------

    private static LoggerPrefixTrie buildLoggerTrie() {
        LoggerPrefixTrie.Builder b = new LoggerPrefixTrie.Builder();
        b.addPrefix("com.oalgocraft", MASK_OALGO);
        b.addPrefix("oalgomind", MASK_OALGO);
        b.addPrefix("oalgocraft", MASK_OALGO);

        b.addPrefix("download-", MASK_DOWNLOAD);
        b.addExact("net.minecraft.client.minecraft", MASK_MINECRAFT);
        b.addExact("minecraft", MASK_MINECRAFT);
        b.addPrefix("com.mojang.authlib", MASK_AUTHLIB);
        b.addPrefix("com.mojang.realmsclient", MASK_REALMS);
        b.addExact("realms", MASK_REALMS);
        b.addExact("signaling", MASK_SIGNALING);
        b.addPrefix("signaling/", MASK_SIGNALING);
        b.addPrefix("com.mojang.authlib.services.signaling", MASK_SIGNALING);
        return b.build();
    }

    private static final class LoggerPrefixTrie {
        private final byte[] charToSym;
        private final int alphabetSize;
        private final short[] transitions;
        private final int[] prefixMasks;
        private final int[] exactMasks;

        private LoggerPrefixTrie(
                byte[] charToSym,
                int alphabetSize,
                short[] transitions,
                int[] prefixMasks,
                int[] exactMasks
        ) {
            this.charToSym = charToSym;
            this.alphabetSize = alphabetSize;
            this.transitions = transitions;
            this.prefixMasks = prefixMasks;
            this.exactMasks = exactMasks;
        }

        int match(String raw) {
            if (raw == null) {
                return MASK_EMPTY;
            }
            int start = 0;
            int end = raw.length();
            while (start < end && raw.charAt(start) <= ' ') {
                start++;
            }
            while (end > start && raw.charAt(end - 1) <= ' ') {
                end--;
            }
            if (start == end) {
                return MASK_EMPTY;
            }
            int state = 0;
            int acc = 0;
            for (int i = start; i < end; i++) {
                char c = raw.charAt(i);
                int sym;
                if (c < 128) {
                    sym = charToSym[c];
                } else {
                    char lc = Character.toLowerCase(c);
                    sym = lc < 128 ? charToSym[lc] : -1;
                }
                if (sym < 0) {
                    return acc;
                }
                int next = transitions[state * alphabetSize + sym];
                if (next < 0) {
                    return acc;
                }
                state = next;
                acc |= prefixMasks[state];
                if ((acc & MASK_OALGO) != 0) {
                    return acc;
                }
            }
            return acc | exactMasks[state];
        }

        private static final class Builder {
            private final List<String> keys = new ArrayList<>();
            private final List<Integer> masks = new ArrayList<>();
            private final List<Boolean> isPrefix = new ArrayList<>();

            void addPrefix(String key, int mask) {
                keys.add(key);
                masks.add(mask);
                isPrefix.add(Boolean.TRUE);
            }

            void addExact(String key, int mask) {
                keys.add(key);
                masks.add(mask);
                isPrefix.add(Boolean.FALSE);
            }

            LoggerPrefixTrie build() {
                byte[] charToSym = new byte[128];
                Arrays.fill(charToSym, (byte) -1);
                int nextSym = 0;
                for (String key : keys) {
                    for (int i = 0; i < key.length(); i++) {
                        char c = key.charAt(i);
                        if (charToSym[c] < 0) {
                            byte id = (byte) nextSym++;
                            charToSym[c] = id;
                            if (c >= 'a' && c <= 'z') {
                                charToSym[c - 32] = id;
                            }
                        }
                    }
                }
                int alphabet = Math.max(1, nextSym);
                List<short[]> nodes = new ArrayList<>();
                List<Integer> pMasks = new ArrayList<>();
                List<Integer> eMasks = new ArrayList<>();
                nodes.add(newRow(alphabet));
                pMasks.add(0);
                eMasks.add(0);

                for (int k = 0; k < keys.size(); k++) {
                    String key = keys.get(k);
                    int mask = masks.get(k);
                    boolean prefix = isPrefix.get(k);
                    int state = 0;
                    for (int i = 0; i < key.length(); i++) {
                        int sym = charToSym[key.charAt(i)];
                        short[] row = nodes.get(state);
                        int nxt = row[sym];
                        if (nxt < 0) {
                            nxt = nodes.size();
                            row[sym] = (short) nxt;
                            nodes.add(newRow(alphabet));
                            pMasks.add(0);
                            eMasks.add(0);
                        }
                        state = nxt;
                    }
                    if (prefix) {
                        pMasks.set(state, pMasks.get(state) | mask);
                    } else {
                        eMasks.set(state, eMasks.get(state) | mask);
                    }
                }

                int numStates = nodes.size();
                short[] flat = new short[numStates * alphabet];
                int[] pArr = new int[numStates];
                int[] eArr = new int[numStates];
                for (int s = 0; s < numStates; s++) {
                    System.arraycopy(nodes.get(s), 0, flat, s * alphabet, alphabet);
                    pArr[s] = pMasks.get(s);
                    eArr[s] = eMasks.get(s);
                }
                return new LoggerPrefixTrie(charToSym, alphabet, flat, pArr, eArr);
            }

            private static short[] newRow(int alphabet) {
                short[] row = new short[alphabet];
                Arrays.fill(row, (short) -1);
                return row;
            }
        }
    }

    // -------------------------------------------------------------------------
    // Compact single-pass case-insensitive Aho-Corasick DFA for keyword bits
    // -------------------------------------------------------------------------

    private static KeywordAutomaton buildKeywordAutomaton() {
        KeywordAutomaton.Builder b = new KeywordAutomaton.Builder();
        b.add("failed to fetch user properties", BIT_USER_PROPS);
        b.add("failed to fetch realms feature flags", BIT_REALMS_FLAGS);
        b.add("couldn't connect to realms", BIT_REALMS_CONNECT);
        b.add("could not authorize you against realms server", BIT_REALMS_AUTH);
        b.add("signaling authentication rejected", BIT_SIGNALING_REJ);
        b.add("invalidcredentialsexception", BIT_INVALID_CREDS);
        b.add("status: 401", BIT_STATUS_401);
        b.add("status=401", BIT_STATUS_401);
        b.add("status 401", BIT_STATUS_401);
        b.add("failed to parse into signedjwt: 0", BIT_SIGNED_JWT_0);
        b.add("signedjwt: 0", BIT_SIGNED_JWT_0);
        b.add("realms authentication error", BIT_REALMS_AUTH_ERR);
        b.add("signedjwt", BIT_SIGNED_JWT);
        b.add("nullpointerexception", BIT_UNEXPECTED_ERR);
        b.add("outofmemoryerror", BIT_UNEXPECTED_ERR);
        b.add("stackoverflowerror", BIT_UNEXPECTED_ERR);
        b.add("classcastexception", BIT_UNEXPECTED_ERR);
        b.add("nosuchmethoderror", BIT_UNEXPECTED_ERR);
        return b.build();
    }

    private static final class KeywordAutomaton {
        private final byte[] charToSym;
        private final int alphabetSize;
        private final short[] transitions;
        private final int[] outputMasks;

        private KeywordAutomaton(byte[] charToSym, int alphabetSize, short[] transitions, int[] outputMasks) {
            this.charToSym = charToSym;
            this.alphabetSize = alphabetSize;
            this.transitions = transitions;
            this.outputMasks = outputMasks;
        }

        int scanMask(String text) {
            if (text == null || text.isEmpty()) {
                return 0;
            }
            int state = 0;
            int found = 0;
            int len = text.length();
            byte[] c2s = this.charToSym;
            short[] trans = this.transitions;
            int[] out = this.outputMasks;
            int alpha = this.alphabetSize;
            for (int i = 0; i < len; i++) {
                char c = text.charAt(i);
                int sym;
                if (c < 128) {
                    sym = c2s[c];
                } else {
                    char lc = Character.toLowerCase(c);
                    sym = lc < 128 ? c2s[lc] : 0;
                }
                state = trans[state * alpha + sym];
                found |= out[state];
            }
            return found;
        }

        private static final class Builder {
            private final List<String> patterns = new ArrayList<>();
            private final List<Integer> bits = new ArrayList<>();

            void add(String patternLower, int bit) {
                patterns.add(patternLower);
                bits.add(bit);
            }

            KeywordAutomaton build() {
                // Symbol 0 is reserved for all non-keyword characters (always transitions to root 0).
                byte[] charToSym = new byte[128];
                int nextSym = 1;
                for (String p : patterns) {
                    for (int i = 0; i < p.length(); i++) {
                        char c = p.charAt(i);
                        if (charToSym[c] == 0) {
                            byte id = (byte) nextSym++;
                            charToSym[c] = id;
                            if (c >= 'a' && c <= 'z') {
                                charToSym[c - 32] = id;
                            }
                        }
                    }
                }
                int alpha = nextSym;
                List<int[]> nextTable = new ArrayList<>();
                List<Integer> outList = new ArrayList<>();
                nextTable.add(newRow(alpha));
                outList.add(0);

                for (int k = 0; k < patterns.size(); k++) {
                    String p = patterns.get(k);
                    int bit = bits.get(k);
                    int state = 0;
                    for (int i = 0; i < p.length(); i++) {
                        int sym = charToSym[p.charAt(i)];
                        int[] row = nextTable.get(state);
                        int nxt = row[sym];
                        if (nxt < 0) {
                            nxt = nextTable.size();
                            row[sym] = nxt;
                            nextTable.add(newRow(alpha));
                            outList.add(0);
                        }
                        state = nxt;
                    }
                    outList.set(state, outList.get(state) | bit);
                }

                int numStates = nextTable.size();
                int[] fail = new int[numStates];
                int[] output = new int[numStates];
                for (int i = 0; i < numStates; i++) {
                    output[i] = outList.get(i);
                }

                int[] queue = new int[numStates];
                int qHead = 0;
                int qTail = 0;

                int[] rootRow = nextTable.get(0);
                for (int sym = 0; sym < alpha; sym++) {
                    int nxt = rootRow[sym];
                    if (nxt > 0) {
                        fail[nxt] = 0;
                        queue[qTail++] = nxt;
                    } else {
                        rootRow[sym] = 0;
                    }
                }

                while (qHead < qTail) {
                    int u = queue[qHead++];
                    int[] uRow = nextTable.get(u);
                    int[] failRow = nextTable.get(fail[u]);
                    for (int sym = 0; sym < alpha; sym++) {
                        int v = uRow[sym];
                        if (v >= 0) {
                            fail[v] = failRow[sym];
                            output[v] |= output[fail[v]];
                            queue[qTail++] = v;
                        } else {
                            uRow[sym] = failRow[sym];
                        }
                    }
                }

                short[] flat = new short[numStates * alpha];
                for (int s = 0; s < numStates; s++) {
                    int[] row = nextTable.get(s);
                    int base = s * alpha;
                    for (int sym = 0; sym < alpha; sym++) {
                        flat[base + sym] = (short) row[sym];
                    }
                }
                return new KeywordAutomaton(charToSym, alpha, flat, output);
            }

            private static int[] newRow(int alpha) {
                int[] row = new int[alpha];
                Arrays.fill(row, -1);
                return row;
            }
        }
    }
}
