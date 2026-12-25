package com.oalgocraft.core.resources;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;

import java.lang.invoke.MethodType;
import org.junit.jupiter.api.Test;

class LegacyItemMethodsTest {
    public static class Base {}

    public static class Old extends Base {
        public int getBurnTime(String stack) {
            return stack.length();
        }
    }

    @Test
    void findsTheOldMethodOnlyWhereItExists() throws Throwable {
        var handlers =
                LegacyItemMethods.handlers("getBurnTime", MethodType.methodType(int.class, Base.class, String.class));
        Base old = new Old();
        assertEquals(4, (int) handlers.get(Old.class).handle().invokeExact(old, "coke"));
        assertNull(handlers.get(Base.class).handle());
    }
}
