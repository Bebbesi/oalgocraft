package com.oalgocraft.createcontrol;

import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import org.junit.jupiter.api.Test;

class AccessControlTest {
    @Test
    void onlyTheThreeNamesAreAdmins() {
        assertTrue(AccessControl.isAdmin(AccessControl.DEFAULT_ADMINS, "Bebbesii"));
        assertTrue(AccessControl.isAdmin(AccessControl.DEFAULT_ADMINS, "Kaira666"));
        assertTrue(AccessControl.isAdmin(AccessControl.DEFAULT_ADMINS, "NEKO_SENPAI_"));
        assertFalse(AccessControl.isAdmin(AccessControl.DEFAULT_ADMINS, "Steve"));
        assertFalse(AccessControl.isAdmin(AccessControl.DEFAULT_ADMINS, ""));
        assertFalse(AccessControl.isAdmin(AccessControl.DEFAULT_ADMINS, null));
    }

    @Test
    void similarNamesAreNotAdmins() {
        assertFalse(AccessControl.isAdmin(AccessControl.DEFAULT_ADMINS, "bebbesii"));
        assertFalse(AccessControl.isAdmin(AccessControl.DEFAULT_ADMINS, "Bebbesi"));
        assertFalse(AccessControl.isAdmin(AccessControl.DEFAULT_ADMINS, "NEKO_SENPAI"));
    }

    @Test
    void playersSeeOnlyTheirOwnPositions() {
        assertTrue(AccessControl.canSeePosition(false, false, "Steve", "Steve"));
        assertFalse(AccessControl.canSeePosition(false, false, "Steve", "Alex"));
        assertFalse(AccessControl.canSeePosition(false, false, "Steve", ""));
        assertTrue(AccessControl.canSeePosition(true, false, "Kaira666", "Alex"));
        assertTrue(AccessControl.canSeePosition(false, true, "Steve", "Alex"));
    }
}
