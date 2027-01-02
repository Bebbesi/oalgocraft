package com.oalgocraft.mind.companion.ai;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.companion.ai.FbxModelCatalogReader.BatchApplyResult;
import com.oalgocraft.mind.companion.ai.FbxModelCatalogReader.CatalogItem;
import com.oalgocraft.mind.companion.ai.FbxModelCatalogReader.GoGoLocoState;
import com.oalgocraft.mind.companion.ai.FbxModelCatalogReader.ModelCatalog;
import com.oalgocraft.mind.companion.ai.FbxModelCatalogReader.PresetApplyResult;
import com.oalgocraft.mind.companion.ai.FbxModelCatalogReader.PromptContextExtras;
import com.oalgocraft.mind.companion.entity.CompanionProfile;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import com.oalgocraft.mind.companion.net.CompanionNetworking;
import com.oalgocraft.mind.core.OalgoMindConfig;
import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import net.neoforged.fml.loading.FMLEnvironment;

/**
 * Server-safe autonomous avatar, outfit, expression, and GoGoLoco controller + live LLM prompt
 * context builder for {@link OalgoCompanionEntity}.
 *
 * <p>Strictly free of {@code dev.fbxskins.*} and client-side imports. Uses
 * {@link FbxModelCatalogReader} to introspect any installed FBX avatar's {@code <model>.json}
 * catalog and executes outfit sets, toggles, sliders, expressions, and GoGoLoco state updates
 * cleanly on the server while optionally notifying the client FBX bridge via reflection when
 * running on a client distribution.
 */
public final class CompanionAvatarBrainExecutor {
    private static final String FBX_BRIDGE_CLASS = "com.oalgocraft.mind.companion.client.FbxCompanionBridge";
    private static final float DEFAULT_HEIGHT_STEP = 0.25f;
    private static final boolean IS_CLIENT_DIST = detectClientDist();
    private static final Pattern SIGNED_FLOAT_PATTERN = Pattern.compile("([+-]?\\d+(?:[.,]\\d+)?)");
    private static final Pattern CLAUSE_SPLIT_PATTERN = Pattern.compile(
            "\\s*(?:[,;+]|\\b(?:e|ed|and|poi|then|plus)\\b)\\s*",
            Pattern.CASE_INSENSITIVE | Pattern.UNICODE_CASE
    );
    private static final Pattern WITH_MODIFIER_PATTERN = Pattern.compile(
            "\\s+\\b(con|with|senza|without)\\b\\s+",
            Pattern.CASE_INSENSITIVE | Pattern.UNICODE_CASE
    );
    private static final Pattern FAVORITE_SLOT_BAD_CHARS = Pattern.compile("[^a-z0-9_\\-]+");
    private static final Pattern FAVORITE_SLOT_EDGE_UNDERSCORES = Pattern.compile("^_+|_+$");
    private static final Pattern MODIFIER_ARTICLE_PREFIX = Pattern.compile(
            "^(?i)(il|lo|la|le|li|gli|l'|un|una|uno|del|della|dei|delle|the|a|an|my|your)\\s+");
    private static final Pattern CLEAN_AFTER_ARTICLE_PREFIX = Pattern.compile(
            "^(?i)(il|lo|la|le|li|gli|l'|un|una|uno|del|della|dei|delle|the|a|an|my|your|to|in|into|a)\\s+");
    private static final Pattern FAVORITE_FILLER_PREFIX = Pattern.compile(
            "^(?i)(chiamato|chiamata|nome|named|called|slot|as|come)\\s+");
    private static final Pattern ITALIAN_WORD_PATTERN = Pattern.compile("\\b(blu|ali|posa|alza)\\b");
    private static final Pattern RIDI_WORD_PATTERN = Pattern.compile("\\bridi\\b");

    // Pre-allocated phrase tables to eliminate per-message String[] varargs allocations on chat routing
    private static final String[] PHRASES_LIST_FAV = {
            "quali outfit preferiti", "lista outfit preferiti", "i tuoi outfit preferiti",
            "list favorite outfits", "list favourite outfits", "what favorite outfits", "what favourite outfits",
            "my favorite outfits", "your favorite outfits"
    };
    private static final String[] PHRASES_LIST_FAV_BLOCK = {
            "metti", "indossa", "usa", "applica", "wear", "put on", "apply", "salva", "save"
    };
    private static final String[] PHRASES_SAVE_FAV = {
            "salva questo outfit come preferito", "salva l'outfit come preferito",
            "salva outfit come preferito", "salva outfit preferito",
            "salva come outfit preferito", "salva come preferito",
            "save this outfit as favorite", "save this outfit as favourite",
            "save outfit as favorite", "save outfit as favourite",
            "save favorite outfit", "save favourite outfit",
            "save as favorite outfit", "save as favourite outfit"
    };
    private static final String[] PHRASES_APPLY_FAV = {
            "metti il tuo outfit preferito", "indossa il tuo outfit preferito",
            "usa il tuo outfit preferito", "metti l'outfit preferito", "indossa l'outfit preferito",
            "metti outfit preferito", "applica outfit preferito", "usa outfit preferito",
            "wear your favorite outfit", "wear your favourite outfit",
            "put on your favorite outfit", "put on your favourite outfit",
            "apply favorite outfit", "apply favourite outfit",
            "wear favorite outfit", "wear favourite outfit",
            "load favorite outfit", "load favourite outfit"
    };
    private static final String[] PHRASES_RESET_OUTFIT = {
            "reset outfit", "resetta outfit", "resetta l'outfit", "ripristina outfit",
            "togli tutto", "outfit predefinito", "default outfit", "clear outfit"
    };
    private static final String[] PHRASES_LIST_OPTIONS = {
            "che outfit hai", "quali outfit", "lista outfit", "what outfits", "list outfits",
            "che pose hai", "quali pose", "lista pose", "what poses", "list poses", "gogoloco options"
    };
    private static final String[] PHRASES_UNLOCK_POSE = {
            "sblocca la posa", "sblocca posa", "unlock pose", "pose lock off", "disattiva blocco posa"
    };
    private static final String[] PHRASES_LOCK_POSE = {
            "blocca la posa", "blocca posa", "lock pose", "pose lock on", "attiva blocco posa", "mantieni la posa", "hold pose"
    };
    private static final String[] PHRASES_AUTOSTAND_OFF = {
            "auto stand off", "autostand off", "non alzarti"
    };
    private static final String[] PHRASES_AUTOSTAND_ON = {
            "auto stand on", "autostand on", "alzati quando cammini"
    };
    private static final String[] PHRASES_RESET_HEIGHT = {
            "resetta altezza", "reset altezza", "altezza normale", "reset height", "default height"
    };
    private static final String[] PHRASES_LOWER_HEIGHT = {
            "abbassa l'altezza", "abbassa altezza", "più bassa", "piu bassa",
            "lower height", "height down", "move lower", "float down"
    };
    private static final String[] PHRASES_RAISE_HEIGHT = {
            "alza l'altezza", "alza altezza", "più alta", "piu alta",
            "raise height", "height up", "move higher", "float up"
    };
    private static final String[] PHRASES_SET_HEIGHT = {
            "imposta altezza", "altezza a ", "set height", "height offset"
    };
    private static final String[] PHRASES_OUTFIT_SET_DETECT = {
            "cambia outfit", "cambiami outfit", "metti l'outfit", "metti outfit",
            "indossa l'outfit", "indossa outfit", "usa l'outfit", "usa outfit",
            "change outfit", "switch outfit", "apply outfit", "wear outfit", "outfit set"
    };
    private static final String[] PHRASES_OUTFIT_SET_CLEAN = {
            "cambia outfit in", "cambia outfit a", "cambia outfit",
            "cambiami outfit in", "cambiami outfit",
            "metti l'outfit", "metti outfit", "indossa l'outfit", "indossa outfit",
            "usa l'outfit", "usa outfit",
            "change outfit to", "change outfit", "switch outfit to", "switch outfit",
            "apply outfit set", "apply outfit", "wear outfit", "outfit set"
    };
    private static final String[] PHRASES_GOGOLOCO_POSE = {
            "siediti", "sdraiati", "stenditi", "inginocchiati", "in ginocchio",
            "accovacciati", "fluttua", "levita", "balla", "danza", "medita",
            "fai una posa", "metti in posa", "togli la posa", "reset posa", "alzati", "in piedi",
            "sit on", "sit down", "sit ", "lay down", "lie down", "lay ", "kneel", "crouch",
            "float ", "hover", "meditate", "dance", "strike a pose", "do a pose", "stand up",
            "get up", "reset pose", "clear pose", "gogoloco", "afk"
    };
    private static final String[] PHRASES_EXPRESSION = {
            "sorridi", "sorriso", "faccia felice", "arrabbiati", "arrabbiata",
            "faccia arrabbiata", "faccia triste", "fai blep", "linguaccia", "fai owo", "occhi a cuore",
            "cuori negli occhi", "occhiolino", "ridi", "fai il broncio", "faccia sorpresa",
            "smile", "look happy", "look angry", "angry face", "sad face", "look sad",
            "blep", "owo", "heart eyes", "smirk", "wink", "pout", "surprised face", "expression"
    };
    private static final String[] PHRASES_EXPRESSION_DISABLE = {
            "smetti di", "togli", "stop ", "clear ", "reset ", "no "
    };
    private static final String[] PHRASES_TOGGLE_OFF_DETECT = {
            "togli ", "togliti ", "rimuovi ", "leva ", "levati ", "disattiva ", "spegni ", "nascondi ",
            "take off ", "remove ", "disable ", "turn off ", "hide ", "unequip "
    };
    private static final String[] PHRASES_TOGGLE_OFF_CLEAN = {
            "togliti", "togli", "rimuovi", "levati", "leva", "disattiva", "spegni", "nascondi",
            "take off", "remove", "disable", "turn off", "hide", "unequip"
    };
    private static final String[] PHRASES_TOGGLE_ON_DETECT = {
            "metti ", "mettiti ", "indossa ", "attiva ", "accendi ", "mostra ", "cambia colore",
            "put on ", "wear ", "enable ", "turn on ", "show ", "set glow", "set eye", "set hair", "set fang"
    };
    private static final String[] PHRASES_TOGGLE_ON_CLEAN = {
            "mettiti", "metti", "indossa", "attiva", "accendi", "mostra", "cambia colore",
            "put on", "wear", "enable", "turn on", "show", "set"
    };
    private static final String[] PHRASES_OUTFIT_SET_HINTS = {
            "outfit", "set", "tuta", "catsuit", "streetwear",
            "cyber", "rave", "punk", "cozy", "drone", "dragon", "casual", "combat"
    };
    private static final String[] PHRASES_ITALIAN_DETECT = {
            "metti", "togli", "indossa", "cambia", "attiva", "disattiva",
            "siediti", "sdraiati", "inginocchiati", "alzati", "blocca", "sblocca",
            "abbassa", "altezza", "sorridi", "arrabbiat", "triste",
            "tuta", "maschera", "corna", "felpa", "gonna", "viola", "rosso",
            "quali", "che outfit", "che pose", "ripristina", "resetta",
            "preferito", "preferiti", "salva"
    };
    private static final String[] PHRASES_EXPRESSION_CLEAN = {
            "expression", "espressione", "faccia", "fai", "look"
    };
    private static final String[] PHRASES_NON_AVATAR = {
            "spada", "piccone", "ascia", "torcia", "torce", "blocco", "blocchi",
            "cassa", "fornace", "sword", "pickaxe", "axe", "torch", "block", "chest", "furnace"
    };
    public static final String DEFAULT_FAVORITE_SLOT = "default";

    public enum AvatarActionKind {
        APPLY_OUTFIT_SET,
        SET_TOGGLE,
        SET_SLIDER,
        RESET_OUTFIT,
        SET_EXPRESSION,
        SET_GOGOLOCO,
        COMPOUND_APPEARANCE,
        SAVE_FAVORITE_OUTFIT,
        APPLY_FAVORITE_OUTFIT,
        LIST_FAVORITE_OUTFITS,
        LIST_OPTIONS,
        NONE
    }

    /**
     * Pure-Java parsed representation of a compound multi-action natural-language (IT/EN)
     * appearance request combining Outfit Set, toggle/slider overrides, expression, and GoGoLoco
     * into a single atomic {@code companion.compound_appearance} execution.
     */
    public record ParsedCompoundAppearance(
            String outfitSet,
            Map<String, Float> toggles,
            String expression,
            Boolean expressionEnable,
            String pose,
            Float heightOffset,
            Float heightDelta,
            Boolean poseLock,
            Boolean autoStand,
            String language
    ) {
        public ParsedCompoundAppearance {
            outfitSet = outfitSet == null ? "" : outfitSet.trim();
            toggles = toggles == null ? Map.of() : Collections.unmodifiableMap(new LinkedHashMap<>(toggles));
            expression = expression == null ? "" : expression.trim();
            language = (language == null || language.isBlank()) ? "en" : language;
        }

        public static ParsedCompoundAppearance empty(String lang) {
            return new ParsedCompoundAppearance("", Map.of(), "", null, null, null, null, null, null, lang);
        }

        public int componentCount() {
            int count = 0;
            if (!outfitSet.isEmpty()) count++;
            count += toggles.size();
            if (!expression.isEmpty()) count++;
            if (pose != null) count++;
            if (heightOffset != null || heightDelta != null) count++;
            if (poseLock != null) count++;
            if (autoStand != null) count++;
            return count;
        }

        public boolean isCompound() {
            return componentCount() >= 2;
        }

        public boolean isMatched() {
            return componentCount() >= 1;
        }

        public JsonObject toCompoundParamsJson() {
            JsonObject o = new JsonObject();
            if (!outfitSet.isEmpty()) {
                o.addProperty("outfit_set", outfitSet);
            }
            if (!toggles.isEmpty()) {
                JsonObject t = new JsonObject();
                for (Map.Entry<String, Float> e : toggles.entrySet()) {
                    t.addProperty(e.getKey(), e.getValue());
                }
                o.add("toggles", t);
            }
            if (!expression.isEmpty()) {
                o.addProperty("expression", Boolean.FALSE.equals(expressionEnable) ? "clear" : expression);
            }
            if (pose != null) {
                o.addProperty("pose", pose.isEmpty() ? "off" : pose);
            }
            if (heightOffset != null) {
                o.addProperty("height_offset", heightOffset);
            }
            if (poseLock != null) {
                o.addProperty("pose_lock", poseLock);
            }
            if (autoStand != null) {
                o.addProperty("auto_stand", autoStand);
            }
            return o;
        }
    }

    /**
     * Pure-Java snapshot persisted per named favorite outfit slot on {@link CompanionProfile}.
     */
    public record FavoriteOutfitSnapshot(
            String fbxModel,
            String outfitSet,
            Map<String, Float> fbxMenu,
            String fbxPose,
            float heightOffset,
            boolean poseLock,
            boolean autoStand
    ) {
        public FavoriteOutfitSnapshot {
            fbxModel = fbxModel == null ? "" : fbxModel.trim();
            outfitSet = outfitSet == null ? "" : outfitSet.trim();
            fbxMenu = fbxMenu == null ? Map.of() : Collections.unmodifiableMap(new LinkedHashMap<>(fbxMenu));
            fbxPose = CompanionProfile.normalizeFbxPose(fbxPose);
            heightOffset = FbxModelCatalogReader.clampHeightOffset(heightOffset);
        }

        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("fbxModel", fbxModel);
            o.addProperty("outfitSet", outfitSet);
            JsonObject menu = new JsonObject();
            for (Map.Entry<String, Float> e : fbxMenu.entrySet()) {
                menu.addProperty(e.getKey(), e.getValue());
            }
            o.add("fbxMenu", menu);
            o.addProperty("fbxPose", fbxPose);
            o.addProperty("heightOffset", heightOffset);
            o.addProperty("poseLock", poseLock);
            o.addProperty("autoStand", autoStand);
            return o;
        }

        public String toJsonString() {
            return toJson().toString();
        }

        public static Optional<FavoriteOutfitSnapshot> parse(String json) {
            if (json == null || json.isBlank()) {
                return Optional.empty();
            }
            try {
                JsonElement el = JsonParser.parseString(json);
                if (!el.isJsonObject()) {
                    return Optional.empty();
                }
                JsonObject o = el.getAsJsonObject();
                String model = JsonUtil.getString(o, "fbxModel", "");
                String set = JsonUtil.getString(o, "outfitSet", "");
                Map<String, Float> menu = new LinkedHashMap<>();
                if (o.has("fbxMenu") && o.get("fbxMenu").isJsonObject()) {
                    for (Map.Entry<String, JsonElement> e : o.getAsJsonObject("fbxMenu").entrySet()) {
                        if (e.getValue().isJsonPrimitive() && e.getValue().getAsJsonPrimitive().isNumber()) {
                            float v = e.getValue().getAsFloat();
                            if (Float.isFinite(v)) {
                                menu.put(e.getKey(), v);
                            }
                        }
                    }
                }
                String pose = JsonUtil.getString(o, "fbxPose", "");
                float h = (float) JsonUtil.getDouble(o, "heightOffset", 0.0);
                boolean lock = JsonUtil.getBool(o, "poseLock", false);
                boolean autoStand = JsonUtil.getBool(o, "autoStand", true);
                return Optional.of(new FavoriteOutfitSnapshot(model, set, menu, pose, h, lock, autoStand));
            } catch (Throwable ignored) {
                return Optional.empty();
            }
        }
    }

    public static String normalizeFavoriteSlot(String raw) {
        if (raw == null || raw.isBlank()) {
            return DEFAULT_FAVORITE_SLOT;
        }
        String cleaned = FAVORITE_SLOT_BAD_CHARS.matcher(raw.trim().toLowerCase(Locale.ROOT)).replaceAll("_");
        cleaned = FAVORITE_SLOT_EDGE_UNDERSCORES.matcher(cleaned).replaceAll("");
        if (cleaned.isEmpty()) {
            return DEFAULT_FAVORITE_SLOT;
        }
        return cleaned.length() > 32 ? cleaned.substring(0, 32) : cleaned;
    }

    /**
     * Pure-Java parsed representation of a natural-language (Italian or English) avatar or
     * GoGoLoco request — testable without a running Minecraft server.
     */
    public record ParsedAvatarAction(
            AvatarActionKind kind,
            String target,
            Float value,
            String pose,
            Float heightOffset,
            Float heightDelta,
            Boolean poseLock,
            Boolean autoStand,
            String language
    ) {
        public static ParsedAvatarAction none(String lang) {
            return new ParsedAvatarAction(AvatarActionKind.NONE, "", null, null, null, null, null, null, lang);
        }

        public boolean isMatched() {
            return kind != AvatarActionKind.NONE;
        }
    }

    private CompanionAvatarBrainExecutor() {
    }

    // -------------------------------------------------------------------------
    // Effective Model & GoGoLoco State Inspection
    // -------------------------------------------------------------------------

    /**
     * Resolves the effective FBX model key for {@code companion} (entity override > config
     * default; {@code "none"} explicitly disables FBX).
     */
    public static String resolveEffectiveModel(OalgoCompanionEntity companion) {
        if (companion == null) {
            return "";
        }
        String entityModel = CompanionProfile.normalizeFbxModel(companion.getFbxModel());
        if (CompanionProfile.FBX_MODEL_NONE.equalsIgnoreCase(entityModel)) {
            return "";
        }
        if (!entityModel.isEmpty()) {
            return entityModel;
        }
        String cfgDefault = MindContext.get()
                .findService(OalgoMindConfig.class)
                .map(OalgoMindConfig::defaultFbxModel)
                .orElse("");
        String normDef = CompanionProfile.normalizeFbxModel(cfgDefault);
        return CompanionProfile.FBX_MODEL_NONE.equalsIgnoreCase(normDef) ? "" : normDef;
    }

    public static GoGoLocoState readGoGoLocoState(OalgoCompanionEntity companion) {
        if (companion == null) {
            return GoGoLocoState.DEFAULT;
        }
        return GoGoLocoState.parseJson(companion.getFbxGoGoLocoJson(), companion.getFbxPose());
    }

    // -------------------------------------------------------------------------
    // Live LLM Prompt & Structured Context Builders
    // -------------------------------------------------------------------------

    /**
     * Builds a compact, live JSON avatar + GoGoLoco context snapshot for inclusion in
     * {@code companion.chat} / {@code companion.voice_heard} SSE events and RPC responses.
     */
    public static JsonObject buildAvatarContextJson(OalgoCompanionEntity companion) {
        if (companion == null) {
            return new JsonObject();
        }
        String modelKey = resolveEffectiveModel(companion);
        Map<String, Float> overrides = companion.getFbxMenuOverrides();
        GoGoLocoState gogo = readGoGoLocoState(companion);
        ModelCatalog catalog = FbxModelCatalogReader.loadCatalog(modelKey);
        List<String> favSlots = new ArrayList<>(companion.getFavoriteOutfits().keySet());
        String catalogSource = FbxModelCatalogReader.resolveCatalogSource(modelKey);
        PromptContextExtras extras = new PromptContextExtras(
                companion.isAutoEmotes(),
                companion.isAutoIdlePose(),
                companion.getIdleDelaySec(),
                favSlots,
                catalogSource
        );

        JsonObject ctx = new JsonObject();
        ctx.addProperty("fbxModel", modelKey);
        ctx.addProperty("catalogFound", !catalog.isEmpty());
        ctx.addProperty("catalogSource", catalogSource);
        ctx.addProperty("activeOutfitSet", catalog.detectActiveOutfitSet(overrides).orElse(""));
        ctx.addProperty("activeExpression", catalog.detectActiveExpression(overrides).orElse(""));
        ctx.addProperty("autoEmotes", companion.isAutoEmotes());
        ctx.addProperty("autoIdlePose", companion.isAutoIdlePose());
        ctx.addProperty("idleDelaySec", companion.getIdleDelaySec());

        JsonArray favArr = new JsonArray();
        favSlots.forEach(favArr::add);
        ctx.add("favoriteOutfits", favArr);

        JsonArray setsArr = new JsonArray();
        for (CatalogItem preset : catalog.outfitSets()) {
            setsArr.add(preset.path());
        }
        ctx.add("outfitSets", setsArr);

        JsonObject activeOverridesObj = new JsonObject();
        for (Map.Entry<String, Float> e : overrides.entrySet()) {
            activeOverridesObj.addProperty(e.getKey(), e.getValue());
        }
        ctx.add("currentOverrides", activeOverridesObj);
        ctx.add("gogoloco", gogo.toJson());
        ctx.addProperty("promptContext", FbxModelCatalogReader.buildPromptContextBlock(catalog, overrides, gogo, extras));
        return ctx;
    }

    /**
     * Builds a complete live LLM system prompt for {@code companion} combining identity,
     * personality, autonomous avatar/GoGoLoco instructions, and live catalog state.
     */
    public static String buildLiveSystemPrompt(OalgoCompanionEntity companion, String lang) {
        boolean it = lang != null && lang.trim().toLowerCase(Locale.ROOT).startsWith("it");
        String name = companion != null ? companion.getCompanionName() : "Kaira";
        String role = companion != null ? companion.getRole() : CompanionProfile.ROLE_ASSISTANT;
        String personality = companion != null ? companion.getProfile().personality() : "";
        String modelKey = companion != null ? resolveEffectiveModel(companion) : "";
        Map<String, Float> overrides = companion != null ? companion.getFbxMenuOverrides() : Map.of();
        GoGoLocoState gogo = readGoGoLocoState(companion);
        PromptContextExtras extras = companion != null
                ? new PromptContextExtras(
                        companion.isAutoEmotes(),
                        companion.isAutoIdlePose(),
                        companion.getIdleDelaySec(),
                        new ArrayList<>(companion.getFavoriteOutfits().keySet()),
                        FbxModelCatalogReader.resolveCatalogSource(modelKey))
                : PromptContextExtras.DEFAULT;
        String catalogBlock = FbxModelCatalogReader.buildPromptContextBlock(modelKey, overrides, gogo, extras);

        return buildLiveSystemPrompt(name, role, personality, catalogBlock, it);
    }

    /**
     * Pure-Java overload for building the live LLM system prompt without a live entity instance.
     */
    public static String buildLiveSystemPrompt(
            String companionName,
            String role,
            String personality,
            String catalogBlock,
            boolean italian
    ) {
        StringBuilder sb = new StringBuilder();
        if (italian) {
            sb.append("Sei ").append(companionName).append(" (ruolo: ").append(role)
                    .append("), una compagna AI embodied in Minecraft 26.4 (OalgoCraft). ");
            if (personality != null && !personality.isBlank()) {
                sb.append(personality).append(' ');
            }
            sb.append("Rispondi in modo naturale e conciso (1-2 frasi brevi adatte anche alla voce) e usa i tool per agire nel mondo.\n\n");
            sb.append("CONTROLLO AUTONOMO AVATAR 3D, EMOTE & GOGOLOCO:\n");
            sb.append("- Per richieste multi-azione in un solo turno (es. outfit + toggle/glow + espressione + posa GoGoLoco), preferisci SEMPRE `mc_companion_compound_appearance` (atomico in una sola chiamata!).\n");
            sb.append("- Puoi anche usare i tool dedicati: Outfit Set (`mc_companion_apply_outfit_set`), singoli toggle/slider/swap materiali (`mc_companion_set_outfit` / `mc_companion_set_outfit_batch`), espressioni facciali (`mc_companion_set_expression`), auto-emote/idle (`mc_companion_set_auto_emote`), outfit preferiti (`mc_companion_save_favorite_outfit` / `mc_companion_apply_favorite_outfit`), reset (`mc_companion_reset_outfit`), e GoGoLoco (`mc_companion_set_gogoloco` con `pose`, `height_offset` [-1.0..1.5], `pose_lock`, `auto_stand`).\n");
            sb.append("- Esegui subito questi tool sia quando il giocatore lo chiede in italiano o inglese sia proattivamente durante il roleplay.\n");
            sb.append("- Usa sempre i path esatti dal catalogo live qui sotto quando disponibili (oppure chiama `mc_companion_get_avatar_catalog` / `mc_companion_list_gogoloco` per ricaricarli).\n\n");
        } else {
            sb.append("You are ").append(companionName).append(" (role: ").append(role)
                    .append("), an embodied AI companion in Minecraft 26.4 (OalgoCraft). ");
            if (personality != null && !personality.isBlank()) {
                sb.append(personality).append(' ');
            }
            sb.append("Reply naturally and concisely (1-2 short sentences ideal for voice chat) and use tools to act in-world.\n\n");
            sb.append("AUTONOMOUS 3D AVATAR, EMOTES & GOGOLOCO CONTROL:\n");
            sb.append("- For multi-action requests in one turn (e.g. Outfit Set + toggles/glow + expression + GoGoLoco pose), ALWAYS prefer `mc_companion_compound_appearance` (single atomic call!).\n");
            sb.append("- Dedicated tools are also available: Outfit Sets (`mc_companion_apply_outfit_set`), individual toggles/sliders/swaps (`mc_companion_set_outfit` / `mc_companion_set_outfit_batch`), facial expressions (`mc_companion_set_expression`), autonomous emotes/idle poses (`mc_companion_set_auto_emote`), favorite outfit slots (`mc_companion_save_favorite_outfit` / `mc_companion_apply_favorite_outfit`), outfit reset (`mc_companion_reset_outfit`), and GoGoLoco (`mc_companion_set_gogoloco` with `pose`, `height_offset` [-1.0..1.5], `pose_lock`, `auto_stand`).\n");
            sb.append("- Call these tools immediately whenever the player asks in English or Italian AND proactively during roleplay.\n");
            sb.append("- Prefer exact paths from the live catalog below (or call `mc_companion_get_avatar_catalog` / `mc_companion_list_gogoloco` to refresh).\n\n");
        }
        if (catalogBlock != null && !catalogBlock.isBlank()) {
            sb.append(catalogBlock);
        }
        return sb.toString();
    }

    // -------------------------------------------------------------------------
    // Server-Side Avatar & GoGoLoco Action Executors
    // -------------------------------------------------------------------------

    /**
     * Atomically applies a named Outfit Set preset (fuzzy/case-insensitive match) on
     * {@code companion}, falling back to a matching outfit toggle if the model defines no preset.
     */
    public static JsonObject applyOutfitSet(OalgoCompanionEntity companion, String presetQuery) {
        if (companion == null) {
            return JsonUtil.err("NO_COMPANION", "Companion is null");
        }
        if (presetQuery == null || presetQuery.isBlank()) {
            return JsonUtil.err("MISSING_PRESET", "Missing Outfit Set name or path");
        }
        String modelKey = resolveEffectiveModel(companion);
        if (modelKey.isEmpty()) {
            return JsonUtil.err("NO_FBX_MODEL", "Companion has no active FBX avatar model");
        }
        ModelCatalog catalog = FbxModelCatalogReader.loadCatalog(modelKey);
        Map<String, Float> current = companion.getFbxMenuOverrides();

        Optional<PresetApplyResult> presetRes = catalog.resolvePresetOverrides(presetQuery, current);
        if (presetRes.isPresent()) {
            PresetApplyResult applied = presetRes.get();
            companion.replaceFbxMenuOverrides(applied.mergedOverrides());
            if (isClientDist()) {
                invokeClientApplyPresetOrBatch(companion.getUUID(), modelKey, applied.preset().path(), applied.mergedOverrides());
            }
            CompanionNetworking.markRosterDirty();
            JsonObject o = JsonUtil.ok();
            o.addProperty("name", companion.getCompanionName());
            o.addProperty("uuid", companion.getStringUUID());
            o.addProperty("model", modelKey);
            o.addProperty("preset", applied.preset().path());
            o.addProperty("label", applied.preset().label());
            o.addProperty("appliedCount", applied.appliedValues().size());
            o.addProperty("activeOutfitSet", catalog.detectActiveOutfitSet(applied.mergedOverrides()).orElse(applied.preset().path()));
            o.addProperty("fbxMenuJson", companion.getFbxMenuJson());
            o.add("fbxMenu", toFloatJson(companion.getFbxMenuOverrides()));
            o.addProperty("message", companion.getCompanionName() + " outfit set -> " + applied.preset().label());
            return o;
        }

        // Graceful fallback: if model has a matching toggle under Outfits/... activate it.
        Optional<CatalogItem> toggleFallback = catalog.findToggleOrSlider(presetQuery);
        if (toggleFallback.isPresent() && toggleFallback.get().isToggle()) {
            return setOutfitItem(companion, toggleFallback.get().path(), 1.0f);
        }

        JsonObject err = JsonUtil.err("PRESET_NOT_FOUND", "No Outfit Set matching '" + presetQuery + "' for model '" + modelKey + "'");
        JsonArray avail = new JsonArray();
        for (CatalogItem p : catalog.outfitSets()) {
            avail.add(p.path());
        }
        err.add("availableOutfitSets", avail);
        return err;
    }

    /**
     * Updates a single toggle, slider, expression, or material swap on {@code companion} with
     * fuzzy/bilingual path resolution and exclusive radio-group enforcement.
     */
    public static JsonObject setOutfitItem(OalgoCompanionEntity companion, String query, float rawValue) {
        if (companion == null) {
            return JsonUtil.err("NO_COMPANION", "Companion is null");
        }
        if (query == null || query.isBlank()) {
            return JsonUtil.err("MISSING_PATH", "Missing toggle or slider path");
        }
        if (!Float.isFinite(rawValue)) {
            return JsonUtil.err("INVALID_VALUE", "Value must be finite");
        }
        String modelKey = resolveEffectiveModel(companion);
        ModelCatalog catalog = modelKey.isEmpty() ? ModelCatalog.empty("") : FbxModelCatalogReader.loadCatalog(modelKey);
        Map<String, Float> current = companion.getFbxMenuOverrides();

        Optional<CatalogItem> matched = catalog.findMenuItem(query);
        if (matched.isPresent() && matched.get().isPreset() && rawValue > 0.5f) {
            return applyOutfitSet(companion, matched.get().path());
        }

        String canonicalPath;
        float appliedValue;
        Map<String, Float> merged;
        if (matched.isPresent() && !matched.get().isPose()) {
            CatalogItem item = matched.get();
            canonicalPath = item.path();
            merged = catalog.applyOverrideWithGroups(current, item, rawValue);
            appliedValue = merged.getOrDefault(canonicalPath, rawValue);
        } else if (catalog.isEmpty()) {
            canonicalPath = CompanionProfile.sanitizeMenuPath(query);
            if (canonicalPath.isEmpty()) {
                return JsonUtil.err("INVALID_PATH", "Invalid menu path");
            }
            appliedValue = Math.max(0.0f, Math.min(10.0f, rawValue));
            Map<String, Float> next = new LinkedHashMap<>(current);
            next.put(canonicalPath, appliedValue);
            merged = next;
        } else {
            return JsonUtil.err("ITEM_NOT_FOUND", "No menu item matching '" + query + "' in model '" + modelKey + "'");
        }

        companion.replaceFbxMenuOverrides(merged);
        if (isClientDist() && !modelKey.isEmpty()) {
            invokeClientSetMenuBatchOrSingle(companion.getUUID(), modelKey, canonicalPath, appliedValue, merged);
        }
        CompanionNetworking.markRosterDirty();

        JsonObject o = JsonUtil.ok();
        o.addProperty("name", companion.getCompanionName());
        o.addProperty("uuid", companion.getStringUUID());
        o.addProperty("model", modelKey);
        o.addProperty("path", canonicalPath);
        o.addProperty("value", appliedValue);
        o.addProperty("activeOutfitSet", catalog.detectActiveOutfitSet(merged).orElse(""));
        o.addProperty("fbxMenuJson", companion.getFbxMenuJson());
        o.add("fbxMenu", toFloatJson(companion.getFbxMenuOverrides()));
        o.addProperty("message", companion.getCompanionName() + " outfit " + canonicalPath + " -> " + appliedValue);
        return o;
    }

    /**
     * Atomically applies a map of {@code {toggleOrSliderPath -> value}} updates in one operation.
     */
    public static JsonObject setOutfitBatch(OalgoCompanionEntity companion, Map<String, Float> updates) {
        if (companion == null) {
            return JsonUtil.err("NO_COMPANION", "Companion is null");
        }
        if (updates == null || updates.isEmpty()) {
            return JsonUtil.err("EMPTY_BATCH", "Provide at least one toggle/slider entry");
        }
        String modelKey = resolveEffectiveModel(companion);
        ModelCatalog catalog = modelKey.isEmpty() ? ModelCatalog.empty("") : FbxModelCatalogReader.loadCatalog(modelKey);
        BatchApplyResult batch = catalog.applyBatchWithGroups(companion.getFbxMenuOverrides(), updates);
        if (batch.applied().isEmpty()) {
            JsonObject err = JsonUtil.err("NO_MATCHING_ITEMS", "None of the requested outfit entries matched model '" + modelKey + "'");
            JsonArray unres = new JsonArray();
            batch.unresolved().forEach(unres::add);
            err.add("unresolved", unres);
            return err;
        }
        companion.replaceFbxMenuOverrides(batch.mergedOverrides());
        if (isClientDist() && !modelKey.isEmpty()) {
            invokeClientSetMenuBatch(companion.getUUID(), modelKey, batch.mergedOverrides());
        }
        CompanionNetworking.markRosterDirty();

        JsonObject o = JsonUtil.ok();
        o.addProperty("name", companion.getCompanionName());
        o.addProperty("uuid", companion.getStringUUID());
        o.addProperty("model", modelKey);
        o.add("applied", toFloatJson(batch.applied()));
        o.addProperty("appliedCount", batch.applied().size());
        JsonArray unres = new JsonArray();
        batch.unresolved().forEach(unres::add);
        o.add("unresolved", unres);
        o.addProperty("activeOutfitSet", catalog.detectActiveOutfitSet(batch.mergedOverrides()).orElse(""));
        o.addProperty("fbxMenuJson", companion.getFbxMenuJson());
        o.add("fbxMenu", toFloatJson(companion.getFbxMenuOverrides()));
        o.addProperty("message", companion.getCompanionName() + " updated " + batch.applied().size() + " outfit item(s)");
        return o;
    }

    /**
     * Resets all FBX menu overrides on {@code companion} back to model defaults.
     */
    public static JsonObject resetOutfit(OalgoCompanionEntity companion) {
        if (companion == null) {
            return JsonUtil.err("NO_COMPANION", "Companion is null");
        }
        String modelKey = resolveEffectiveModel(companion);
        companion.clearFbxMenuOverrides();
        if (isClientDist() && !modelKey.isEmpty()) {
            invokeClientResetMenu(companion.getUUID(), modelKey);
        }
        CompanionNetworking.markRosterDirty();
        ModelCatalog catalog = modelKey.isEmpty() ? ModelCatalog.empty("") : FbxModelCatalogReader.loadCatalog(modelKey);

        JsonObject o = JsonUtil.ok();
        o.addProperty("name", companion.getCompanionName());
        o.addProperty("uuid", companion.getStringUUID());
        o.addProperty("model", modelKey);
        o.addProperty("reset", true);
        o.addProperty("activeOutfitSet", catalog.detectActiveOutfitSet(Map.of()).orElse(""));
        o.addProperty("fbxMenuJson", companion.getFbxMenuJson());
        o.add("fbxMenu", new JsonObject());
        o.addProperty("message", companion.getCompanionName() + " outfit reset to defaults");
        return o;
    }

    /**
     * Activates or clears a facial expression toggle on {@code companion}. Passing {@code "clear"},
     * {@code "none"}, {@code "off"}, {@code "neutral"}, or {@code "reset"} clears all active
     * expressions and unlocks {@link CompanionAutoEmoteController}.
     */
    public static JsonObject setExpression(OalgoCompanionEntity companion, String expressionQuery, boolean enable) {
        return setExpression(companion, expressionQuery, enable, 0);
    }

    public static JsonObject setExpression(
            OalgoCompanionEntity companion,
            String expressionQuery,
            boolean enable,
            int durationSec
    ) {
        if (companion == null) {
            return JsonUtil.err("NO_COMPANION", "Companion is null");
        }
        String modelKey = resolveEffectiveModel(companion);
        ModelCatalog catalog = modelKey.isEmpty() ? ModelCatalog.empty("") : FbxModelCatalogReader.loadCatalog(modelKey);

        String trimmed = expressionQuery == null ? "" : expressionQuery.trim();
        if (isClearExpressionToken(trimmed)) {
            Map<String, Float> working = new LinkedHashMap<>(companion.getFbxMenuOverrides());
            int cleared = 0;
            for (CatalogItem ex : catalog.expressions()) {
                working.put(ex.path(), 0.0f);
                cleared++;
            }
            companion.replaceFbxMenuOverrides(working);
            if (isClientDist() && !modelKey.isEmpty()) {
                invokeClientSetMenuBatch(companion.getUUID(), modelKey, working);
            }
            CompanionAutoEmoteController.clearManualExpression(companion.getUUID());
            CompanionNetworking.markRosterDirty();

            JsonObject o = JsonUtil.ok();
            o.addProperty("name", companion.getCompanionName());
            o.addProperty("uuid", companion.getStringUUID());
            o.addProperty("cleared", true);
            o.addProperty("clearedCount", cleared);
            o.addProperty("activeExpression", "");
            o.addProperty("fbxMenuJson", companion.getFbxMenuJson());
            o.addProperty("message", companion.getCompanionName() + " expression cleared");
            return o;
        }

        Optional<CatalogItem> expr = catalog.findExpression(trimmed);
        if (expr.isPresent()) {
            JsonObject res = setOutfitItem(companion, expr.get().path(), enable ? 1.0f : 0.0f);
            if (JsonUtil.getBool(res, "ok", false)) {
                if (enable) {
                    CompanionAutoEmoteController.notifyManualExpression(companion.getUUID(), expr.get().path(), durationSec);
                } else {
                    CompanionAutoEmoteController.clearManualExpression(companion.getUUID());
                }
                res.addProperty("activeExpression", enable ? expr.get().path() : "");
                res.addProperty("durationSec", Math.max(0, durationSec));
            }
            return res;
        }
        // Fallback: search full catalog in case expression is outside Expressions/
        Optional<CatalogItem> any = catalog.findToggleOrSlider(trimmed);
        if (any.isPresent()) {
            JsonObject res = setOutfitItem(companion, any.get().path(), enable ? 1.0f : 0.0f);
            if (JsonUtil.getBool(res, "ok", false)) {
                if (enable) {
                    CompanionAutoEmoteController.notifyManualExpression(companion.getUUID(), any.get().path(), durationSec);
                } else {
                    CompanionAutoEmoteController.clearManualExpression(companion.getUUID());
                }
                res.addProperty("activeExpression", enable ? any.get().path() : "");
                res.addProperty("durationSec", Math.max(0, durationSec));
            }
            return res;
        }
        return JsonUtil.err("EXPRESSION_NOT_FOUND", "No facial expression matching '" + expressionQuery + "'");
    }

    /**
     * Atomically applies a compound appearance change (optional Outfit Set + toggle/slider
     * overrides + expression + GoGoLoco pose/height/lock/autoStand) in ONE single server update.
     */
    public static JsonObject compoundAppearance(
            OalgoCompanionEntity companion,
            String outfitSet,
            Map<String, Float> toggles,
            String expression,
            String pose,
            Float heightOffset,
            Boolean poseLock,
            Boolean autoStand
    ) {
        return compoundAppearance(companion, outfitSet, toggles, expression, pose, heightOffset, null, poseLock, autoStand);
    }

    public static JsonObject compoundAppearance(
            OalgoCompanionEntity companion,
            String outfitSet,
            Map<String, Float> toggles,
            String expression,
            String pose,
            Float heightOffset,
            Float heightDelta,
            Boolean poseLock,
            Boolean autoStand
    ) {
        if (companion == null) {
            return JsonUtil.err("NO_COMPANION", "Companion is null");
        }
        String modelKey = resolveEffectiveModel(companion);
        ModelCatalog catalog = modelKey.isEmpty() ? ModelCatalog.empty("") : FbxModelCatalogReader.loadCatalog(modelKey);

        Map<String, Float> working = new LinkedHashMap<>(companion.getFbxMenuOverrides());
        Map<String, Float> applied = new LinkedHashMap<>();
        List<String> unresolved = new ArrayList<>();
        String appliedPresetPath = "";
        String appliedPresetLabel = "";
        boolean menuMutated = false;

        // 1. Outfit Set preset (with graceful fallback to toggle)
        if (outfitSet != null && !outfitSet.isBlank()) {
            Optional<PresetApplyResult> pr = catalog.resolvePresetOverrides(outfitSet, working);
            if (pr.isPresent()) {
                PresetApplyResult res = pr.get();
                working.clear();
                working.putAll(res.mergedOverrides());
                applied.putAll(res.appliedValues());
                appliedPresetPath = res.preset().path();
                appliedPresetLabel = res.preset().label();
                menuMutated = true;
            } else {
                Optional<CatalogItem> toggleFallback = catalog.findToggleOrSlider(outfitSet);
                if (toggleFallback.isPresent()) {
                    Map<String, Float> next = catalog.applyOverrideWithGroups(working, toggleFallback.get(), 1.0f);
                    working.clear();
                    working.putAll(next);
                    applied.put(toggleFallback.get().path(), working.getOrDefault(toggleFallback.get().path(), 1.0f));
                    menuMutated = true;
                } else {
                    unresolved.add(outfitSet);
                }
            }
        }

        // 2. Toggle / slider / material swap overrides
        if (toggles != null && !toggles.isEmpty()) {
            BatchApplyResult batch = catalog.applyBatchWithGroups(working, toggles);
            if (!batch.applied().isEmpty()) {
                working.clear();
                working.putAll(batch.mergedOverrides());
                applied.putAll(batch.applied());
                menuMutated = true;
            }
            unresolved.addAll(batch.unresolved());
        }

        // 3. Facial expression (set or clear)
        String appliedExpressionPath = null;
        boolean clearedExpression = false;
        if (expression != null && !expression.isBlank()) {
            String exprTrim = expression.trim();
            if (isClearExpressionToken(exprTrim)) {
                for (CatalogItem ex : catalog.expressions()) {
                    working.put(ex.path(), 0.0f);
                    applied.put(ex.path(), 0.0f);
                }
                clearedExpression = true;
                menuMutated = true;
            } else {
                Optional<CatalogItem> exprItem = catalog.findExpression(exprTrim);
                if (exprItem.isEmpty()) {
                    exprItem = catalog.findToggleOrSlider(exprTrim);
                }
                if (exprItem.isPresent()) {
                    Map<String, Float> next = catalog.applyOverrideWithGroups(working, exprItem.get(), 1.0f);
                    working.clear();
                    working.putAll(next);
                    appliedExpressionPath = exprItem.get().path();
                    applied.put(appliedExpressionPath, working.getOrDefault(appliedExpressionPath, 1.0f));
                    menuMutated = true;
                } else {
                    unresolved.add(exprTrim);
                }
            }
        }

        // Commit menu overrides once atomically
        if (menuMutated) {
            companion.replaceFbxMenuOverrides(working);
            if (isClientDist() && !modelKey.isEmpty()) {
                invokeClientSetMenuBatch(companion.getUUID(), modelKey, working);
            }
        }
        if (clearedExpression) {
            CompanionAutoEmoteController.clearManualExpression(companion.getUUID());
        } else if (appliedExpressionPath != null) {
            CompanionAutoEmoteController.notifyManualExpression(companion.getUUID(), appliedExpressionPath, 0);
        }

        // 4. GoGoLoco pose / height / lock / autoStand
        boolean gogoMutated = false;
        GoGoLocoState updatedGoGo = readGoGoLocoState(companion);
        if (pose != null || heightOffset != null || heightDelta != null || poseLock != null || autoStand != null) {
            String nextPose = updatedGoGo.pose();
            boolean poseValid = true;
            if (pose != null) {
                Optional<String> resolved = FbxModelCatalogReader.resolveGoGoLocoPose(pose);
                if (resolved.isPresent()) {
                    nextPose = resolved.get();
                } else {
                    unresolved.add(pose);
                    poseValid = false;
                }
            }
            float nextHeight = updatedGoGo.heightOffset();
            if (heightOffset != null && Float.isFinite(heightOffset)) {
                nextHeight = FbxModelCatalogReader.clampHeightOffset(heightOffset);
            } else if (heightDelta != null && Float.isFinite(heightDelta)) {
                nextHeight = FbxModelCatalogReader.clampHeightOffset(nextHeight + heightDelta);
            }
            boolean nextLock = poseLock != null ? poseLock : updatedGoGo.poseLock();
            boolean nextAutoStand = autoStand != null ? autoStand : updatedGoGo.autoStand();
            if (poseValid || heightOffset != null || heightDelta != null || poseLock != null || autoStand != null) {
                companion.setFbxGoGoLoco(nextPose, nextHeight, nextLock, nextAutoStand);
                if (isClientDist()) {
                    invokeClientSetGoGoLoco(companion.getUUID(), nextPose.isEmpty() ? "off" : nextPose, nextHeight, nextLock);
                }
                CompanionAutoEmoteController.notifyManualPose(companion.getUUID(), nextPose);
                updatedGoGo = new GoGoLocoState(nextPose, nextHeight, nextLock, nextAutoStand);
                gogoMutated = true;
            }
        }

        if (!menuMutated && !gogoMutated) {
            JsonObject err = JsonUtil.err("NO_CHANGES_APPLIED", "No valid appearance or GoGoLoco changes matched");
            JsonArray unres = new JsonArray();
            unresolved.forEach(unres::add);
            err.add("unresolved", unres);
            return err;
        }

        CompanionNetworking.markRosterDirty();

        Map<String, Float> finalOverrides = companion.getFbxMenuOverrides();
        String activeSet = catalog.detectActiveOutfitSet(finalOverrides).orElse(appliedPresetPath);
        String activeExpr = catalog.detectActiveExpression(finalOverrides).orElse("");

        JsonObject o = JsonUtil.ok();
        o.addProperty("name", companion.getCompanionName());
        o.addProperty("uuid", companion.getStringUUID());
        o.addProperty("model", modelKey);
        if (!appliedPresetPath.isEmpty()) {
            o.addProperty("preset", appliedPresetPath);
            o.addProperty("presetLabel", appliedPresetLabel);
        }
        o.addProperty("activeOutfitSet", activeSet);
        o.addProperty("activeExpression", activeExpr);
        o.add("applied", toFloatJson(applied));
        o.addProperty("appliedCount", applied.size());
        JsonArray unres = new JsonArray();
        for (int i = 0, n = unresolved.size(); i < n; i++) {
            unres.add(unresolved.get(i));
        }
        o.add("unresolved", unres);
        o.addProperty("fbxMenuJson", companion.getFbxMenuJson());
        o.add("fbxMenu", toFloatJson(finalOverrides));
        o.addProperty("fbxPose", companion.getFbxPose());
        o.addProperty("fbxGoGoLocoJson", companion.getFbxGoGoLocoJson());
        o.add("gogoloco", updatedGoGo.toJson());
        o.addProperty("message", companion.getCompanionName() + " compound appearance updated ("
                + applied.size() + " menu item(s), pose=" + (updatedGoGo.pose().isEmpty() ? "off" : updatedGoGo.pose()) + ")");
        return o;
    }

    /**
     * Saves {@code companion}'s current Outfit Set, menu overrides, and GoGoLoco state into a
     * named favorite outfit slot on {@link CompanionProfile}.
     */
    public static JsonObject saveFavoriteOutfit(OalgoCompanionEntity companion, String slot) {
        if (companion == null) {
            return JsonUtil.err("NO_COMPANION", "Companion is null");
        }
        String normSlot = normalizeFavoriteSlot(slot);
        String modelKey = resolveEffectiveModel(companion);
        Map<String, Float> overrides = companion.getFbxMenuOverrides();
        GoGoLocoState gogo = readGoGoLocoState(companion);
        ModelCatalog catalog = modelKey.isEmpty() ? ModelCatalog.empty("") : FbxModelCatalogReader.loadCatalog(modelKey);
        String activeSet = catalog.detectActiveOutfitSet(overrides).orElse("");

        FavoriteOutfitSnapshot snapshot = new FavoriteOutfitSnapshot(
                modelKey,
                activeSet,
                overrides,
                gogo.pose(),
                gogo.heightOffset(),
                gogo.poseLock(),
                gogo.autoStand()
        );
        companion.putFavoriteOutfit(normSlot, snapshot.toJsonString());
        CompanionNetworking.markRosterDirty();

        JsonObject o = JsonUtil.ok();
        o.addProperty("name", companion.getCompanionName());
        o.addProperty("uuid", companion.getStringUUID());
        o.addProperty("slot", normSlot);
        o.addProperty("saved", true);
        o.add("snapshot", snapshot.toJson());
        JsonArray slotsArr = new JsonArray();
        companion.getFavoriteOutfits().keySet().forEach(slotsArr::add);
        o.add("favoriteOutfits", slotsArr);
        o.addProperty("message", companion.getCompanionName() + " saved favorite outfit '" + normSlot + "'");
        return o;
    }

    /**
     * Atomically restores a previously saved favorite outfit slot onto {@code companion}.
     */
    public static JsonObject applyFavoriteOutfit(OalgoCompanionEntity companion, String slot) {
        if (companion == null) {
            return JsonUtil.err("NO_COMPANION", "Companion is null");
        }
        String normSlot = normalizeFavoriteSlot(slot);
        String rawJson = companion.getFavoriteOutfit(normSlot).orElse("");
        if (rawJson == null || rawJson.isBlank()) {
            // Case-insensitive fallback across saved slots
            for (Map.Entry<String, String> e : companion.getFavoriteOutfits().entrySet()) {
                if (e.getKey().equalsIgnoreCase(normSlot)) {
                    normSlot = e.getKey();
                    rawJson = e.getValue();
                    break;
                }
            }
        }
        if (rawJson == null || rawJson.isBlank()) {
            JsonObject err = JsonUtil.err("FAVORITE_NOT_FOUND", "No saved favorite outfit named '" + normSlot + "'");
            JsonArray slotsArr = new JsonArray();
            companion.getFavoriteOutfits().keySet().forEach(slotsArr::add);
            err.add("availableFavorites", slotsArr);
            return err;
        }
        Optional<FavoriteOutfitSnapshot> parsedOpt = FavoriteOutfitSnapshot.parse(rawJson);
        if (parsedOpt.isEmpty()) {
            return JsonUtil.err("INVALID_FAVORITE_SNAPSHOT", "Corrupted favorite outfit snapshot in slot '" + normSlot + "'");
        }
        FavoriteOutfitSnapshot snap = parsedOpt.get();
        String modelKey = resolveEffectiveModel(companion);
        companion.replaceFbxMenuOverrides(snap.fbxMenu());
        if (isClientDist() && !modelKey.isEmpty()) {
            invokeClientSetMenuBatch(companion.getUUID(), modelKey, snap.fbxMenu());
        }
        companion.setFbxGoGoLoco(snap.fbxPose(), snap.heightOffset(), snap.poseLock(), snap.autoStand());
        if (isClientDist()) {
            invokeClientSetGoGoLoco(companion.getUUID(), snap.fbxPose().isEmpty() ? "off" : snap.fbxPose(),
                    snap.heightOffset(), snap.poseLock());
        }
        CompanionAutoEmoteController.notifyManualPose(companion.getUUID(), snap.fbxPose());
        CompanionNetworking.markRosterDirty();

        ModelCatalog catalog = modelKey.isEmpty() ? ModelCatalog.empty("") : FbxModelCatalogReader.loadCatalog(modelKey);
        GoGoLocoState updatedGoGo = new GoGoLocoState(snap.fbxPose(), snap.heightOffset(), snap.poseLock(), snap.autoStand());

        JsonObject o = JsonUtil.ok();
        o.addProperty("name", companion.getCompanionName());
        o.addProperty("uuid", companion.getStringUUID());
        o.addProperty("slot", normSlot);
        o.addProperty("applied", true);
        o.addProperty("model", modelKey);
        o.addProperty("activeOutfitSet", catalog.detectActiveOutfitSet(companion.getFbxMenuOverrides()).orElse(snap.outfitSet()));
        o.addProperty("activeExpression", catalog.detectActiveExpression(companion.getFbxMenuOverrides()).orElse(""));
        o.addProperty("fbxMenuJson", companion.getFbxMenuJson());
        o.add("fbxMenu", toFloatJson(companion.getFbxMenuOverrides()));
        o.add("gogoloco", updatedGoGo.toJson());
        o.addProperty("message", companion.getCompanionName() + " applied favorite outfit '" + normSlot + "'");
        return o;
    }

    /**
     * Lists all saved favorite outfit slots on {@code companion}.
     */
    public static JsonObject listFavoriteOutfits(OalgoCompanionEntity companion) {
        if (companion == null) {
            return JsonUtil.err("NO_COMPANION", "Companion is null");
        }
        Map<String, String> favs = companion.getFavoriteOutfits();
        JsonObject o = JsonUtil.ok();
        o.addProperty("name", companion.getCompanionName());
        o.addProperty("uuid", companion.getStringUUID());
        o.addProperty("count", favs.size());
        JsonArray slots = new JsonArray();
        JsonObject details = new JsonObject();
        for (Map.Entry<String, String> e : favs.entrySet()) {
            slots.add(e.getKey());
            FavoriteOutfitSnapshot.parse(e.getValue()).ifPresent(s -> details.add(e.getKey(), s.toJson()));
        }
        o.add("favoriteOutfits", slots);
        o.add("details", details);
        return o;
    }

    private static boolean isClearExpressionToken(String s) {
        if (s == null || s.isBlank()) {
            return false;
        }
        String low = s.trim().toLowerCase(Locale.ROOT);
        return low.equals("clear") || low.equals("none") || low.equals("off")
                || low.equals("neutral") || low.equals("reset") || low.equals("neutrale");
    }

    /**
     * Updates GoGoLoco state ({@code pose}, {@code heightOffset} or {@code heightDelta},
     * {@code poseLock}, {@code autoStand}) on {@code companion}. Any {@code null} argument
     * preserves the current value.
     */
    public static JsonObject setGoGoLoco(
            OalgoCompanionEntity companion,
            String poseQuery,
            Float heightOffset,
            Float heightDelta,
            Boolean poseLock,
            Boolean autoStand
    ) {
        if (companion == null) {
            return JsonUtil.err("NO_COMPANION", "Companion is null");
        }
        GoGoLocoState current = readGoGoLocoState(companion);

        String nextPose = current.pose();
        if (poseQuery != null) {
            Optional<String> resolved = FbxModelCatalogReader.resolveGoGoLocoPose(poseQuery);
            if (resolved.isEmpty()) {
                return JsonUtil.err("UNKNOWN_POSE", "Unknown GoGoLoco pose: '" + poseQuery + "'");
            }
            nextPose = resolved.get();
        }

        float nextHeight = current.heightOffset();
        if (heightOffset != null && Float.isFinite(heightOffset)) {
            nextHeight = FbxModelCatalogReader.clampHeightOffset(heightOffset);
        } else if (heightDelta != null && Float.isFinite(heightDelta)) {
            nextHeight = FbxModelCatalogReader.clampHeightOffset(current.heightOffset() + heightDelta);
        }

        boolean nextLock = poseLock != null ? poseLock : current.poseLock();
        boolean nextAutoStand = autoStand != null ? autoStand : current.autoStand();

        companion.setFbxGoGoLoco(nextPose, nextHeight, nextLock, nextAutoStand);
        if (isClientDist()) {
            invokeClientSetGoGoLoco(companion.getUUID(), nextPose.isEmpty() ? "off" : nextPose, nextHeight, nextLock);
        }
        CompanionAutoEmoteController.notifyManualPose(companion.getUUID(), nextPose);
        CompanionNetworking.markRosterDirty();

        GoGoLocoState updated = new GoGoLocoState(nextPose, nextHeight, nextLock, nextAutoStand);
        JsonObject o = JsonUtil.ok();
        o.addProperty("name", companion.getCompanionName());
        o.addProperty("uuid", companion.getStringUUID());
        o.addProperty("fbxPose", companion.getFbxPose());
        o.addProperty("fbxGoGoLocoJson", companion.getFbxGoGoLocoJson());
        o.add("gogoloco", updated.toJson());
        o.addProperty("message", String.format(Locale.ROOT,
                "%s GoGoLoco -> pose=%s, height=%.2f, lock=%s, autoStand=%s",
                companion.getCompanionName(),
                updated.pose().isEmpty() ? "off" : updated.pose(),
                updated.heightOffset(),
                updated.poseLock(),
                updated.autoStand()));
        return o;
    }

    // -------------------------------------------------------------------------
    // Pure-Java Bilingual Italian + English Avatar / GoGoLoco Request Parser
    // -------------------------------------------------------------------------

    /**
     * Parses a compound multi-action Italian or English appearance request (Outfit Set + toggle/slider
     * overrides + facial expression + GoGoLoco pose/height/lock/autoStand) into a single
     * {@link ParsedCompoundAppearance} suitable for atomic {@code companion.compound_appearance}.
     */
    public static ParsedCompoundAppearance parseCompoundAppearance(String text) {
        if (text == null || text.isBlank()) {
            return ParsedCompoundAppearance.empty("en");
        }
        String stripped = CompanionChatRouter.stripMentions(text).trim();
        String lower = stripped.toLowerCase(Locale.ROOT);
        String lang = detectAvatarLanguage(lower);

        String[] rawClauses = CLAUSE_SPLIT_PATTERN.split(stripped);
        String outfitSet = "";
        Map<String, Float> toggles = new LinkedHashMap<>();
        String expression = "";
        Boolean expressionEnable = null;
        String pose = null;
        Float heightOffset = null;
        Float heightDelta = null;
        Boolean poseLock = null;
        Boolean autoStand = null;

        for (String rawClause : rawClauses) {
            String clause = rawClause == null ? "" : rawClause.trim();
            if (clause.isEmpty()) {
                continue;
            }
            // Extract inline "con <mod>" / "with <mod>" / "senza <mod>" / "without <mod>" modifiers
            List<String> positiveMods = new ArrayList<>();
            List<String> negativeMods = new ArrayList<>();
            String primaryClause = splitInlineModifiers(clause, positiveMods, negativeMods);

            if (!primaryClause.isEmpty()) {
                ParsedAvatarAction single = parseSingleAvatarAction(primaryClause, primaryClause.toLowerCase(Locale.ROOT), lang);
                switch (single.kind()) {
                    case APPLY_OUTFIT_SET -> {
                        if (!single.target().isEmpty()) {
                            outfitSet = single.target();
                        }
                    }
                    case SET_TOGGLE -> {
                        String t = single.target();
                        float v = single.value() != null ? single.value() : 1.0f;
                        if (!t.isEmpty()) {
                            if (v > 0.5f && outfitSet.isEmpty() && looksLikeOutfitSetPhrase(t)) {
                                outfitSet = t;
                            } else {
                                toggles.put(t, v);
                            }
                        }
                    }
                    case SET_SLIDER -> {
                        if (!single.target().isEmpty() && single.value() != null) {
                            toggles.put(single.target(), single.value());
                        }
                    }
                    case SET_EXPRESSION -> {
                        if (!single.target().isEmpty()) {
                            expression = single.target();
                            expressionEnable = single.value() == null || single.value() > 0.5f;
                        }
                    }
                    case SET_GOGOLOCO -> {
                        if (single.pose() != null) pose = single.pose();
                        if (single.heightOffset() != null) heightOffset = single.heightOffset();
                        if (single.heightDelta() != null) heightDelta = single.heightDelta();
                        if (single.poseLock() != null) poseLock = single.poseLock();
                        if (single.autoStand() != null) autoStand = single.autoStand();
                    }
                    default -> {
                    }
                }
            }

            for (String mod : positiveMods) {
                if (!mod.isEmpty() && !isNonAvatarObject(mod)) {
                    Float num = extractSignedFloat(mod);
                    if (num != null) {
                        String cleanName = SIGNED_FLOAT_PATTERN.matcher(mod).replaceAll("").trim();
                        toggles.put(cleanName.isEmpty() ? mod : cleanName, num);
                    } else {
                        toggles.put(mod, 1.0f);
                    }
                }
            }
            for (String mod : negativeMods) {
                if (!mod.isEmpty() && !isNonAvatarObject(mod)) {
                    toggles.put(mod, 0.0f);
                }
            }
        }

        return new ParsedCompoundAppearance(
                outfitSet, toggles, expression, expressionEnable,
                pose, heightOffset, heightDelta, poseLock, autoStand, lang
        );
    }

    /**
     * Parses a natural-language Italian or English chat/voice request targeting avatar outfits,
     * favorite outfit memory, compound multi-action appearance, toggles/sliders, facial
     * expressions, or GoGoLoco options. Pure Java — zero MC server needed.
     */
    public static ParsedAvatarAction parseAvatarAction(String text) {
        if (text == null || text.isBlank()) {
            return ParsedAvatarAction.none("en");
        }
        String stripped = CompanionChatRouter.stripMentions(text).trim();
        String lower = stripped.toLowerCase(Locale.ROOT);
        String lang = detectAvatarLanguage(lower);

        // 0. Favorite outfit memory (IT & EN): save / apply / list
        ParsedAvatarAction favAction = parseFavoriteOutfitAction(stripped, lower, lang);
        if (favAction != null) {
            return favAction;
        }

        // 0b. Compound multi-action appearance (2+ appearance actions in one turn)
        if (hasCompoundDelimiter(stripped)) {
            ParsedCompoundAppearance compound = parseCompoundAppearance(stripped);
            if (compound.isCompound()) {
                return new ParsedAvatarAction(
                        AvatarActionKind.COMPOUND_APPEARANCE,
                        stripped,
                        null,
                        compound.pose(),
                        compound.heightOffset(),
                        compound.heightDelta(),
                        compound.poseLock(),
                        compound.autoStand(),
                        compound.language()
                );
            }
        }

        return parseSingleAvatarAction(stripped, lower, lang);
    }

    private static ParsedAvatarAction parseFavoriteOutfitAction(String stripped, String lower, String lang) {
        // List favorite outfits
        if (containsAnyPhrase(lower, PHRASES_LIST_FAV)) {
            if (!containsAnyPhrase(lower, PHRASES_LIST_FAV_BLOCK)) {
                return new ParsedAvatarAction(AvatarActionKind.LIST_FAVORITE_OUTFITS, "", null,
                        null, null, null, null, null, lang);
            }
        }

        // Save favorite outfit
        if (containsAnyPhrase(lower, PHRASES_SAVE_FAV)) {
            String rawSlot = cleanAfterAny(stripped, lower, PHRASES_SAVE_FAV);
            String slot = normalizeFavoriteSlot(stripFavoriteSlotFillers(rawSlot));
            return new ParsedAvatarAction(AvatarActionKind.SAVE_FAVORITE_OUTFIT, slot, null,
                    null, null, null, null, null, lang);
        }

        // Apply / wear favorite outfit
        if (containsAnyPhrase(lower, PHRASES_APPLY_FAV)) {
            String rawSlot = cleanAfterAny(stripped, lower, PHRASES_APPLY_FAV);
            String slot = normalizeFavoriteSlot(stripFavoriteSlotFillers(rawSlot));
            return new ParsedAvatarAction(AvatarActionKind.APPLY_FAVORITE_OUTFIT, slot, null,
                    null, null, null, null, null, lang);
        }
        return null;
    }

    private static ParsedAvatarAction parseSingleAvatarAction(String stripped, String lower, String lang) {

        // 1. Reset outfit
        if (containsAnyPhrase(lower, PHRASES_RESET_OUTFIT)) {
            return new ParsedAvatarAction(AvatarActionKind.RESET_OUTFIT, "", null, null, null, null, null, null, lang);
        }

        // 2. Query available outfits / poses
        if (containsAnyPhrase(lower, PHRASES_LIST_OPTIONS)) {
            return new ParsedAvatarAction(AvatarActionKind.LIST_OPTIONS, lower, null, null, null, null, null, null, lang);
        }

        // 3. GoGoLoco poseLock / autoStand / heightOffset controls
        if (containsAnyPhrase(lower, PHRASES_UNLOCK_POSE)) {
            return new ParsedAvatarAction(AvatarActionKind.SET_GOGOLOCO, "", null, null, null, null, false, null, lang);
        }
        if (containsAnyPhrase(lower, PHRASES_LOCK_POSE)) {
            return new ParsedAvatarAction(AvatarActionKind.SET_GOGOLOCO, "", null, null, null, null, true, null, lang);
        }
        if (containsAnyPhrase(lower, PHRASES_AUTOSTAND_OFF)) {
            return new ParsedAvatarAction(AvatarActionKind.SET_GOGOLOCO, "", null, null, null, null, null, false, lang);
        }
        if (containsAnyPhrase(lower, PHRASES_AUTOSTAND_ON)) {
            return new ParsedAvatarAction(AvatarActionKind.SET_GOGOLOCO, "", null, null, null, null, null, true, lang);
        }
        if (containsAnyPhrase(lower, PHRASES_RESET_HEIGHT)) {
            return new ParsedAvatarAction(AvatarActionKind.SET_GOGOLOCO, "", null, null, 0.0f, null, null, null, lang);
        }
        if (containsAnyPhrase(lower, PHRASES_LOWER_HEIGHT)) {
            Float num = extractSignedFloat(lower);
            float delta = num != null ? -Math.abs(num) : -DEFAULT_HEIGHT_STEP;
            return new ParsedAvatarAction(AvatarActionKind.SET_GOGOLOCO, "", null, null, null, delta, null, null, lang);
        }
        if (containsAnyPhrase(lower, PHRASES_RAISE_HEIGHT)) {
            Float num = extractSignedFloat(lower);
            float delta = num != null ? Math.abs(num) : DEFAULT_HEIGHT_STEP;
            return new ParsedAvatarAction(AvatarActionKind.SET_GOGOLOCO, "", null, null, null, delta, null, null, lang);
        }
        if (containsAnyPhrase(lower, PHRASES_SET_HEIGHT)) {
            Float num = extractSignedFloat(lower);
            if (num != null) {
                return new ParsedAvatarAction(AvatarActionKind.SET_GOGOLOCO, "", null, null,
                        FbxModelCatalogReader.clampHeightOffset(num), null, null, null, lang);
            }
        }

        // 4. Outfit Set switching ("cambia outfit in Punk", "metti outfit Cyber Rave", "switch outfit to ...")
        if (containsAnyPhrase(lower, PHRASES_OUTFIT_SET_DETECT)) {
            String target = cleanAfterAny(stripped, lower, PHRASES_OUTFIT_SET_CLEAN);
            if (!target.isEmpty()) {
                return new ParsedAvatarAction(AvatarActionKind.APPLY_OUTFIT_SET, target, 1.0f,
                        null, null, null, null, null, lang);
            }
        }

        // 5. Explicit GoGoLoco poses ("siediti sul pavimento", "fai una posa", "sdraiati", "inginocchiati", "balla", "fluttua", "alzati")
        if (containsAnyPhrase(lower, PHRASES_GOGOLOCO_POSE)) {
            Optional<String> pose = FbxModelCatalogReader.resolveGoGoLocoPose(lower);
            if (pose.isPresent()) {
                return new ParsedAvatarAction(AvatarActionKind.SET_GOGOLOCO, pose.get(), null,
                        pose.get(), null, null, null, null, lang);
            }
        }

        // 6. Facial expressions ("sorridi", "arrabbiati", "fai blep", "smile", "heart eyes", "sad face", "wink")
        if (containsAnyPhrase(lower, PHRASES_EXPRESSION)) {
            boolean disable = containsAnyPhrase(lower, PHRASES_EXPRESSION_DISABLE);
            String target = cleanExpressionTarget(stripped, lower);
            return new ParsedAvatarAction(AvatarActionKind.SET_EXPRESSION, target, disable ? 0.0f : 1.0f,
                    null, null, null, null, null, lang);
        }

        // 7. Individual toggle OFF ("togli la maschera", "disattiva le ali", "rimuovi il cappello", "take off the mask", "disable wings")
        if (containsAnyPhrase(lower, PHRASES_TOGGLE_OFF_DETECT)) {
            String target = cleanAfterAny(stripped, lower, PHRASES_TOGGLE_OFF_CLEAN);
            if (!target.isEmpty() && !isNonAvatarObject(target)) {
                return new ParsedAvatarAction(AvatarActionKind.SET_TOGGLE, target, 0.0f,
                        null, null, null, null, null, lang);
            }
        }

        // 8. Individual toggle / material swap / slider ON ("metti la tuta in latex", "attiva le ali", "metti il glow blu", "enable wings", "put on ...")
        if (containsAnyPhrase(lower, PHRASES_TOGGLE_ON_DETECT)) {
            String target = cleanAfterAny(stripped, lower, PHRASES_TOGGLE_ON_CLEAN);
            if (!target.isEmpty() && !isNonAvatarObject(target)) {
                Float explicitNum = extractSignedFloat(target);
                if (explicitNum != null) {
                    String cleanName = SIGNED_FLOAT_PATTERN.matcher(target).replaceAll("").trim();
                    return new ParsedAvatarAction(AvatarActionKind.SET_SLIDER, cleanName.isEmpty() ? target : cleanName,
                            explicitNum, null, null, null, null, null, lang);
                }
                return new ParsedAvatarAction(AvatarActionKind.SET_TOGGLE, target, 1.0f,
                        null, null, null, null, null, lang);
            }
        }

        return ParsedAvatarAction.none(lang);
    }

    /**
     * Parses and executes a natural-language Italian or English avatar/GoGoLoco command directly
     * on {@code companion}, returning a JSON result with a natural bilingual {@code reply}.
     */
    public static JsonObject executeNaturalRequest(OalgoCompanionEntity companion, String text) {
        ParsedAvatarAction parsed = parseAvatarAction(text);
        boolean it = "it".equals(parsed.language());
        if (!parsed.isMatched()) {
            return JsonUtil.err("NOT_AVATAR_ACTION", "Text is not an avatar or GoGoLoco command");
        }
        JsonObject res;
        String reply;
        switch (parsed.kind()) {
            case APPLY_OUTFIT_SET -> {
                res = applyOutfitSet(companion, parsed.target());
                if (JsonUtil.getBool(res, "ok", false)) {
                    String lbl = JsonUtil.getString(res, "label", JsonUtil.getString(res, "path", parsed.target()));
                    reply = it ? ("Cambio outfit in " + lbl + "!") : ("Switching outfit to " + lbl + "!");
                } else {
                    reply = it ? ("Non trovo l'outfit '" + parsed.target() + "'.") : ("I couldn't find outfit '" + parsed.target() + "'.");
                }
            }
            case SET_TOGGLE, SET_SLIDER -> {
                float val = parsed.value() != null ? parsed.value() : 1.0f;
                res = setOutfitItem(companion, parsed.target(), val);
                if (JsonUtil.getBool(res, "ok", false)) {
                    String path = JsonUtil.getString(res, "path", parsed.target());
                    int slash = path.lastIndexOf('/');
                    String shortName = slash >= 0 ? path.substring(slash + 1) : path;
                    if (parsed.kind() == AvatarActionKind.SET_SLIDER) {
                        reply = it ? ("Imposto " + shortName + " a " + val + ".") : ("Set " + shortName + " to " + val + ".");
                    } else if (val > 0.5f) {
                        reply = it ? ("Attivo " + shortName + "!") : ("Enabled " + shortName + "!");
                    } else {
                        reply = it ? ("Tolgo " + shortName + "!") : ("Removed " + shortName + "!");
                    }
                } else {
                    reply = it ? ("Non trovo l'opzione '" + parsed.target() + "' sul mio avatar.")
                            : ("I couldn't find '" + parsed.target() + "' on my avatar.");
                }
            }
            case RESET_OUTFIT -> {
                res = resetOutfit(companion);
                reply = it ? "Outfit ripristinato ai valori predefiniti!" : "Reset my outfit to defaults!";
            }
            case SET_EXPRESSION -> {
                boolean enable = parsed.value() == null || parsed.value() > 0.5f;
                res = setExpression(companion, parsed.target(), enable);
                if (JsonUtil.getBool(res, "ok", false)) {
                    String path = JsonUtil.getString(res, "path", parsed.target());
                    int slash = path.lastIndexOf('/');
                    String shortName = slash >= 0 ? path.substring(slash + 1) : path;
                    reply = enable
                            ? (it ? ("Espressione " + shortName + "!") : (shortName + " expression!"))
                            : (it ? ("Tolgo l'espressione " + shortName + ".") : ("Cleared " + shortName + " expression."));
                } else {
                    reply = it ? ("Non ho l'espressione '" + parsed.target() + "'.")
                            : ("I don't have the expression '" + parsed.target() + "'.");
                }
            }
            case SET_GOGOLOCO -> {
                res = setGoGoLoco(companion, parsed.pose(), parsed.heightOffset(), parsed.heightDelta(),
                        parsed.poseLock(), parsed.autoStand());
                if (JsonUtil.getBool(res, "ok", false)) {
                    if (parsed.poseLock() != null) {
                        reply = parsed.poseLock()
                                ? (it ? "Posa bloccata!" : "Pose locked!")
                                : (it ? "Posa sbloccata!" : "Pose unlocked!");
                    } else if (parsed.heightOffset() != null || parsed.heightDelta() != null) {
                        double h = res.getAsJsonObject("gogoloco").get("heightOffset").getAsDouble();
                        reply = it ? String.format(Locale.ROOT, "Altezza regolata a %.2f!", h)
                                : String.format(Locale.ROOT, "Height offset set to %.2f!", h);
                    } else if (parsed.pose() != null && parsed.pose().isEmpty()) {
                        reply = it ? "Mi rialzo!" : "Standing back up!";
                    } else {
                        String p = parsed.pose() != null ? parsed.pose() : "pose";
                        reply = it ? ("Posa " + p + "!") : ("Switching to pose " + p + "!");
                    }
                } else {
                    reply = it ? "Non riconosco questa posa GoGoLoco." : "I don't recognize that GoGoLoco pose.";
                }
            }
            case COMPOUND_APPEARANCE -> {
                ParsedCompoundAppearance c = parseCompoundAppearance(text);
                String exprArg = c.expression().isEmpty()
                        ? null
                        : (Boolean.FALSE.equals(c.expressionEnable()) ? "clear" : c.expression());
                res = compoundAppearance(
                        companion,
                        c.outfitSet().isEmpty() ? null : c.outfitSet(),
                        c.toggles().isEmpty() ? null : c.toggles(),
                        exprArg,
                        c.pose(),
                        c.heightOffset(),
                        c.heightDelta(),
                        c.poseLock(),
                        c.autoStand()
                );
                if (JsonUtil.getBool(res, "ok", false)) {
                    int n = res.has("appliedCount") ? res.get("appliedCount").getAsInt() : 0;
                    String poseOut = res.has("fbxPose") ? res.get("fbxPose").getAsString() : "";
                    if (it) {
                        reply = poseOut.isEmpty()
                                ? ("Fatto! Ho aggiornato " + n + " opzioni del look in un solo colpo!")
                                : ("Fatto! Look aggiornato (" + n + " opzioni) e posa " + poseOut + "!");
                    } else {
                        reply = poseOut.isEmpty()
                                ? ("Done! Updated " + n + " appearance items in one go!")
                                : ("Done! Updated look (" + n + " items) and pose " + poseOut + "!");
                    }
                } else {
                    reply = it ? "Non sono riuscita ad applicare le modifiche richieste al look."
                            : "I couldn't apply those appearance changes.";
                }
            }
            case SAVE_FAVORITE_OUTFIT -> {
                res = saveFavoriteOutfit(companion, parsed.target());
                if (JsonUtil.getBool(res, "ok", false)) {
                    String slot = JsonUtil.getString(res, "slot", DEFAULT_FAVORITE_SLOT);
                    reply = it ? ("Outfit salvato come preferito '" + slot + "'!")
                            : ("Saved this outfit as favorite '" + slot + "'!");
                } else {
                    reply = it ? "Non sono riuscita a salvare l'outfit preferito."
                            : "I couldn't save the favorite outfit.";
                }
            }
            case APPLY_FAVORITE_OUTFIT -> {
                res = applyFavoriteOutfit(companion, parsed.target());
                if (JsonUtil.getBool(res, "ok", false)) {
                    String slot = JsonUtil.getString(res, "slot", DEFAULT_FAVORITE_SLOT);
                    reply = it ? ("Indosso il mio outfit preferito '" + slot + "'!")
                            : ("Wearing my favorite outfit '" + slot + "'!");
                } else {
                    reply = it ? ("Non ho un outfit preferito salvato chiamato '" + parsed.target() + "'.")
                            : ("I don't have a saved favorite outfit named '" + parsed.target() + "'.");
                }
            }
            case LIST_FAVORITE_OUTFITS -> {
                res = listFavoriteOutfits(companion);
                JsonArray arr = res.has("favoriteOutfits") && res.get("favoriteOutfits").isJsonArray()
                        ? res.getAsJsonArray("favoriteOutfits")
                        : new JsonArray();
                List<String> names = new ArrayList<>();
                for (JsonElement el : arr) {
                    if (el.isJsonPrimitive()) names.add(el.getAsString());
                }
                if (names.isEmpty()) {
                    reply = it ? "Non ho ancora salvato nessun outfit preferito."
                            : "I don't have any saved favorite outfits yet.";
                } else {
                    reply = it ? ("Outfit preferiti salvati: " + String.join(", ", names) + ".")
                            : ("Saved favorite outfits: " + String.join(", ", names) + ".");
                }
            }
            case LIST_OPTIONS -> {
                String modelKey = resolveEffectiveModel(companion);
                ModelCatalog cat = FbxModelCatalogReader.loadCatalog(modelKey);
                res = FbxModelCatalogReader.buildCatalogJson(cat, companion.getFbxMenuOverrides(), readGoGoLocoState(companion));
                List<CatalogItem> sets = cat.outfitSets();
                if (!sets.isEmpty()) {
                    StringBuilder joined = new StringBuilder(sets.size() * 16);
                    for (int i = 0, n = sets.size(); i < n; i++) {
                        if (i > 0) {
                            joined.append(", ");
                        }
                        joined.append(sets.get(i).label());
                    }
                    reply = it ? ("Outfit disponibili: " + joined + ".")
                            : ("Available outfits: " + joined + ".");
                } else {
                    reply = it ? ("Ho " + cat.toggles().size() + " toggle e " + FbxModelCatalogReader.allGoGoLocoPoses().size() + " pose GoGoLoco!")
                            : ("I have " + cat.toggles().size() + " toggles and " + FbxModelCatalogReader.allGoGoLocoPoses().size() + " GoGoLoco poses!");
                }
            }
            default -> {
                return JsonUtil.err("NOT_AVATAR_ACTION", "Unsupported avatar action");
            }
        }
        res.addProperty("reply", reply);
        return res;
    }

    // -------------------------------------------------------------------------
    // Internal Parsing & Reflection Helpers
    // -------------------------------------------------------------------------

    private static boolean hasCompoundDelimiter(String text) {
        return CLAUSE_SPLIT_PATTERN.matcher(text).find() || WITH_MODIFIER_PATTERN.matcher(text).find();
    }

    private static String splitInlineModifiers(
            String clause,
            List<String> positiveMods,
            List<String> negativeMods
    ) {
        Matcher m = WITH_MODIFIER_PATTERN.matcher(clause);
        if (!m.find()) {
            return clause;
        }
        String primary = clause.substring(0, m.start()).trim();
        int prevEnd = m.end();
        String prevKw = m.group(1).toLowerCase(Locale.ROOT);
        while (m.find()) {
            String seg = cleanModifierFragment(clause.substring(prevEnd, m.start()));
            if (!seg.isEmpty()) {
                if (prevKw.equals("senza") || prevKw.equals("without")) {
                    negativeMods.add(seg);
                } else {
                    positiveMods.add(seg);
                }
            }
            prevEnd = m.end();
            prevKw = m.group(1).toLowerCase(Locale.ROOT);
        }
        String lastSeg = cleanModifierFragment(clause.substring(prevEnd));
        if (!lastSeg.isEmpty()) {
            if (prevKw.equals("senza") || prevKw.equals("without")) {
                negativeMods.add(lastSeg);
            } else {
                positiveMods.add(lastSeg);
            }
        }
        return primary;
    }

    private static String cleanModifierFragment(String raw) {
        if (raw == null) {
            return "";
        }
        String s = raw.trim();
        if (s.isEmpty()) {
            return "";
        }
        s = MODIFIER_ARTICLE_PREFIX.matcher(s).replaceFirst("").trim();
        return trimTrailingPunct(s);
    }

    private static boolean looksLikeOutfitSetPhrase(String target) {
        String low = target.toLowerCase(Locale.ROOT);
        return containsAnyPhrase(low, PHRASES_OUTFIT_SET_HINTS);
    }

    private static String stripFavoriteSlotFillers(String raw) {
        if (raw == null || raw.isBlank()) {
            return "";
        }
        String s = FAVORITE_FILLER_PREFIX.matcher(raw.trim()).replaceFirst("").trim();
        return trimSurroundingQuotes(s);
    }

    private static String detectAvatarLanguage(String lower) {
        if (containsAnyPhrase(lower, PHRASES_ITALIAN_DETECT)
                || ITALIAN_WORD_PATTERN.matcher(lower).find()) {
            return "it";
        }
        return "en";
    }

    private static String cleanAfterAny(String text, String lower, String[] prefixes) {
        for (int i = 0; i < prefixes.length; i++) {
            String p = prefixes[i];
            int idx = lower.indexOf(p);
            if (idx >= 0) {
                String tail = text.substring(idx + p.length()).trim();
                tail = CLEAN_AFTER_ARTICLE_PREFIX.matcher(tail).replaceFirst("").trim();
                tail = trimTrailingPunct(tail);
                if (!tail.isEmpty()) {
                    return tail;
                }
            }
        }
        return "";
    }

    private static String cleanExpressionTarget(String text, String lower) {
        if (lower.contains("heart") || lower.contains("cuor") || lower.contains("innamorat")) return "heart eyes";
        if (lower.contains("blep") || lower.contains("linguaccia")) return "blep";
        if (lower.contains("owo")) return "owo";
        if (lower.contains("smirk") || lower.contains("ghigno")) return "smirk";
        if (lower.contains("wink") || lower.contains("occhiolino")) return "wink";
        if (lower.contains("pout") || lower.contains("broncio")) return "pout";
        if (lower.contains("sorrid") || lower.contains("sorris") || lower.contains("smile") || lower.contains("happy") || lower.contains("felice")) return "smile";
        if (lower.contains("laugh") || RIDI_WORD_PATTERN.matcher(lower).find()) return "laugh";
        if (lower.contains("surpris") || lower.contains("sorpres")) return "surprised";
        if (lower.contains("angry") || lower.contains("arrabbiat") || lower.contains("rabbia")) return "angry";
        if (lower.contains("sad") || lower.contains("triste")) return "sad";
        return cleanAfterAny(text, lower, PHRASES_EXPRESSION_CLEAN);
    }

    private static boolean isNonAvatarObject(String target) {
        String low = target.toLowerCase(Locale.ROOT);
        return containsAnyPhrase(low, PHRASES_NON_AVATAR);
    }

    private static String trimTrailingPunct(String s) {
        int end = s.length();
        while (end > 0) {
            char c = s.charAt(end - 1);
            if (c == '?' || c == '!' || c == '.' || c == ',') {
                end--;
            } else {
                break;
            }
        }
        return end == s.length() ? s : s.substring(0, end).trim();
    }

    private static String trimSurroundingQuotes(String s) {
        int start = 0;
        int end = s.length();
        while (start < end) {
            char c = s.charAt(start);
            if (c == '\'' || c == '"' || c == '`') {
                start++;
            } else {
                break;
            }
        }
        while (end > start) {
            char c = s.charAt(end - 1);
            if (c == '\'' || c == '"' || c == '`') {
                end--;
            } else {
                break;
            }
        }
        return (start == 0 && end == s.length()) ? s : s.substring(start, end).trim();
    }

    private static Float extractSignedFloat(String text) {
        Matcher m = SIGNED_FLOAT_PATTERN.matcher(text);
        if (!m.find()) {
            return null;
        }
        try {
            float v = Float.parseFloat(m.group(1).replace(',', '.'));
            return Float.isFinite(v) ? v : null;
        } catch (NumberFormatException ignored) {
            return null;
        }
    }

    private static boolean containsAnyPhrase(String haystack, String[] needles) {
        for (int i = 0; i < needles.length; i++) {
            if (haystack.contains(needles[i])) {
                return true;
            }
        }
        return false;
    }

    private static JsonObject toFloatJson(Map<String, Float> map) {
        JsonObject o = new JsonObject();
        if (map != null) {
            for (Map.Entry<String, Float> e : map.entrySet()) {
                o.addProperty(e.getKey(), e.getValue());
            }
        }
        return o;
    }

    private static boolean detectClientDist() {
        try {
            return FMLEnvironment.getDist().isClient();
        } catch (Throwable ignored) {
            return false;
        }
    }

    private static boolean isClientDist() {
        return IS_CLIENT_DIST;
    }

    /**
     * Lazily bound typed {@link MethodHandle} cache for optional client-side {@code FbxCompanionBridge}
     * notifications — zero compile-time client or {@code dev.fbxskins.*} imports and zero repeated
     * reflective {@code Class.forName}/{@code getMethod} lookups.
     */
    private static final class ClientBridgeHandles {
        static final MethodHandle APPLY_PRESET;
        static final MethodHandle SET_MENU_BATCH;
        static final MethodHandle SET_MENU_VALUE;
        static final MethodHandle RESET_MENU;
        static final MethodHandle CLEAR_ENTITY_STATE;
        static final MethodHandle SET_GOGOLOCO;

        static {
            MethodHandle applyPreset = null;
            MethodHandle setMenuBatch = null;
            MethodHandle setMenuValue = null;
            MethodHandle resetMenu = null;
            MethodHandle clearState = null;
            MethodHandle setGoGoLoco = null;
            try {
                Class<?> cls = Class.forName(FBX_BRIDGE_CLASS);
                MethodHandles.Lookup lookup = MethodHandles.publicLookup();
                applyPreset = findStaticOrNull(lookup, cls, "applyEntityPreset",
                        MethodType.methodType(boolean.class, UUID.class, String.class, String.class));
                setMenuBatch = findStaticOrNull(lookup, cls, "setEntityMenuBatch",
                        MethodType.methodType(boolean.class, UUID.class, String.class, Map.class));
                setMenuValue = findStaticVoidAdapter(lookup, cls, "setEntityMenuValue",
                        UUID.class, String.class, String.class, float.class);
                resetMenu = findStaticVoidAdapter(lookup, cls, "resetEntityMenu",
                        UUID.class, String.class);
                clearState = findStaticOrNull(lookup, cls, "clearEntityState",
                        MethodType.methodType(void.class, UUID.class));
                setGoGoLoco = findStaticVoidAdapter(lookup, cls, "setEntityGoGoLoco",
                        UUID.class, String.class, float.class, boolean.class);
            } catch (Throwable ignored) {
            }
            APPLY_PRESET = applyPreset;
            SET_MENU_BATCH = setMenuBatch;
            SET_MENU_VALUE = setMenuValue;
            RESET_MENU = resetMenu;
            CLEAR_ENTITY_STATE = clearState;
            SET_GOGOLOCO = setGoGoLoco;
        }

        private static MethodHandle findStaticOrNull(
                MethodHandles.Lookup lookup,
                Class<?> cls,
                String name,
                MethodType type
        ) {
            try {
                return lookup.findStatic(cls, name, type);
            } catch (Throwable ignored) {
                return null;
            }
        }

        private static MethodHandle findStaticVoidAdapter(
                MethodHandles.Lookup lookup,
                Class<?> cls,
                String name,
                Class<?>... params
        ) {
            MethodType voidType = MethodType.methodType(void.class, params);
            MethodHandle boolMh = findStaticOrNull(lookup, cls, name, MethodType.methodType(boolean.class, params));
            if (boolMh != null) {
                return boolMh.asType(voidType);
            }
            return findStaticOrNull(lookup, cls, name, voidType);
        }
    }

    private static void invokeClientApplyPresetOrBatch(
            UUID entityId,
            String modelKey,
            String presetPath,
            Map<String, Float> mergedOverrides
    ) {
        try {
            MethodHandle mh = ClientBridgeHandles.APPLY_PRESET;
            if (mh != null && (boolean) mh.invokeExact(entityId, modelKey, presetPath)) {
                return;
            }
            invokeClientSetMenuBatch(entityId, modelKey, mergedOverrides);
        } catch (Throwable ignored) {
        }
    }

    private static void invokeClientSetMenuBatchOrSingle(
            UUID entityId,
            String modelKey,
            String path,
            float value,
            Map<String, Float> mergedOverrides
    ) {
        if (invokeClientSetMenuBatch(entityId, modelKey, mergedOverrides)) {
            return;
        }
        try {
            MethodHandle mh = ClientBridgeHandles.SET_MENU_VALUE;
            if (mh != null) {
                mh.invokeExact(entityId, modelKey, path, value);
            }
        } catch (Throwable ignored) {
        }
    }

    private static boolean invokeClientSetMenuBatch(UUID entityId, String modelKey, Map<String, Float> values) {
        try {
            MethodHandle mh = ClientBridgeHandles.SET_MENU_BATCH;
            return mh != null && (boolean) mh.invokeExact(entityId, modelKey, values);
        } catch (Throwable ignored) {
            return false;
        }
    }

    private static void invokeClientResetMenu(UUID entityId, String modelKey) {
        try {
            MethodHandle reset = ClientBridgeHandles.RESET_MENU;
            if (reset != null) {
                reset.invokeExact(entityId, modelKey);
                return;
            }
            MethodHandle clear = ClientBridgeHandles.CLEAR_ENTITY_STATE;
            if (clear != null) {
                clear.invokeExact(entityId);
            }
        } catch (Throwable ignored) {
        }
    }

    private static void invokeClientSetGoGoLoco(UUID entityId, String pose, float heightOffset, boolean poseLock) {
        try {
            MethodHandle mh = ClientBridgeHandles.SET_GOGOLOCO;
            if (mh != null) {
                mh.invokeExact(entityId, pose, heightOffset, poseLock);
            }
        } catch (Throwable ignored) {
        }
    }
}
