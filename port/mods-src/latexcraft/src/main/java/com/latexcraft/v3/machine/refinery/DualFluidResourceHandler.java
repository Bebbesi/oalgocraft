package com.latexcraft.v3.machine.refinery;

import net.neoforged.neoforge.transfer.ResourceHandler;
import net.neoforged.neoforge.transfer.fluid.FluidResource;
import net.neoforged.neoforge.transfer.fluid.FluidStacksResourceHandler;
import net.neoforged.neoforge.transfer.transaction.TransactionContext;

/**
 * Dual-tank NeoForge 26.4 {@link ResourceHandler} for the Polymer Centrifuge.
 *
 * <p>Slot {@code 0} exposes the input fluid tank (insert-only for external automation pipes), while
 * slot {@code 1} exposes the separated output fluid tank (extract-only for external pipes). This
 * guarantees clean pipe automation without fluid loopback.
 */
public final class DualFluidResourceHandler implements ResourceHandler<FluidResource> {
    public static final int INPUT_TANK_INDEX = 0;
    public static final int OUTPUT_TANK_INDEX = 1;

    private final FluidStacksResourceHandler inputTank;
    private final FluidStacksResourceHandler outputTank;

    public DualFluidResourceHandler(
            FluidStacksResourceHandler inputTank,
            FluidStacksResourceHandler outputTank
    ) {
        this.inputTank = inputTank;
        this.outputTank = outputTank;
    }

    @Override
    public int size() {
        return 2;
    }

    @Override
    public FluidResource getResource(int index) {
        return switch (index) {
            case INPUT_TANK_INDEX -> inputTank.getResource(0);
            case OUTPUT_TANK_INDEX -> outputTank.getResource(0);
            default -> FluidResource.EMPTY;
        };
    }

    @Override
    public long getAmountAsLong(int index) {
        return switch (index) {
            case INPUT_TANK_INDEX -> inputTank.getAmountAsLong(0);
            case OUTPUT_TANK_INDEX -> outputTank.getAmountAsLong(0);
            default -> 0L;
        };
    }

    @Override
    public long getCapacityAsLong(int index, FluidResource resource) {
        return switch (index) {
            case INPUT_TANK_INDEX -> inputTank.getCapacityAsLong(0, resource);
            case OUTPUT_TANK_INDEX -> outputTank.getCapacityAsLong(0, resource);
            default -> 0L;
        };
    }

    @Override
    public boolean isValid(int index, FluidResource resource) {
        return index == INPUT_TANK_INDEX && inputTank.isValid(0, resource);
    }

    @Override
    public int insert(int index, FluidResource resource, int amount, TransactionContext transaction) {
        if (index != INPUT_TANK_INDEX) {
            return 0;
        }
        return inputTank.insert(0, resource, amount, transaction);
    }

    @Override
    public int extract(int index, FluidResource resource, int amount, TransactionContext transaction) {
        if (index != OUTPUT_TANK_INDEX) {
            return 0;
        }
        return outputTank.extract(0, resource, amount, transaction);
    }
}
