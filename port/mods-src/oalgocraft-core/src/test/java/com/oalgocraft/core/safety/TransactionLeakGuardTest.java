package com.oalgocraft.core.safety;

import net.neoforged.neoforge.transfer.transaction.Transaction;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.*;

final class TransactionLeakGuardTest {

    @Test
    void normalRootAndNestedTransactionsWorkUnchanged() {
        int before = TransactionLeakGuard.totalRecovered();
        try (Transaction root = Transaction.openRoot()) {
            try (Transaction nested = Transaction.open(root)) {
                nested.commit();
            }
            root.commit();
        }
        assertEquals(before, TransactionLeakGuard.totalRecovered());
    }

    @Test
    void leakedRootTransactionIsAutoAbortedInsteadOfCrashing() {
        int before = TransactionLeakGuard.totalRecovered();
        // Deliberately leak a root transaction without closing it
        Transaction leaked = Transaction.openRoot();
        assertNotNull(leaked);

        // Opening a new root transaction on the same thread must recover cleanly instead of throwing
        try (Transaction fresh = Transaction.openRoot()) {
            assertNotNull(fresh);
            fresh.commit();
        }
        assertTrue(TransactionLeakGuard.totalRecovered() > before);
    }

    @Test
    void recoveryLogPairsAreBounded() {
        int before = TransactionLeakGuard.totalRecovered();
        for (int i = 0; i < 400; i++) {
            TransactionLeakGuard.recordRecovery("owner_" + i, 0, TransactionLeakGuardTest.class, Thread.currentThread());
        }
        assertEquals(before + 400, TransactionLeakGuard.totalRecovered());
    }

    @Test
    void killSwitchRestoresDefaultThrowOnLeakedRoot() {
        String prev = System.getProperty(TransactionLeakGuard.PROP_ENABLED);
        Transaction leaked = null;
        try {
            System.setProperty(TransactionLeakGuard.PROP_ENABLED, "false");
            assertFalse(TransactionLeakGuard.isEnabled());
            leaked = Transaction.openRoot();
            assertThrows(IllegalStateException.class, Transaction::openRoot);
        } finally {
            if (leaked != null) {
                leaked.close();
            }
            if (prev == null) {
                System.clearProperty(TransactionLeakGuard.PROP_ENABLED);
            } else {
                System.setProperty(TransactionLeakGuard.PROP_ENABLED, prev);
            }
        }
    }
}
