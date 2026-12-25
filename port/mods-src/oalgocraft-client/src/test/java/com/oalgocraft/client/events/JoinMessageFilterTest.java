package com.oalgocraft.client.events;

import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import org.junit.jupiter.api.Test;

class JoinMessageFilterTest {
    @Test
    void hidesAdvertisingAndAlphaNotices() {
        assertTrue(JoinMessageFilter.isHidden("Hello, thank you for downloading Terralith!\n\n- Warning: you CANNOT"));
        assertTrue(JoinMessageFilter.isHidden("\u00a76TIER 3 Patreon perks found! Thanks, Dev"));
        assertTrue(JoinMessageFilter.isHidden("[Warning] Ender IO is in alpha - expect bugs"));
    }

    @Test
    void keepsEverythingElse() {
        assertFalse(JoinMessageFilter.isHidden(""));
        assertFalse(JoinMessageFilter.isHidden("Open the Nutrition screen from your inventory to see your bars."));
        assertFalse(JoinMessageFilter.isHidden("<Dev> Hello, thank you for downloading Terralith!"));
    }
}
