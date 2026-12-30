package com.oalgocraft.core.jei;

import com.oalgocraft.core.rules.RulesManager;
import com.oalgocraft.core.sync.ClientState;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.atomic.AtomicInteger;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

final class AgeJeiPluginLogoutTest {
    private static final String MINIMAL_RULES_JSON = """
            {
              "max_age": 16,
              "default_age": 1,
              "fallback_age": 1,
              "exempt_creative": true,
              "ages": { "1": { "name": "Age of Stone" } },
              "items": []
            }
            """;

    private final AtomicInteger listenerCalls = new AtomicInteger();
    private final Runnable listener = listenerCalls::incrementAndGet;

    @BeforeEach
    void setUp() {
        ClientState.reset();
        RulesManager.resetClient();
        listenerCalls.set(0);
        ClientState.addListener(listener);
    }

    @AfterEach
    void tearDown() {
        ClientState.removeListener(listener);
        ClientState.reset();
        RulesManager.resetClient();
    }

    @Test
    void logoutResetDoesNotFireClientStateListenersWhileSyncAndAgeChangeDo() {
        RulesManager.setClientFromJson(MINIMAL_RULES_JSON);
        assertEquals(1, listenerCalls.get());

        ClientState.setAge(3);
        ClientState.setAge(3);
        assertEquals(2, listenerCalls.get());

        // Logout reset sequence must NOT fire listeners (prevents JEI runtime mutation during teardown).
        ClientState.reset();
        RulesManager.resetClient();
        assertEquals(2, listenerCalls.get());
        assertEquals(1, ClientState.age());

        // Subsequent rejoin sync fires listener cleanly again.
        RulesManager.setClientFromJson(MINIMAL_RULES_JSON);
        assertEquals(3, listenerCalls.get());
        ClientState.setAge(2);
        assertEquals(4, listenerCalls.get());
    }

    @Test
    void creativeFlipFiresListenersButJoinLeaveAndRepeatsDoNot() {
        ClientState.setCreative(false); // first observation after join
        ClientState.setCreative(false);
        assertEquals(0, listenerCalls.get());

        ClientState.setCreative(true); // /gamemode creative: Age-exempt, JEI must restore hidden items
        ClientState.setCreative(true);
        assertEquals(1, listenerCalls.get());

        ClientState.setCreative(false); // back to survival: hide again
        assertEquals(2, listenerCalls.get());

        ClientState.setCreative(null); // no player (logout/world switch)
        ClientState.setCreative(true); // next join in creative is a first observation, not a flip
        assertEquals(2, listenerCalls.get());

        ClientState.reset();
        ClientState.setCreative(false);
        assertEquals(2, listenerCalls.get());
    }

    @Test
    void observeCreativeBeforeFirstTickEnsuresSubsequentGamemodeFlipFires() {
        // Login race: AgeJeiPlugin.applyVisibility() observes Survival (false) before the first
        // ClientTickEvent.Post runs. When Creative arrives before tick 1 observes false, the
        // seeded baseline ensures setCreative(true) fires listeners instead of treating it as a
        // silent first observation.
        ClientState.observeCreative(false);
        assertEquals(0, listenerCalls.get());

        ClientState.setCreative(true);
        assertEquals(1, listenerCalls.get());

        // Subsequent observeCreative calls after baseline is already set must be no-ops.
        ClientState.observeCreative(false);
        ClientState.setCreative(true);
        assertEquals(1, listenerCalls.get());
    }

    @Test
    void canRefreshRequiresRuntimePlayerLevelAndActiveConnection() {
        assertTrue(AgeJeiVisibility.canRefresh(true, true, true, true));
        assertFalse(AgeJeiVisibility.canRefresh(false, true, true, true));
        assertFalse(AgeJeiVisibility.canRefresh(true, false, true, true));
        assertFalse(AgeJeiVisibility.canRefresh(true, true, false, true));
        assertFalse(AgeJeiVisibility.canRefresh(true, true, true, false));
    }

    @Test
    void logoutSkipsJeiCallbacksAndRejoinRefreshesAndRestoresCleanly() {
        AgeJeiVisibility<String, String> visibility = new AgeJeiVisibility<>(s -> s.split("#")[0], String::isEmpty);
        String stone = "minecraft:stone";
        String diamond = "minecraft:diamond";
        String diamondVariant = "minecraft:diamond#shiny";
        List<String> added = new ArrayList<>();
        List<String> removed = new ArrayList<>();
        AtomicInteger callbackCount = new AtomicInteger();

        // Session 1: hide both diamond variants under one item key, keep stone visible, ignore empty/null.
        visibility.refresh(
                true,
                true,
                () -> java.util.Arrays.asList(stone, diamond, diamondVariant, "", null),
                stack -> stack.startsWith("minecraft:diamond"),
                stacks -> { callbackCount.incrementAndGet(); added.addAll(stacks); },
                stacks -> { callbackCount.incrementAndGet(); removed.addAll(stacks); }
        );
        assertEquals(List.of(diamond, diamondVariant), removed);
        assertTrue(added.isEmpty());
        assertEquals(1, visibility.hiddenItemCount());
        assertEquals(2, visibility.hiddenStackCount());

        // Disconnect while JEI runtime is still alive (sessionActive=false): must NOT touch JEI!
        visibility.refresh(
                true,
                false,
                () -> { throw new AssertionError("visibleSupplier must not run during disconnect"); },
                stack -> false,
                stacks -> { throw new AssertionError("addAtRuntime must not run during disconnect"); },
                stacks -> { throw new AssertionError("removeAtRuntime must not run during disconnect"); }
        );
        // Runtime already gone (hasRuntime=false): must NOT touch JEI!
        visibility.refresh(
                false,
                true,
                () -> { throw new AssertionError("visibleSupplier must not run without runtime"); },
                stack -> false,
                stacks -> { throw new AssertionError("addAtRuntime must not run without runtime"); },
                stacks -> { throw new AssertionError("removeAtRuntime must not run without runtime"); }
        );
        assertEquals(1, callbackCount.get());

        // JEI onRuntimeUnavailable clears cached hidden stacks without invoking callbacks.
        visibility.clear();
        assertEquals(0, visibility.hiddenItemCount());

        // Session 2 (rejoin): fresh JEI runtime has all stacks; hide diamond again, then unlock it.
        added.clear();
        removed.clear();
        visibility.clear();
        visibility.refresh(
                true,
                true,
                () -> List.of(stone, diamond),
                stack -> stack.startsWith("minecraft:diamond"),
                added::addAll,
                removed::addAll
        );
        assertEquals(List.of(diamond), removed);
        assertEquals(1, visibility.hiddenItemCount());

        removed.clear();
        visibility.refresh(
                true,
                true,
                () -> List.of(stone),
                stack -> false,
                added::addAll,
                removed::addAll
        );
        assertEquals(List.of(diamond), added);
        assertTrue(removed.isEmpty());
        assertEquals(0, visibility.hiddenItemCount());
    }

    @Test
    void hoverNameMaskedFlagOnlyTriggersInitialRefreshWhenActuallyMasked() {
        assertFalse(ClientState.consumeHoverNameMasked());

        ClientState.markHoverNameMasked();
        assertTrue(ClientState.consumeHoverNameMasked());
        assertFalse(ClientState.consumeHoverNameMasked());

        ClientState.markHoverNameMasked();
        ClientState.reset();
        assertFalse(ClientState.consumeHoverNameMasked());
    }

    @Test
    void singleAndMultiStackBucketsRestoreAndCountAccurately() {
        AgeJeiVisibility<String, String> visibility = new AgeJeiVisibility<>(s -> s.split("#")[0], String::isEmpty);
        List<String> added = new ArrayList<>();
        List<String> removed = new ArrayList<>();

        // Hide 1 single-stack key ("a") + 1 3-stack key ("b") while keeping "c" visible.
        visibility.refresh(
                true,
                true,
                () -> List.of("a", "b#1", "b#2", "b#3", "c"),
                s -> s.startsWith("a") || s.startsWith("b"),
                added::addAll,
                removed::addAll
        );
        assertEquals(List.of("a", "b#1", "b#2", "b#3"), removed);
        assertEquals(2, visibility.hiddenItemCount());
        assertEquals(4, visibility.hiddenStackCount());

        // Restore only "a"; "b" stays hidden with 3 stacks.
        removed.clear();
        visibility.refresh(
                true,
                true,
                () -> List.of("c"),
                s -> s.startsWith("b"),
                added::addAll,
                removed::addAll
        );
        assertEquals(List.of("a"), added);
        assertEquals(1, visibility.hiddenItemCount());
        assertEquals(3, visibility.hiddenStackCount());

        // Restore "b"; all 3 variants restored cleanly.
        added.clear();
        visibility.refresh(
                true,
                true,
                () -> List.of("a", "c"),
                s -> false,
                added::addAll,
                removed::addAll
        );
        assertEquals(List.of("b#1", "b#2", "b#3"), added);
        assertEquals(0, visibility.hiddenItemCount());
        assertEquals(0, visibility.hiddenStackCount());
    }
}
