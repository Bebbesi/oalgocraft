package com.oalgocraft.createcontrol.client;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.oalgocraft.createcontrol.net.MachinePagePayload;
import java.util.concurrent.atomic.AtomicInteger;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;

class ControlClientAndScreenTest {
    @AfterEach
    void cleanup() {
        ControlClient.onDisconnect();
    }

    @Test
    void onDisconnectClearsCurrentScreenAndCachesEvenDuringConfirmation() {
        AtomicInteger clears = new AtomicInteger();
        ControlClient.current = new ControlClient.ActiveScreen() {
            @Override
            public void update(MachinePagePayload page) {
            }

            @Override
            public void clearCaches() {
                clears.incrementAndGet();
            }
        };

        ControlClient.onDisconnect();

        assertNull(ControlClient.current);
        assertEquals(1, clears.get());
        // Repeated disconnect calls are safe no-ops and do not double-clear.
        ControlClient.onDisconnect();
        assertNull(ControlClient.current);
        assertEquals(1, clears.get());
    }

    @Test
    void adminButtonWidthFitsWithoutOverlappingDoneButton() {
        assertEquals(120, ControlScreen.adminButtonWidth(620));
        assertEquals(40, ControlScreen.adminButtonWidth(180));

        for (int panelWidth : new int[] {230, 260, 290, 320, 400, 620}) {
            int buttonWidth = ControlScreen.adminButtonWidth(panelWidth);
            assertTrue(buttonWidth >= 40 && buttonWidth <= 120, "panelWidth=" + panelWidth + " width=" + buttonWidth);
            int adminButtonsRightEdge = 8 + 3 * buttonWidth + 8;
            int doneButtonLeftEdge = panelWidth - 8 - 70;
            assertTrue(adminButtonsRightEdge <= doneButtonLeftEdge,
                    "overlap at panelWidth=" + panelWidth + ": " + adminButtonsRightEdge + " > " + doneButtonLeftEdge);
        }
    }

    @Test
    void zeroMicrosCostBarIsNotDrawn() {
        assertFalse(ControlScreen.shouldDrawCostBar(0F, 0F));
        assertFalse(ControlScreen.shouldDrawCostBar(100F, 0F));
        assertFalse(ControlScreen.shouldDrawCostBar(100F, -1F));
        assertTrue(ControlScreen.shouldDrawCostBar(100F, 0.5F));
    }
}
