package com.oalgocraft.client.creative;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.Set;
import net.minecraft.resources.Identifier;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;

final class CreateUnifiedTabRegistryTest {
    @AfterEach
    void tearDown() {
        CreateUnifiedTabRegistry.clear();
    }

    @Test
    void namespaceMatchersWorkWithoutLowerCaseChurn() {
        Identifier createTab = Identifier.fromNamespaceAndPath("createaddition", "main");
        Identifier aeTab = Identifier.fromNamespaceAndPath("appliedenergistics2", "main");
        Identifier other = Identifier.fromNamespaceAndPath("minecraft", "building_blocks");

        assertTrue(CreateUnifiedTabRegistry.matchesNamespace(createTab, "createaddition"));
        assertFalse(CreateUnifiedTabRegistry.matchesNamespace(createTab, "create"));
        assertFalse(CreateUnifiedTabRegistry.matchesNamespace(null, "create"));

        assertTrue(CreateUnifiedTabRegistry.matchesNamespaces(other, Set.of("minecraft", "quark")));
        assertFalse(CreateUnifiedTabRegistry.matchesNamespaces(createTab, Set.of("minecraft", "quark")));

        assertTrue(CreateUnifiedTabRegistry.matchesNamespacesOrPrefix(createTab, Set.of("foo"), "create"));
        assertFalse(CreateUnifiedTabRegistry.matchesNamespacesOrPrefix(other, Set.of("foo"), "create"));

        assertTrue(CreateUnifiedTabRegistry.matchesNamespacesOrPrefixes(aeTab, Set.of(), "ae2", "applied"));
        assertFalse(CreateUnifiedTabRegistry.matchesNamespacesOrPrefixes(other, Set.of(), "ae2", "applied"));
    }

    @Test
    void replaceActiveGroupsAndClearStayConsistent() {
        assertFalse(CreateUnifiedTabRegistry.isMasterTab(null));
        assertNull(CreateUnifiedTabRegistry.getGroup(null));
        assertFalse(CreateUnifiedTabRegistry.isHiddenTab(null));

        CreateUnifiedTabRegistry.replaceActiveGroups(null);
        CreateUnifiedTabRegistry.replaceActiveGroups(java.util.Map.of());
        assertEquals(39, CreateUnifiedTabRegistry.getFamilies().size());
    }
}
