package com.oalgocraft.createcontrol.model;

import static org.junit.jupiter.api.Assertions.assertEquals;

import java.util.List;
import java.util.Optional;
import net.minecraft.core.BlockPos;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import org.junit.jupiter.api.Test;

class MachineQueryTest {
    private static final MachineEntry PRESS = entry(1, MachineCategory.MACHINE, "mechanical_press", "Mechanical Press", "Alex", 30, -2048);
    private static final MachineEntry WHEEL = entry(2, MachineCategory.GENERATOR, "water_wheel", "Water Wheel", "steve", 10, 256);
    private static final MachineEntry SHAFT = entry(3, MachineCategory.TRANSMISSION, "shaft", "Shaft", "", 1, 0);
    private static final MachineEntry DRILL = entry(4, MachineCategory.MACHINE, "mechanical_drill", "Mechanical Drill", "steve", 200, -512);
    private static final List<MachineEntry> ALL = List.of(PRESS, WHEEL, SHAFT, DRILL);

    static MachineEntry entry(int id, MachineCategory category, String block, String name, String owner, float micros, float stress) {
        return new MachineEntry(id, category, Identifier.fromNamespaceAndPath("create", block), Component.literal(name), owner,
                Identifier.withDefaultNamespace("overworld"), Optional.of(new BlockPos(id, 64, id)), micros, 16, stress);
    }

    private static MachineQuery query(String search, MachineSort sort, boolean descending, int offset, int limit) {
        return new MachineQuery(search, List.of(), Optional.empty(), sort, descending, offset, limit);
    }

    private static List<Integer> ids(MachineQuery query) {
        return query.apply(ALL).rows().stream().map(MachineEntry::id).toList();
    }

    @Test
    void theHeaviestMachineComesFirstByDefault() {
        assertEquals(List.of(4, 1, 2, 3), ids(MachineQuery.DEFAULT));
    }

    @Test
    void sortsByEveryColumn() {
        assertEquals(List.of(4, 1, 3, 2), ids(query("", MachineSort.NAME, false, 0, 10)));
        assertEquals(List.of(1, 2, 4, 3), ids(query("", MachineSort.OWNER, false, 0, 10)));
        assertEquals(List.of(1, 4, 2, 3), ids(query("", MachineSort.STRESS, true, 0, 10)));
    }

    @Test
    void searchesNameIdAndOwner() {
        assertEquals(List.of(4, 1), ids(query(" MECHANICAL ", MachineSort.COST, true, 0, 10)));
        assertEquals(List.of(2), ids(query("create:water", MachineSort.COST, true, 0, 10)));
        assertEquals(List.of(4, 2), ids(query("Steve", MachineSort.COST, true, 0, 10)));
    }

    @Test
    void findsNamesTranslatedByTheClient() {
        MachineQuery italian = new MachineQuery("pressa", List.of(PRESS.block()), Optional.empty(), MachineSort.COST, true, 0, 10);
        assertEquals(List.of(1), ids(italian));
    }

    @Test
    void filtersByCategoryAndAddsUpTheMatches() {
        MachineQuery.Result result = new MachineQuery("", List.of(), Optional.of(MachineCategory.MACHINE), MachineSort.COST, true, 0, 1).apply(ALL);
        assertEquals(1, result.rows().size());
        assertEquals(2, result.count());
        assertEquals(230, result.micros(), 0.01);
    }

    @Test
    void offsetPastTheEndShowsTheLastRows() {
        MachineQuery.Result result = query("", MachineSort.COST, true, 100, 2).apply(ALL);
        assertEquals(2, result.offset());
        assertEquals(List.of(2, 3), result.rows().stream().map(MachineEntry::id).toList());
        assertEquals(0, query("nothing", MachineSort.COST, true, 100, 2).apply(ALL).offset());
    }

    @Test
    void badNumbersFromAClientAreCorrected() {
        MachineQuery query = query("", MachineSort.COST, true, -5, 1_000_000);
        assertEquals(0, query.offset());
        assertEquals(MachineQuery.MAX_LIMIT, query.limit());
    }

    @Test
    void searchStaysWithinTheLimitInLowerCase() {
        assertEquals(MachineQuery.MAX_SEARCH, query("\u0130".repeat(MachineQuery.MAX_SEARCH), MachineSort.COST, true, 0, 10).search().length());
    }

    @Test
    void overlongOwnerIsCut() {
        assertEquals(64, entry(9, MachineCategory.MACHINE, "press", "Press", "x".repeat(200), 1, 1).owner().length());
    }

    @Test
    void categoryFollowsStress() {
        assertEquals(MachineCategory.GENERATOR, MachineCategory.ofKinetic(0, 16));
        assertEquals(MachineCategory.MACHINE, MachineCategory.ofKinetic(8, 0));
        assertEquals(MachineCategory.TRANSMISSION, MachineCategory.ofKinetic(0, 0));
    }
}
