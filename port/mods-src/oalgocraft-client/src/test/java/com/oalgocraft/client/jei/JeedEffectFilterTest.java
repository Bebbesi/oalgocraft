package com.oalgocraft.client.jei;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.List;
import java.util.Set;
import org.junit.jupiter.api.Test;

class JeedEffectFilterTest {
    @Test
    void identifiesTechnicalTimerCooldownMarkerAndDebugPaths() {
        assertTrue(JeedEffectFilter.isTechnicalEffectPath("raise_dead_timer"));
        assertTrue(JeedEffectFilter.isTechnicalEffectPath("vex_timer"));
        assertTrue(JeedEffectFilter.isTechnicalEffectPath("spell_cooldown"));
        assertTrue(JeedEffectFilter.isTechnicalEffectPath("internal_marker"));
        assertTrue(JeedEffectFilter.isTechnicalEffectPath("debug_tormentor"));
        assertTrue(JeedEffectFilter.isTechnicalEffectPath(""));
        assertTrue(JeedEffectFilter.isTechnicalEffectPath(null));

        assertFalse(JeedEffectFilter.isTechnicalEffectPath("volt_strike"));
        assertFalse(JeedEffectFilter.isTechnicalEffectPath("soaked"));
        assertFalse(JeedEffectFilter.isTechnicalEffectPath("oaken_might"));
        assertFalse(JeedEffectFilter.isTechnicalEffectPath("regeneration"));
    }

    @Test
    void filtersTechnicalIdsAndMissingSpritesWhilePreservingValidEffects() {
        List<String> input = List.of(
                "volt_strike",
                "raise_dead_timer",
                "soaked",
                "missing_icon_effect",
                "oaken_might");
        Set<String> missingSprites = Set.of("missing_icon_effect");

        List<String> result = JeedEffectFilter.filterEffects(
                input,
                id -> id,
                id -> !missingSprites.contains(id));

        assertEquals(List.of("volt_strike", "soaked", "oaken_might"), result);
    }

    @Test
    void returnsOriginalListReferenceWhenNothingFiltered() {
        List<String> input = List.of("volt_strike", "soaked");
        List<String> result = JeedEffectFilter.filterEffects(input, id -> id, id -> true);
        assertSame(input, result);
    }
}
