package com.oalgocraft.createcontrol.model;

import java.util.Comparator;
import java.util.Locale;

public enum MachineSort {
    NAME(Comparator.comparing(MachineSort::nameKey)),
    /** Machines without a known owner come last. */
    OWNER(Comparator.<MachineEntry, Boolean>comparing(entry -> entry.owner().isEmpty())
            .thenComparing(entry -> entry.owner().toLowerCase(Locale.ROOT))),
    STRESS(Comparator.comparingDouble(entry -> Math.abs(entry.stress()))),
    COST(Comparator.comparingDouble(MachineEntry::micros));

    private final Comparator<MachineEntry> comparator;

    MachineSort(Comparator<MachineEntry> comparator) {
        this.comparator = comparator;
    }

    /** The id breaks ties, so rows do not jump around between two refreshes. */
    public Comparator<MachineEntry> comparator(boolean descending) {
        return (descending ? this.comparator.reversed() : this.comparator).thenComparingInt(MachineEntry::id);
    }

    private static String nameKey(MachineEntry entry) {
        return entry.name().getString().toLowerCase(Locale.ROOT);
    }
}
