package com.oalgocraft.mind.companion.client;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNotSame;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonObject;
import com.mojang.brigadier.CommandDispatcher;
import com.mojang.brigadier.builder.LiteralArgumentBuilder;
import com.mojang.brigadier.suggestion.Suggestion;
import com.mojang.brigadier.suggestion.Suggestions;
import com.mojang.brigadier.suggestion.SuggestionsBuilder;
import com.mojang.brigadier.tree.ArgumentCommandNode;
import com.mojang.brigadier.tree.CommandNode;
import com.oalgocraft.mind.companion.ai.CompanionAnimationController;
import com.oalgocraft.mind.companion.client.CompanionClientBridge.CompanionRosterEntry;
import com.oalgocraft.mind.companion.client.CompanionClientBridge.VoiceStatus;
import com.oalgocraft.mind.companion.client.CompanionHubScreen.AnimationBrowserModel;
import com.oalgocraft.mind.companion.client.CompanionHubScreen.AnimationSearchIndex;
import com.oalgocraft.mind.companion.client.CompanionHudOverlay.CardLayout;
import com.oalgocraft.mind.companion.client.CompanionHudOverlay.HudRenderCache;
import com.oalgocraft.mind.companion.client.CompanionKeybinds.PttEdge;
import com.oalgocraft.mind.companion.command.CompanionCommands;
import com.oalgocraft.mind.companion.command.CompanionCommands.PreSortedSuggestionIndex;
import java.io.InputStream;
import java.lang.management.ManagementFactory;
import java.lang.reflect.Method;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Optional;
import java.util.Set;
import java.util.function.Consumer;
import java.util.function.ToIntFunction;
import net.minecraft.commands.CommandSourceStack;
import net.minecraft.commands.SuggestionBox;
import net.minecraft.commands.arguments.SerializableArgument;
import net.minecraft.commands.suggestions.AskServer;
import net.minecraft.commands.suggestions.CustomSuggestion;
import net.minecraft.commands.suggestions.SerializableCustomSuggestion;
import net.minecraft.commands.suggestions.SuggestLiteralString;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

/**
 * Pure-Java &amp; MC 26.4 unit tests for Wave 16 Track 7 (UI/Commands optimization &amp; polish):
 * <ul>
 *   <li>Pre-sorted zero-allocation tab-completion across all 192 animation clips &amp; commands</li>
 *   <li>MC 26.4 {@code SuggestionBox.fromFullTree} + {@code CustomSuggestion} + {@code SerializableArgument} compliance</li>
 *   <li>Zero-lag {@link CompanionHubScreen} 192-clip animation search &amp; category filter (0 B/keystroke)</li>
 *   <li>Crisp non-overlapping {@link CompanionHudOverlay} layout &amp; strict {@code 0 B/frame} steady-state render</li>
 *   <li>{@link CompanionClientBridge} cached skin textures, identity-preserving sync, and animation actions</li>
 *   <li>{@link CompanionKeybinds} conflict-free defaults &amp; PTT screen-open safety</li>
 *   <li>Zero {@code dev.fbxskins.*} imports across all 5 files &amp; zero client imports in {@link CompanionCommands}</li>
 * </ul>
 */
class CompanionCommandsHubUiOptTest {

    private static final com.sun.management.ThreadMXBean SUN_THREAD_BEAN = resolveSunThreadBean();

    private static com.sun.management.ThreadMXBean resolveSunThreadBean() {
        var bean = ManagementFactory.getThreadMXBean();
        if (bean instanceof com.sun.management.ThreadMXBean sunBean && sunBean.isThreadAllocatedMemorySupported()) {
            sunBean.setThreadAllocatedMemoryEnabled(true);
            return sunBean;
        }
        return null;
    }

    private static long currentThreadAllocatedBytes() {
        return SUN_THREAD_BEAN != null ? SUN_THREAD_BEAN.getCurrentThreadAllocatedBytes() : -1L;
    }

    @BeforeEach
    void setUp() {
        CompanionClientBridge.clearHooks();
        CompanionClientBridge.reset();
        CompanionHudOverlay.resetCache();
        CompanionKeybinds.resetState();
    }

    @AfterEach
    void tearDown() {
        CompanionClientBridge.clearHooks();
        CompanionClientBridge.reset();
        CompanionHudOverlay.resetCache();
        CompanionKeybinds.resetState();
    }

    // -------------------------------------------------------------------------
    // 1. CompanionCommands Pre-Sorted Tab-Completion & MC 26.4 Tree Safety
    // -------------------------------------------------------------------------

    @Test
    void preSortedAnimationSuggestionsCoverAll192ClipsAndSubtokensWithZeroAllocations() {
        PreSortedSuggestionIndex clips = CompanionCommands.ANIMATION_CLIPS_INDEX;
        assertEquals(192, clips.size(), "Must index all 192 canonical animation clips");
        assertEquals(CompanionAnimationController.allAnimations().keySet(), Set.copyOf(clips.asList()));

        // Strictly sorted ascending with zero duplicates
        for (int i = 1; i < clips.size(); i++) {
            assertTrue(clips.get(i - 1).compareToIgnoreCase(clips.get(i)) < 0,
                    "Index must be strictly sorted at " + i + ": " + clips.get(i - 1) + " vs " + clips.get(i));
        }

        // Prefix range lookup: all 60 dance clips
        long danceRange = clips.findPrefixRange("dance_");
        assertEquals(60, PreSortedSuggestionIndex.rangeCount(danceRange));
        for (int i = PreSortedSuggestionIndex.rangeStart(danceRange);
             i < PreSortedSuggestionIndex.rangeEnd(danceRange); i++) {
            assertTrue(clips.get(i).startsWith("dance_"));
        }

        // Case-insensitive + edge whitespace trimmed
        long danceUpper = clips.findPrefixRange("  DANCE_  ");
        assertEquals(danceRange, danceUpper);

        // Word-segment completion (e.g. "caramel" -> "dance_caramelldansen", "warm" -> "hug_warm")
        List<String> caramelMatches = new ArrayList<>();
        clips.forEachMatch("caramel", caramelMatches::add);
        assertTrue(caramelMatches.contains("dance_caramelldansen"));

        List<String> warmMatches = new ArrayList<>();
        clips.forEachMatch("warm", warmMatches::add);
        assertTrue(warmMatches.contains("hug_warm"));
        assertEquals(warmMatches.size(), new HashSet<>(warmMatches).size(), "No duplicate suggestions allowed");

        // Direct prefix matches emitted before subtoken matches
        List<String> hugMatches = new ArrayList<>();
        clips.forEachMatch("hug", hugMatches::add);
        assertFalse(hugMatches.isEmpty());
        assertTrue(hugMatches.get(0).startsWith("hug"));

        // Brigadier SuggestionsBuilder integration
        Suggestions full = clips.suggestInto(new SuggestionsBuilder("/mind anim Azy ", 15)).join();
        assertEquals(192, full.getList().size());

        Suggestions filtered = clips.suggestInto(new SuggestionsBuilder("/mind anim Azy dance_", 15)).join();
        assertEquals(60, filtered.getList().size());

        Suggestions subtoken = clips.suggestInto(new SuggestionsBuilder("/mind anim Azy caramel", 15)).join();
        assertTrue(subtoken.getList().stream().map(Suggestion::getText).anyMatch("dance_caramelldansen"::equals));

        // Strict 0 B/keystroke allocation proof on hot lookup + emitter
        String[] queries = {"d", "da", "dan", "dance_", "hug_", "caress", "caramel", "sword", "combat_", "zz_none"};
        int[] sinkCounter = {0};
        Consumer<String> sink = s -> sinkCounter[0] += s.length();

        for (int w = 0; w < 15_000; w++) {
            String q = queries[w % queries.length];
            clips.findPrefixRange(q);
            clips.forEachMatch(q, sink);
        }
        sinkCounter[0] = 0;
        currentThreadAllocatedBytes();
        long before = currentThreadAllocatedBytes();
        for (int i = 0; i < 30_000; i++) {
            String q = queries[i % queries.length];
            long r = clips.findPrefixRange(q);
            sinkCounter[0] += PreSortedSuggestionIndex.rangeCount(r);
            sinkCounter[0] += clips.forEachMatch(q, sink);
        }
        long after = currentThreadAllocatedBytes();
        assertTrue(sinkCounter[0] > 0);
        if (before >= 0L && after >= 0L) {
            assertEquals(0L, after - before,
                    "PreSortedSuggestionIndex lookup & emission must allocate 0 bytes per keystroke");
        }
    }

    @Test
    void allPreSortedCommandIndicesAreSortedAndAnimArgParserValidatesCleanly() {
        PreSortedSuggestionIndex[] allIndices = {
                CompanionCommands.ROOT_SUBCOMMANDS_INDEX,
                CompanionCommands.ANIMATION_CLIPS_INDEX,
                CompanionCommands.ANIMATION_CATEGORIES_INDEX,
                CompanionCommands.DANCE_STYLES_INDEX,
                CompanionCommands.HUG_STYLES_INDEX,
                CompanionCommands.CARESS_STYLES_INDEX,
                CompanionCommands.PRESETS_INDEX,
                CompanionCommands.AI_MODES_INDEX,
                CompanionCommands.POSES_INDEX,
                CompanionCommands.GOGOLOCO_POSES_INDEX,
                CompanionCommands.BOOL_INDEX,
                CompanionCommands.LOCK_INDEX,
                CompanionCommands.AUTOEMOTE_STATE_INDEX,
                CompanionCommands.AUTOEMOTE_IDLE_INDEX,
                CompanionCommands.FAVOUTFIT_ACTION_INDEX,
                CompanionCommands.EMOTE_COMMON_INDEX,
                CompanionCommands.VOICE_EMOTION_INDEX,
                CompanionCommands.VOICE_LANG_INDEX,
                CompanionCommands.VOICE_STYLE_INDEX,
                CompanionCommands.VOICE_SPEED_INDEX,
                CompanionCommands.VOICE_PITCH_INDEX,
                CompanionCommands.VOICE_VOLUME_INDEX,
                CompanionCommands.HEIGHT_INDEX,
                CompanionCommands.ANIM_SPEED_INDEX
        };
        for (PreSortedSuggestionIndex idx : allIndices) {
            assertTrue(idx.size() > 0, "Suggestion index must not be empty");
            for (int i = 1; i < idx.size(); i++) {
                assertTrue(idx.get(i - 1).compareToIgnoreCase(idx.get(i)) <= 0,
                        "Index out of order: " + idx.get(i - 1) + " > " + idx.get(i));
            }
        }

        // Pure-Java /mind anim parser
        var stop = CompanionCommands.parseAnimCommandArgs("stop", null, null).orElseThrow();
        assertTrue(stop.stop());

        var auto = CompanionCommands.parseAnimCommandArgs("auto", null, null).orElseThrow();
        assertTrue(auto.stop());

        var play = CompanionCommands.parseAnimCommandArgs("dance_caramelldansen", "1.5", "true").orElseThrow();
        assertFalse(play.stop());
        assertEquals("dance_caramelldansen", play.clip());
        assertEquals(1.5f, play.speed(), 1e-5f);
        assertEquals(Boolean.TRUE, play.loop());

        var clamped = CompanionCommands.parseAnimCommandArgs("hug_warm", "99.0", "keep").orElseThrow();
        assertEquals(CompanionAnimationController.MAX_SPEED, clamped.speed(), 1e-5f);
        assertEquals(null, clamped.loop());

        assertTrue(CompanionCommands.parseAnimCommandArgs("   ", null, null).isEmpty());
        assertTrue(CompanionCommands.parseAnimCommandArgs("hug_warm", "abc", null).isEmpty());
        assertTrue(CompanionCommands.parseAnimCommandArgs("hug_warm", "1.0", "maybe").isEmpty());
    }

    @SuppressWarnings("unchecked")
    @Test
    void commandTreePassesMc264SuggestionBoxAndEverySuggestionProviderIsNativeCustomSuggestion() throws Exception {
        Method buildRoot = CompanionCommands.class.getDeclaredMethod("buildRoot", String.class);
        buildRoot.setAccessible(true);
        LiteralArgumentBuilder<CommandSourceStack> mindRoot =
                (LiteralArgumentBuilder<CommandSourceStack>) buildRoot.invoke(null, "mind");
        LiteralArgumentBuilder<CommandSourceStack> aiRoot =
                (LiteralArgumentBuilder<CommandSourceStack>) buildRoot.invoke(null, "ai");

        CommandDispatcher<CommandSourceStack> dispatcher = new CommandDispatcher<>();
        dispatcher.register(mindRoot);
        dispatcher.register(aiRoot);

        // Verify new animation subtrees exist on both /mind and /ai
        for (String root : List.of("mind", "ai")) {
            CommandNode<CommandSourceStack> rootNode = dispatcher.getRoot().getChild(root);
            assertNotNull(rootNode);
            CommandNode<CommandSourceStack> anim = rootNode.getChild("anim");
            assertNotNull(anim, "Missing /" + root + " anim");
            assertNotNull(anim.getChild("list"), "Missing /" + root + " anim list");
            assertNotNull(anim.getChild("name"), "Missing /" + root + " anim <name>");
            assertNotNull(anim.getChild("name").getChild("stop"), "Missing /" + root + " anim <name> stop");
            assertNotNull(anim.getChild("name").getChild("clip"), "Missing /" + root + " anim <name> <clip>");
            assertNotNull(rootNode.getChild("dance"), "Missing /" + root + " dance");
            assertNotNull(rootNode.getChild("hug"), "Missing /" + root + " hug");
            assertNotNull(rootNode.getChild("caress"), "Missing /" + root + " caress");
        }

        // Verify EVERY ArgumentCommandNode has valid MC 26.4 SerializableArgument and native CustomSuggestion
        int[] counts = new int[2]; // [argNodes, customSuggestionNodes]
        verifyTreeNodesRecursive(dispatcher.getRoot(), counts);
        assertTrue(counts[0] >= 80, "Expected >= 80 argument nodes across /mind + /ai, got " + counts[0]);
        assertTrue(counts[1] >= 60, "Expected >= 60 tab-completed argument nodes, got " + counts[1]);

        // Must pass MC 26.4 SuggestionBox.fromFullTree without any mixin!
        SuggestionBox box = SuggestionBox.fromFullTree(dispatcher);
        assertNotNull(box);
    }

    private static void verifyTreeNodesRecursive(CommandNode<CommandSourceStack> node, int[] counts) {
        if (node instanceof ArgumentCommandNode<CommandSourceStack, ?> arg) {
            counts[0]++;
            assertNotNull(SerializableArgument.castOrThrow(arg.getType()));
            if (arg.getCustomSuggestions() != null) {
                counts[1]++;
                CustomSuggestion custom = CustomSuggestion.unwrapOrThrow(arg.getCustomSuggestions());
                SerializableCustomSuggestion ser = custom.serializable();
                assertTrue(ser instanceof SuggestLiteralString || ser instanceof AskServer,
                        "Serializable suggestion must use built-in MC 26.4 codec, got: " + ser);
            }
        }
        for (CommandNode<CommandSourceStack> child : node.getChildren()) {
            verifyTreeNodesRecursive(child, counts);
        }
    }

    // -------------------------------------------------------------------------
    // 2. CompanionHubScreen Fast Search & Category Filter Over 192 Animations
    // -------------------------------------------------------------------------

    @Test
    void hubAnimationBrowserSearchesAll192ClipsAndCategoriesWithZeroPerKeystrokeAllocations() {
        AnimationSearchIndex index = CompanionHubScreen.ANIM_INDEX;
        assertEquals(192, index.totalCount());
        assertTrue(index.tabCount() >= 16);

        AnimationBrowserModel model = new AnimationBrowserModel(index);
        assertEquals(192, model.filteredCount());

        // Exact ID ranked #1
        model.setQuery("hug_warm");
        assertTrue(model.filteredCount() >= 1);
        assertEquals("hug_warm", model.entryAt(0).id);

        // Word-segment search
        model.setQuery("caramel");
        assertTrue(model.filteredCount() >= 1);
        assertEquals("dance_caramelldansen", model.entryAt(0).id);

        // Bilingual Italian alias search
        model.setQuery("abbraccio");
        assertTrue(model.filteredCount() >= 1);
        assertTrue(model.entryAt(0).category.equals("affection"));

        // Category filter: Dance = 60 clips
        model.setQuery("");
        model.setCategoryByKey("dance");
        assertEquals(60, model.filteredCount());
        for (int i = 0; i < model.filteredCount(); i++) {
            assertTrue(model.entryAt(i).category.startsWith("dance_"));
        }

        // Combined category + search filter
        model.setQuery("waltz");
        assertTrue(model.filteredCount() >= 1);
        for (int i = 0; i < model.filteredCount(); i++) {
            assertTrue(model.entryAt(i).category.startsWith("dance_"));
        }

        // Category cycling & scroll bounds clamping
        model.setFilter(0, "");
        model.cycleCategory(-1);
        assertEquals(index.tabCount() - 1, model.activeCategoryIndex());
        model.cycleCategory(1);
        assertEquals(0, model.activeCategoryIndex());
        model.scrollBy(500, 8);
        assertEquals(192 - 8, model.scrollOffset());
        model.scrollBy(-999, 8);
        assertEquals(0, model.scrollOffset());

        // O(log N) binary-search truncation
        ToIntFunction<String> mono = s -> s.length() * 6;
        assertEquals("Hello", CompanionHubScreen.truncateWithMeasurer("Hello", 30, mono));
        assertEquals("He...", CompanionHubScreen.truncateWithMeasurer("HelloWorld", 30, mono));
        assertEquals("...", CompanionHubScreen.truncateWithMeasurer("HelloWorld", 12, mono));

        // Strict 0 B/keystroke allocation proof on AnimationBrowserModel.setFilter
        String[] queries = {"", "h", "hu", "hug", "dance", "waltz", "sword slash", "abbraccio", "caramel", "zzz"};
        int danceTab = index.findTabIndex("dance");
        for (int w = 0; w < 10_000; w++) {
            model.setFilter((w & 1) == 0 ? 0 : danceTab, queries[w % queries.length]);
        }
        currentThreadAllocatedBytes();
        long before = currentThreadAllocatedBytes();
        int totalFound = 0;
        for (int i = 0; i < 20_000; i++) {
            model.setFilter((i & 1) == 0 ? 0 : danceTab, queries[i % queries.length]);
            totalFound += model.filteredCount();
        }
        long after = currentThreadAllocatedBytes();
        assertTrue(totalFound > 0);
        if (before >= 0L && after >= 0L) {
            assertEquals(0L, after - before,
                    "CompanionHubScreen AnimationBrowserModel.setFilter must allocate 0 bytes per keystroke");
        }
    }

    // -------------------------------------------------------------------------
    // 3. CompanionHudOverlay Crisp Non-Overlapping Layout & 0 B/Frame Steady-State
    // -------------------------------------------------------------------------

    @Test
    void hudOverlayEnforcesNonOverlappingGeometryAndZeroBytesPerSteadyStateFrame() {
        // Canonical pre-cached label identity checks
        assertSame(CompanionHudOverlay.formatHpLabel(200.0f), CompanionHudOverlay.formatHpLabel(200.0f));
        assertEquals("200 HP", CompanionHudOverlay.formatHpLabel(200.0f));
        assertSame(CompanionHudOverlay.formatFoodLabel(18), CompanionHudOverlay.formatFoodLabel(18));
        assertEquals("18/20", CompanionHudOverlay.formatFoodLabel(18));
        assertSame(CompanionHudOverlay.formatDistLabel(12.2), CompanionHudOverlay.formatDistLabel(11.8));
        assertEquals("12m", CompanionHudOverlay.formatDistLabel(12.2));
        assertSame(CompanionHudOverlay.formatMoreLabel(2), CompanionHudOverlay.formatMoreLabel(2));
        assertEquals("+2 more", CompanionHudOverlay.formatMoreLabel(2));
        assertSame(CompanionHudOverlay.formatRolePrefix("assistant"), CompanionHudOverlay.formatRolePrefix("ASSISTANT"));

        List<CompanionRosterEntry> roster = List.of(
                makeEntry("1", "SuperLongCompanionNameThatMustNotOverlapBadge", "assistant", "kaira",
                        200.0f, 200.0f, 20, 4.0, true, false, "Building your Create factory right now!"),
                makeEntry("2", "Engineer", "engineer", "engineer",
                        65.0f, 200.0f, 14, 15.0, false, true, ""),
                makeEntry("3", "Sentinel", "guard", "sentinel",
                        190.0f, 200.0f, 20, 22.0, false, false, "Area secure"),
                makeEntry("4", "Builder", "builder", "builder",
                        180.0f, 200.0f, 19, 8.0, false, false, ""),
                makeEntry("5", "Scout", "scout", "scout",
                        150.0f, 200.0f, 16, 42.0, false, false, "")
        );
        VoiceStatus voice = new VoiceStatus(true, true, false, true, "Azy", "");
        ToIntFunction<String> mono = s -> s.length() * 6;
        Object fontIdentity = new Object();
        HudRenderCache cache = new HudRenderCache();

        // First frame -> cache miss computes layout
        assertTrue(CompanionHudOverlay.updateLayoutCache(
                cache, roster, voice, false, false, fontIdentity, 960, 540, 10_000L, mono));
        assertEquals(4, cache.visibleCount);
        assertEquals(1, cache.moreCount);
        assertEquals("+1 more", cache.moreText);

        // Verify strict non-overlapping invariants on every visible card
        for (int i = 0; i < cache.visibleCount; i++) {
            CardLayout c = cache.cards[i];
            int titleRightEdge = CompanionHudOverlay.MARGIN_X + 7 + mono.applyAsInt(c.titleTruncated);
            if (c.hasRightMeta) {
                assertTrue(titleRightEdge + 6 <= c.rightX,
                        "Title overlaps right meta badge on card " + i + ": titleEnd=" + titleRightEdge + " rightX=" + c.rightX);
            }
            assertTrue(c.hpBarX + c.hpBarW + CompanionHudOverlay.BAR_GAP <= c.foodBarX,
                    "HP bar overlaps Food bar on card " + i);
            assertTrue(c.foodBarX + c.foodBarW <= CompanionHudOverlay.MARGIN_X + cache.cardWidth - 7,
                    "Food bar overflows card width on card " + i);
            assertTrue(c.barY >= c.y + 24, "Vitals bar overlaps role/task line on card " + i);
            if (c.hasMsg) {
                assertTrue(c.msgY >= c.barY + CompanionHudOverlay.BAR_HEIGHT + 3,
                        "Message line overlaps vitals bar on card " + i);
                assertTrue(c.msgY + 9 <= c.y + c.height, "Message line overflows card height on card " + i);
            }
            if (i + 1 < cache.visibleCount) {
                assertEquals(c.y + c.height + CompanionHudOverlay.CARD_GAP, cache.cards[i + 1].y,
                        "Adjacent cards must be separated by exact CARD_GAP");
            }
        }

        // Small screen height clamps visible cards safely above hotbar
        assertTrue(CompanionHudOverlay.updateLayoutCache(
                cache, roster, voice, false, false, fontIdentity, 960, 160, 10_000L, mono));
        assertTrue(cache.visibleCount < 4, "Small window height should clamp visible cards above hotbar");
        assertEquals(roster.size() - cache.visibleCount, cache.moreCount);

        // Narrow window with POV badge enabled shrinks cardWidth to prevent top-right overlap
        assertTrue(CompanionHudOverlay.updateLayoutCache(
                cache, roster, voice, false, true, fontIdentity, 320, 540, 10_000L, mono));
        assertTrue(cache.cardWidth < CompanionHudOverlay.CARD_WIDTH);
        assertTrue(CompanionHudOverlay.MARGIN_X + cache.cardWidth <= 320 - CompanionHudOverlay.POV_BADGE_RESERVED_WIDTH);

        // Restore standard viewport and prove 0 B/frame steady-state across 50,000 frames INCLUDING speaking animation!
        assertTrue(CompanionHudOverlay.updateLayoutCache(
                cache, roster, voice, false, false, fontIdentity, 960, 540, 20_000L, mono));
        for (int w = 0; w < 15_000; w++) {
            CompanionHudOverlay.updateLayoutCache(
                    cache, roster, voice, false, false, fontIdentity, 960, 540, 20_000L + w * 20L, mono);
        }
        currentThreadAllocatedBytes();
        long before = currentThreadAllocatedBytes();
        int misses = 0;
        for (int i = 0; i < 50_000; i++) {
            if (CompanionHudOverlay.updateLayoutCache(
                    cache, roster, voice, false, false, fontIdentity, 960, 540, 500_000L + i * 20L, mono)) {
                misses++;
            }
        }
        long after = currentThreadAllocatedBytes();
        assertEquals(0, misses, "Steady-state HUD render must have 0 cache misses");
        if (before >= 0L && after >= 0L) {
            assertEquals(0L, after - before,
                    "Steady-state CompanionHudOverlay render (including speaking animation) must allocate 0 B/frame");
        }
    }

    // -------------------------------------------------------------------------
    // 4. CompanionClientBridge & CompanionKeybinds Polish
    // -------------------------------------------------------------------------

    @Test
    void clientBridgeCachesSkinTexturesDeduplicatesRosterSyncAndEmitsAnimationActions() {
        // Cached skin textures return identical Identifier instances (0 B/call)
        for (String id : CompanionClientBridge.PRESET_IDS) {
            assertSame(CompanionClientBridge.skinTexture(id), CompanionClientBridge.skinTexture(id));
        }

        // Identity-preserving roster & voice updates keep HUD cache hot across unchanged syncs
        List<CompanionRosterEntry> initial = List.of(
                makeEntry("u1", "Azy", "assistant", "kaira", 200f, 200f, 20, 3.0, false, false, "")
        );
        CompanionClientBridge.updateRoster(initial);
        List<CompanionRosterEntry> ref1 = CompanionClientBridge.getRoster();

        CompanionClientBridge.updateRoster(List.of(
                makeEntry("u1", "Azy", "assistant", "kaira", 200f, 200f, 20, 3.0, false, false, "")
        ));
        assertSame(ref1, CompanionClientBridge.getRoster(),
                "Equal roster sync must preserve list reference for 0-GC HUD cache hits");

        CompanionClientBridge.updateRoster(List.of(
                makeEntry("u1", "Azy", "assistant", "kaira", 190f, 200f, 20, 3.0, false, false, "")
        ));
        assertNotSame(ref1, CompanionClientBridge.getRoster());

        VoiceStatus vs1 = new VoiceStatus(true, true, false, false, "", "");
        CompanionClientBridge.setVoiceStatus(vs1);
        VoiceStatus vRef = CompanionClientBridge.getVoiceStatus();
        CompanionClientBridge.setVoiceStatus(new VoiceStatus(true, true, false, false, "", ""));
        assertSame(vRef, CompanionClientBridge.getVoiceStatus());

        // Large roster O(1) lookup by name & UUID
        List<CompanionRosterEntry> bigRoster = new ArrayList<>();
        for (int i = 0; i < 8; i++) {
            bigRoster.add(makeEntry("uuid-" + i, "Comp" + i, "assistant", "kaira", 200f, 200f, 20, i, false, false, ""));
        }
        CompanionClientBridge.updateRoster(bigRoster);
        assertEquals(Optional.of("Comp6"), CompanionClientBridge.findByNameOrUuid("comp6").map(CompanionRosterEntry::name));
        assertEquals(Optional.of("Comp3"), CompanionClientBridge.findByNameOrUuid("UUID-3").map(CompanionRosterEntry::name));

        // Animation action senders
        List<JsonObject> sent = new ArrayList<>();
        CompanionClientBridge.setHooks(new CompanionClientBridge.CompanionClientHooks() {
            @Override
            public void sendAction(JsonObject action) {
                sent.add(action);
            }

            @Override
            public void publishLocalEvent(String topic, JsonObject payload) {
            }
        });

        CompanionClientBridge.sendPlayAnimation("Azy", "dance_caramelldansen", 1.25f, true);
        CompanionClientBridge.sendStopAnimation("Azy");
        CompanionClientBridge.sendDance("Azy", "cute");
        CompanionClientBridge.sendHug("Azy", "hug_warm");
        CompanionClientBridge.sendCaress("Azy", "caress_cheek");

        assertEquals(5, sent.size());
        assertEquals("companion.play_animation", sent.get(0).get("action").getAsString());
        assertEquals("dance_caramelldansen", sent.get(0).get("animation").getAsString());
        assertEquals(1.25f, sent.get(0).get("speed").getAsFloat(), 1e-5f);
        assertTrue(sent.get(0).get("loop").getAsBoolean());
        assertEquals("auto", sent.get(1).get("animation").getAsString());
        assertEquals("companion.dance", sent.get(2).get("action").getAsString());
        assertEquals("cute", sent.get(2).get("style").getAsString());
        assertEquals("companion.hug", sent.get(3).get("action").getAsString());
        assertEquals("companion.caress", sent.get(4).get("action").getAsString());
    }

    @Test
    void keybindsAvoidReservedModpackKeysAndHandleScreenOpenPttSafety() {
        assertFalse(CompanionKeybinds.isReservedModpackKey(CompanionKeybinds.DEFAULT_HUB_KEY));
        assertFalse(CompanionKeybinds.isReservedModpackKey(CompanionKeybinds.DEFAULT_PTT_KEY));

        assertEquals(PttEdge.NONE, CompanionKeybinds.evaluatePttTransition(false, true, false, false));
        assertEquals(PttEdge.START, CompanionKeybinds.evaluatePttTransition(false, true, false, true));
        assertEquals(PttEdge.NONE, CompanionKeybinds.evaluatePttTransition(true, true, false, true));
        // Opening a screen cleanly stops active PTT and blocks starting new PTT
        assertEquals(PttEdge.STOP, CompanionKeybinds.evaluatePttTransition(true, true, true, true));
        assertEquals(PttEdge.NONE, CompanionKeybinds.evaluatePttTransition(false, true, true, true));
        // Leaving world cleanly stops active PTT
        assertEquals(PttEdge.STOP, CompanionKeybinds.evaluatePttTransition(true, false, false, true));
    }

    // -------------------------------------------------------------------------
    // 5. Strict Import & Bytecode Isolation Audit
    // -------------------------------------------------------------------------

    @Test
    void zeroFbxSkinsImportsAndZeroClientImportsInCompanionCommands() throws Exception {
        Class<?>[] targets = {
                CompanionCommands.class,
                CompanionHubScreen.class,
                CompanionHudOverlay.class,
                CompanionKeybinds.class,
                CompanionClientBridge.class
        };
        for (Class<?> cls : targets) {
            String res = cls.getName().replace('.', '/') + ".class";
            try (InputStream in = cls.getClassLoader().getResourceAsStream(res)) {
                assertNotNull(in, "Missing class bytecode: " + res);
                String raw = new String(in.readAllBytes(), StandardCharsets.ISO_8859_1);
                assertFalse(raw.contains("dev/fbxskins"), "dev/fbxskins leaked into " + cls.getName());
                assertFalse(raw.contains("dev.fbxskins"), "dev.fbxskins leaked into " + cls.getName());
                if (cls == CompanionCommands.class) {
                    assertFalse(raw.contains("net/minecraft/client/"),
                            "Client class leaked into server-safe CompanionCommands");
                    assertFalse(raw.contains("com/oalgocraft/mind/companion/client/"),
                            "Companion client class leaked into server-safe CompanionCommands");
                    assertFalse(raw.contains("com/mojang/blaze3d/"),
                            "Blaze3D client class leaked into server-safe CompanionCommands");
                }
            }
        }

        Path cmdSrc = Path.of("src", "main", "java", "com", "oalgocraft", "mind",
                "companion", "command", "CompanionCommands.java");
        if (Files.isRegularFile(cmdSrc)) {
            String src = Files.readString(cmdSrc, StandardCharsets.UTF_8);
            assertFalse(src.contains("dev.fbxskins"));
            assertFalse(src.contains("net.minecraft.client"));
            assertFalse(src.contains("com.oalgocraft.mind.companion.client"));
            assertFalse(src.contains(".requires("));
        }
    }

    private static CompanionRosterEntry makeEntry(
            String uuid,
            String name,
            String role,
            String skinId,
            float health,
            float maxHealth,
            int food,
            double distance,
            boolean speaking,
            boolean voiceHearing,
            String lastMessage
    ) {
        return new CompanionRosterEntry(
                uuid, name, role, skinId, true, "hybrid",
                "idle", "Following owner", health, maxHealth, food, distance,
                0.0, 64.0, 0.0, 0.0f, 0.0f, "minecraft:overworld",
                speaking, voiceHearing, lastMessage, "Owner"
        );
    }
}
