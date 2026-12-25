package com.oalgocraft.core.compat;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;

import java.lang.invoke.MethodType;
import org.junit.jupiter.api.Test;

class LegacyCallbacksTest {
    public static class Base {}

    public static class Old extends Base {
        public int twice(int n) {
            return n * 2;
        }
    }

    @Test
    void callsTheOldMethodOnlyWhereItExists() throws Throwable {
        var handlers = LegacyCallbacks.handlers("twice", MethodType.methodType(int.class, Base.class, int.class));
        Base old = new Old();
        assertEquals(6, (int) handlers.get(Old.class).handle().invokeExact(old, 3));
        assertNull(handlers.get(Base.class).handle());
    }
}
