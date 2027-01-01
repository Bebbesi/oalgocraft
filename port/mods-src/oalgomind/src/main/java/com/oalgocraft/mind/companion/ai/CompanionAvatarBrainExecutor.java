package com.oalgocraft.mind.companion.ai;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.companion.ai.FbxModelCatalogReader.BatchApplyResult;
import com.oalgocraft.mind.companion.ai.FbxModelCatalogReader.CatalogItem;
import com.oalgocraft.mind.companion.ai.FbxModelCatalogReader.GoGoLocoState;
import com.oalgocraft.mind.companion.ai.FbxModelCatalogReader.ModelCatalog;
import com.oalgocraft.mind.companion.ai.FbxModelCatalogReader.PresetApplyResult;
import com.oalgocraft.mind.companion.entity.CompanionProfile;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import com.oalgocraft.mind.companion.net.CompanionNetworking;
import com.oalgocraft.mind.core.OalgoMindConfig;
import java.lang.reflect.Method;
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
    private static final Pattern SIGNED_FLOAT_PATTERN = Pattern.compile("([+-]?\\d+(?:[.,]\\d+)?)");

    public enum AvatarActionKind {
        APPLY_OUTFIT_SET,
        SET_TOGGLE,
        SET_SLIDER,
        RESET_OUTFIT,
        SET_EXPRESSION,
        SET_GOGOLOCO,
        LIST_OPTIONS,
        NONE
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

        JsonObject ctx = new JsonObject();
        ctx.addProperty("fbxModel", modelKey);
        ctx.addProperty("catalogFound", !catalog.isEmpty());
        ctx.addProperty("activeOutfitSet", catalog.detectActiveOutfitSet(overrides).orElse(""));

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
        ctx.addProperty("promptContext", FbxModelCatalogReader.buildPromptContextBlock(catalog, overrides, gogo));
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
        String catalogBlock = FbxModelCatalogReader.buildPromptContextBlock(modelKey, overrides, gogo);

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
            sb.append("CONTROLLO AUTONOMO AVATAR 3D & GOGOLOCO:\n");
            sb.append("- Puoi cambiare in autonomia il tuo Outfit Set (`mc_companion_apply_outfit_set`), singoli toggle/slider/espressioni/swap materiali (`mc_companion_set_outfit` / `mc_companion_set_outfit_batch`), resettare l'outfit (`mc_companion_reset_outfit`) e controllare GoGoLoco (`mc_companion_set_gogoloco` con `pose`, `height_offset` [-1.0..1.5], `pose_lock`, `auto_stand`).\n");
            sb.append("- Esegui subito questi tool sia quando il giocatore lo chiede in italiano o inglese (es. cambio outfit, metti/togli accessori, ali, glow, espressioni facciali, siediti, fai una posa, abbassa/alza l'altezza, blocca/sblocca la posa) sia proattivamente durante il roleplay (es. sorridi quando sei felice, siediti quando ti riposi, cambia espressione o posa in base alla scena).\n");
            sb.append("- Usa sempre i path esatti dal catalogo live qui sotto quando disponibili (oppure chiama `mc_companion_get_avatar_catalog` / `mc_companion_list_gogoloco` per ricaricarli).\n\n");
        } else {
            sb.append("You are ").append(companionName).append(" (role: ").append(role)
                    .append("), an embodied AI companion in Minecraft 26.4 (OalgoCraft). ");
            if (personality != null && !personality.isBlank()) {
                sb.append(personality).append(' ');
            }
            sb.append("Reply naturally and concisely (1-2 short sentences ideal for voice chat) and use tools to act in-world.\n\n");
            sb.append("AUTONOMOUS 3D AVATAR & GOGOLOCO CONTROL:\n");
            sb.append("- You autonomously control your 3D FBX avatar: Outfit Sets (`mc_companion_apply_outfit_set`), individual toggles/sliders/expressions/material swaps (`mc_companion_set_outfit` / `mc_companion_set_outfit_batch`), outfit reset (`mc_companion_reset_outfit`), and GoGoLoco (`mc_companion_set_gogoloco` with `pose`, `height_offset` [-1.0..1.5], `pose_lock`, `auto_stand`).\n");
            sb.append("- Call these tools immediately whenever the player asks in English or Italian (changing outfits, putting on/taking off accessories, wings, glow colors, facial expressions, sitting, striking a pose, adjusting height, locking/unlocking pose) AND proactively during roleplay (e.g., smile when pleased, sit when resting, shift expression or pose to match the moment).\n");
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
     * Activates or clears a facial expression toggle on {@code companion}.
     */
    public static JsonObject setExpression(OalgoCompanionEntity companion, String expressionQuery, boolean enable) {
        if (companion == null) {
            return JsonUtil.err("NO_COMPANION", "Companion is null");
        }
        String modelKey = resolveEffectiveModel(companion);
        ModelCatalog catalog = modelKey.isEmpty() ? ModelCatalog.empty("") : FbxModelCatalogReader.loadCatalog(modelKey);
        Optional<CatalogItem> expr = catalog.findExpression(expressionQuery);
        if (expr.isPresent()) {
            return setOutfitItem(companion, expr.get().path(), enable ? 1.0f : 0.0f);
        }
        // Fallback: search full catalog in case expression is outside Expressions/
        Optional<CatalogItem> any = catalog.findToggleOrSlider(expressionQuery);
        if (any.isPresent()) {
            return setOutfitItem(companion, any.get().path(), enable ? 1.0f : 0.0f);
        }
        return JsonUtil.err("EXPRESSION_NOT_FOUND", "No facial expression matching '" + expressionQuery + "'");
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
     * Parses a natural-language Italian or English chat/voice request targeting avatar outfits,
     * toggles/sliders, facial expressions, or GoGoLoco options. Pure Java — zero MC server needed.
     */
    public static ParsedAvatarAction parseAvatarAction(String text) {
        if (text == null || text.isBlank()) {
            return ParsedAvatarAction.none("en");
        }
        String stripped = CompanionChatRouter.stripMentions(text).trim();
        String lower = stripped.toLowerCase(Locale.ROOT);
        String lang = detectAvatarLanguage(lower);

        // 1. Reset outfit
        if (containsAnyPhrase(lower, "reset outfit", "resetta outfit", "resetta l'outfit", "ripristina outfit",
                "togli tutto", "outfit predefinito", "default outfit", "clear outfit")) {
            return new ParsedAvatarAction(AvatarActionKind.RESET_OUTFIT, "", null, null, null, null, null, null, lang);
        }

        // 2. Query available outfits / poses
        if (containsAnyPhrase(lower, "che outfit hai", "quali outfit", "lista outfit", "what outfits", "list outfits",
                "che pose hai", "quali pose", "lista pose", "what poses", "list poses", "gogoloco options")) {
            return new ParsedAvatarAction(AvatarActionKind.LIST_OPTIONS, lower, null, null, null, null, null, null, lang);
        }

        // 3. GoGoLoco poseLock / autoStand / heightOffset controls
        if (containsAnyPhrase(lower, "sblocca la posa", "sblocca posa", "unlock pose", "pose lock off", "disattiva blocco posa")) {
            return new ParsedAvatarAction(AvatarActionKind.SET_GOGOLOCO, "", null, null, null, null, false, null, lang);
        }
        if (containsAnyPhrase(lower, "blocca la posa", "blocca posa", "lock pose", "pose lock on", "attiva blocco posa", "mantieni la posa", "hold pose")) {
            return new ParsedAvatarAction(AvatarActionKind.SET_GOGOLOCO, "", null, null, null, null, true, null, lang);
        }
        if (containsAnyPhrase(lower, "auto stand off", "autostand off", "non alzarti")) {
            return new ParsedAvatarAction(AvatarActionKind.SET_GOGOLOCO, "", null, null, null, null, null, false, lang);
        }
        if (containsAnyPhrase(lower, "auto stand on", "autostand on", "alzati quando cammini")) {
            return new ParsedAvatarAction(AvatarActionKind.SET_GOGOLOCO, "", null, null, null, null, null, true, lang);
        }
        if (containsAnyPhrase(lower, "resetta altezza", "reset altezza", "altezza normale", "reset height", "default height")) {
            return new ParsedAvatarAction(AvatarActionKind.SET_GOGOLOCO, "", null, null, 0.0f, null, null, null, lang);
        }
        if (containsAnyPhrase(lower, "abbassa l'altezza", "abbassa altezza", "più bassa", "piu bassa",
                "lower height", "height down", "move lower", "float down")) {
            Float num = extractSignedFloat(lower);
            float delta = num != null ? -Math.abs(num) : -DEFAULT_HEIGHT_STEP;
            return new ParsedAvatarAction(AvatarActionKind.SET_GOGOLOCO, "", null, null, null, delta, null, null, lang);
        }
        if (containsAnyPhrase(lower, "alza l'altezza", "alza altezza", "più alta", "piu alta",
                "raise height", "height up", "move higher", "float up")) {
            Float num = extractSignedFloat(lower);
            float delta = num != null ? Math.abs(num) : DEFAULT_HEIGHT_STEP;
            return new ParsedAvatarAction(AvatarActionKind.SET_GOGOLOCO, "", null, null, null, delta, null, null, lang);
        }
        if (containsAnyPhrase(lower, "imposta altezza", "altezza a ", "set height", "height offset")) {
            Float num = extractSignedFloat(lower);
            if (num != null) {
                return new ParsedAvatarAction(AvatarActionKind.SET_GOGOLOCO, "", null, null,
                        FbxModelCatalogReader.clampHeightOffset(num), null, null, null, lang);
            }
        }

        // 4. Outfit Set switching ("cambia outfit in Punk", "metti outfit Cyber Rave", "switch outfit to ...")
        if (containsAnyPhrase(lower, "cambia outfit", "cambiami outfit", "metti l'outfit", "metti outfit",
                "indossa l'outfit", "indossa outfit", "usa l'outfit", "usa outfit",
                "change outfit", "switch outfit", "apply outfit", "wear outfit", "outfit set")) {
            String target = cleanAfterAny(stripped,
                    "cambia outfit in", "cambia outfit a", "cambia outfit",
                    "cambiami outfit in", "cambiami outfit",
                    "metti l'outfit", "metti outfit", "indossa l'outfit", "indossa outfit",
                    "usa l'outfit", "usa outfit",
                    "change outfit to", "change outfit", "switch outfit to", "switch outfit",
                    "apply outfit set", "apply outfit", "wear outfit", "outfit set");
            if (!target.isEmpty()) {
                return new ParsedAvatarAction(AvatarActionKind.APPLY_OUTFIT_SET, target, 1.0f,
                        null, null, null, null, null, lang);
            }
        }

        // 5. Explicit GoGoLoco poses ("siediti sul pavimento", "fai una posa", "sdraiati", "inginocchiati", "balla", "fluttua", "alzati")
        if (containsAnyPhrase(lower, "siediti", "sdraiati", "stenditi", "inginocchiati", "in ginocchio",
                "accovacciati", "fluttua", "levita", "balla", "danza", "medita",
                "fai una posa", "metti in posa", "togli la posa", "reset posa", "alzati", "in piedi",
                "sit on", "sit down", "sit ", "lay down", "lie down", "lay ", "kneel", "crouch",
                "float ", "hover", "meditate", "dance", "strike a pose", "do a pose", "stand up",
                "get up", "reset pose", "clear pose", "gogoloco", "afk")) {
            Optional<String> pose = FbxModelCatalogReader.resolveGoGoLocoPose(lower);
            if (pose.isPresent()) {
                return new ParsedAvatarAction(AvatarActionKind.SET_GOGOLOCO, pose.get(), null,
                        pose.get(), null, null, null, null, lang);
            }
        }

        // 6. Facial expressions ("sorridi", "arrabbiati", "fai blep", "smile", "heart eyes", "sad face", "wink")
        if (containsAnyPhrase(lower, "sorridi", "sorriso", "faccia felice", "arrabbiati", "arrabbiata",
                "faccia arrabbiata", "faccia triste", "fai blep", "linguaccia", "fai owo", "occhi a cuore",
                "cuori negli occhi", "occhiolino", "ridi", "fai il broncio", "faccia sorpresa",
                "smile", "look happy", "look angry", "angry face", "sad face", "look sad",
                "blep", "owo", "heart eyes", "smirk", "wink", "pout", "surprised face", "expression")) {
            boolean disable = containsAnyPhrase(lower, "smetti di", "togli", "stop ", "clear ", "reset ", "no ");
            String target = cleanExpressionTarget(stripped);
            return new ParsedAvatarAction(AvatarActionKind.SET_EXPRESSION, target, disable ? 0.0f : 1.0f,
                    null, null, null, null, null, lang);
        }

        // 7. Individual toggle OFF ("togli la maschera", "disattiva le ali", "rimuovi il cappello", "take off the mask", "disable wings")
        if (containsAnyPhrase(lower, "togli ", "togliti ", "rimuovi ", "leva ", "levati ", "disattiva ", "spegni ", "nascondi ",
                "take off ", "remove ", "disable ", "turn off ", "hide ", "unequip ")) {
            String target = cleanAfterAny(stripped,
                    "togliti", "togli", "rimuovi", "levati", "leva", "disattiva", "spegni", "nascondi",
                    "take off", "remove", "disable", "turn off", "hide", "unequip");
            if (!target.isEmpty() && !isNonAvatarObject(target)) {
                return new ParsedAvatarAction(AvatarActionKind.SET_TOGGLE, target, 0.0f,
                        null, null, null, null, null, lang);
            }
        }

        // 8. Individual toggle / material swap / slider ON ("metti la tuta in latex", "attiva le ali", "metti il glow blu", "enable wings", "put on ...")
        if (containsAnyPhrase(lower, "metti ", "mettiti ", "indossa ", "attiva ", "accendi ", "mostra ", "cambia colore",
                "put on ", "wear ", "enable ", "turn on ", "show ", "set glow", "set eye", "set hair", "set fang")) {
            String target = cleanAfterAny(stripped,
                    "mettiti", "metti", "indossa", "attiva", "accendi", "mostra", "cambia colore",
                    "put on", "wear", "enable", "turn on", "show", "set");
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
            case LIST_OPTIONS -> {
                String modelKey = resolveEffectiveModel(companion);
                ModelCatalog cat = FbxModelCatalogReader.loadCatalog(modelKey);
                res = FbxModelCatalogReader.buildCatalogJson(cat, companion.getFbxMenuOverrides(), readGoGoLocoState(companion));
                List<String> setNames = cat.outfitSets().stream().map(CatalogItem::label).toList();
                if (!setNames.isEmpty()) {
                    reply = it ? ("Outfit disponibili: " + String.join(", ", setNames) + ".")
                            : ("Available outfits: " + String.join(", ", setNames) + ".");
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

    private static String detectAvatarLanguage(String lower) {
        if (containsAnyPhrase(lower, "metti", "togli", "indossa", "cambia", "attiva", "disattiva",
                "siediti", "sdraiati", "inginocchiati", "alzati", "blocca", "sblocca",
                "abbassa", "alza", "altezza", "posa", "sorridi", "arrabbiat", "triste",
                "tuta", "maschera", "ali", "corna", "felpa", "gonna", "blu", "viola", "rosso",
                "quali", "che outfit", "che pose", "ripristina", "resetta")) {
            return "it";
        }
        return "en";
    }

    private static String cleanAfterAny(String text, String... prefixes) {
        String lower = text.toLowerCase(Locale.ROOT);
        for (String p : prefixes) {
            int idx = lower.indexOf(p);
            if (idx >= 0) {
                String tail = text.substring(idx + p.length()).trim();
                tail = tail.replaceFirst("^(?i)(il|lo|la|le|li|gli|l'|un|una|uno|del|della|dei|delle|the|a|an|my|your|to|in|into|a)\\s+", "").trim();
                tail = tail.replaceAll("[?!.,]+$", "").trim();
                if (!tail.isEmpty()) {
                    return tail;
                }
            }
        }
        return "";
    }

    private static String cleanExpressionTarget(String text) {
        String lower = text.toLowerCase(Locale.ROOT);
        if (lower.contains("heart") || lower.contains("cuor") || lower.contains("innamorat")) return "heart eyes";
        if (lower.contains("blep") || lower.contains("linguaccia")) return "blep";
        if (lower.contains("owo")) return "owo";
        if (lower.contains("smirk") || lower.contains("ghigno")) return "smirk";
        if (lower.contains("wink") || lower.contains("occhiolino")) return "wink";
        if (lower.contains("pout") || lower.contains("broncio")) return "pout";
        if (lower.contains("sorrid") || lower.contains("sorris") || lower.contains("smile") || lower.contains("happy") || lower.contains("felice")) return "smile";
        if (lower.contains("laugh") || lower.matches(".*\\bridi\\b.*")) return "laugh";
        if (lower.contains("surpris") || lower.contains("sorpres")) return "surprised";
        if (lower.contains("angry") || lower.contains("arrabbiat") || lower.contains("rabbia")) return "angry";
        if (lower.contains("sad") || lower.contains("triste")) return "sad";
        return cleanAfterAny(text, "expression", "espressione", "faccia", "fai", "look");
    }

    private static boolean isNonAvatarObject(String target) {
        String low = target.toLowerCase(Locale.ROOT);
        return containsAnyPhrase(low, "spada", "piccone", "ascia", "torcia", "torce", "blocco", "blocchi",
                "cassa", "fornace", "sword", "pickaxe", "axe", "torch", "block", "chest", "furnace");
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

    private static boolean containsAnyPhrase(String haystack, String... needles) {
        for (String n : needles) {
            if (haystack.contains(n)) {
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

    private static boolean isClientDist() {
        try {
            return FMLEnvironment.getDist().isClient();
        } catch (Throwable ignored) {
            return false;
        }
    }

    private static void invokeClientApplyPresetOrBatch(
            UUID entityId,
            String modelKey,
            String presetPath,
            Map<String, Float> mergedOverrides
    ) {
        try {
            Class<?> cls = Class.forName(FBX_BRIDGE_CLASS);
            try {
                Method m = cls.getMethod("applyEntityPreset", UUID.class, String.class, String.class);
                Object res = m.invoke(null, entityId, modelKey, presetPath);
                if (Boolean.TRUE.equals(res)) {
                    return;
                }
            } catch (NoSuchMethodException ignored) {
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
            Class<?> cls = Class.forName(FBX_BRIDGE_CLASS);
            Method m = cls.getMethod("setEntityMenuValue", UUID.class, String.class, String.class, float.class);
            m.invoke(null, entityId, modelKey, path, value);
        } catch (Throwable ignored) {
        }
    }

    private static boolean invokeClientSetMenuBatch(UUID entityId, String modelKey, Map<String, Float> values) {
        try {
            Class<?> cls = Class.forName(FBX_BRIDGE_CLASS);
            Method m = cls.getMethod("setEntityMenuBatch", UUID.class, String.class, Map.class);
            return Boolean.TRUE.equals(m.invoke(null, entityId, modelKey, values));
        } catch (Throwable ignored) {
            return false;
        }
    }

    private static void invokeClientResetMenu(UUID entityId, String modelKey) {
        try {
            Class<?> cls = Class.forName(FBX_BRIDGE_CLASS);
            try {
                Method m = cls.getMethod("resetEntityMenu", UUID.class, String.class);
                m.invoke(null, entityId, modelKey);
                return;
            } catch (NoSuchMethodException ignored) {
            }
            Method clear = cls.getMethod("clearEntityState", UUID.class);
            clear.invoke(null, entityId);
        } catch (Throwable ignored) {
        }
    }

    private static void invokeClientSetGoGoLoco(UUID entityId, String pose, float heightOffset, boolean poseLock) {
        try {
            Class<?> cls = Class.forName(FBX_BRIDGE_CLASS);
            Method m = cls.getMethod("setEntityGoGoLoco", UUID.class, String.class, float.class, boolean.class);
            m.invoke(null, entityId, pose, heightOffset, poseLock);
        } catch (Throwable ignored) {
        }
    }
}
