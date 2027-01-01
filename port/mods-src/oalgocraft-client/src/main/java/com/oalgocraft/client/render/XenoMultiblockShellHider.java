package com.oalgocraft.client.render;

import java.util.ArrayDeque;
import java.util.HashSet;
import java.util.Optional;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.function.Predicate;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.BooleanProperty;
import net.minecraft.world.level.block.state.properties.Property;

/**
 * Hides {@code xenoflux:cyber_machine_glass} blocks that form part of an assembled
 * XenoFlux multiblock shell while keeping standalone decorative cyber glass visible.
 *
 * <p>Thread-safe and lock-free on the hot path so it can be called safely from Sodium's
 * background chunk meshing worker threads.
 */
public final class XenoMultiblockShellHider {
    private static final Identifier CYBER_GLASS_ID =
            Identifier.fromNamespaceAndPath("xenoflux", "cyber_machine_glass");
    private static final String XENOFLUX_NAMESPACE = "xenoflux";
    private static final Direction[] DIRECTIONS = Direction.values();
    private static final int MAX_BFS_RADIUS = 2;
    private static final int MAX_BFS_GLASS_NODES = 16;

    /** Sentinel indicating lookup completed and xenoflux:cyber_machine_glass is not registered. */
    private static final Object ABSENT_SENTINEL = new Object();

    private static volatile Object cachedCyberGlass;

    private static final ConcurrentHashMap<Block, Optional<BooleanProperty>> FORMED_PROP_CACHE =
            new ConcurrentHashMap<>();

    private XenoMultiblockShellHider() {}

    /**
     * Fast-path entry point called during chunk meshing before emitting block quads.
     * Returns {@code true} only for {@code xenoflux:cyber_machine_glass} blocks enclosed
     * within a formed XenoFlux multiblock shell.
     */
    public static boolean shouldHideShellBlock(BlockGetter level, BlockPos pos, BlockState state) {
        if (level == null || pos == null || state == null) {
            return false;
        }
        Block cyberGlass = resolveCyberGlassBlock();
        if (cyberGlass == null || state.getBlock() != cyberGlass) {
            return false;
        }
        return shouldHideCyberGlass(
                p -> level.getBlockState(p).getBlock() == cyberGlass,
                p -> isFormedXenoShell(level.getBlockState(p)),
                pos);
    }

    /**
     * Pure geometric predicate determining whether a {@code cyber_machine_glass} block at
     * {@code pos} belongs to a formed XenoFlux multiblock shell rather than decorative glass.
     *
     * <ul>
     *   <li>If {@code pos} directly touches {@code >= 2} formed XenoFlux casing/controller
     *       blocks orthogonally, it is inside a 3x3x3 / 3x4x3 / 3x5x3 multiblock window.</li>
     *   <li>Otherwise, a bounded BFS (radius {@code <= 2}, cap 16 glass nodes) over connected
     *       cyber glass blocks checks whether the pane is framed by {@code >= 3} distinct formed
     *       XenoFlux casing/controller blocks (covering 3x3/5x5 domes and walls like PyroDome,
     *       RelativisticChamber, and SingularityReactor).</li>
     * </ul>
     */
    public static boolean shouldHideCyberGlass(
            Predicate<BlockPos> isGlass,
            Predicate<BlockPos> isFormedXenoShell,
            BlockPos pos) {
        if (isGlass == null || isFormedXenoShell == null || pos == null) {
            return false;
        }
        int directFormed = 0;
        int directGlass = 0;
        BlockPos.MutableBlockPos cursor = new BlockPos.MutableBlockPos();
        for (Direction dir : DIRECTIONS) {
            cursor.setWithOffset(pos, dir);
            if (isFormedXenoShell.test(cursor)) {
                directFormed++;
                if (directFormed >= 2) {
                    return true;
                }
            } else if (isGlass.test(cursor)) {
                directGlass++;
            }
        }
        if (directFormed == 0 && directGlass == 0) {
            return false;
        }

        BlockPos origin = pos.immutable();
        Set<BlockPos> visitedGlass = new HashSet<>(MAX_BFS_GLASS_NODES);
        Set<BlockPos> adjacentFormed = new HashSet<>(8);
        ArrayDeque<BlockPos> queue = new ArrayDeque<>(MAX_BFS_GLASS_NODES);
        visitedGlass.add(origin);
        queue.add(origin);

        while (!queue.isEmpty()) {
            BlockPos current = queue.poll();
            for (Direction dir : DIRECTIONS) {
                BlockPos next = current.relative(dir);
                if (isFormedXenoShell.test(next)) {
                    adjacentFormed.add(next);
                    if (adjacentFormed.size() >= 3) {
                        return true;
                    }
                } else if (visitedGlass.size() < MAX_BFS_GLASS_NODES
                        && manhattan(origin, next) <= MAX_BFS_RADIUS
                        && !visitedGlass.contains(next)
                        && isGlass.test(next)) {
                    visitedGlass.add(next);
                    queue.add(next);
                }
            }
        }
        return false;
    }

    private static int manhattan(BlockPos a, BlockPos b) {
        return Math.abs(a.getX() - b.getX())
                + Math.abs(a.getY() - b.getY())
                + Math.abs(a.getZ() - b.getZ());
    }

    private static Block resolveCyberGlassBlock() {
        Object cached = cachedCyberGlass;
        if (cached == ABSENT_SENTINEL) {
            return null;
        }
        if (cached instanceof Block b) {
            return b;
        }
        Optional<Block> opt = BuiltInRegistries.BLOCK.getOptional(CYBER_GLASS_ID);
        if (opt.isPresent()) {
            Block found = opt.get();
            cachedCyberGlass = found;
            return found;
        }
        cachedCyberGlass = ABSENT_SENTINEL;
        return null;
    }

    private static boolean isFormedXenoShell(BlockState state) {
        if (state == null) {
            return false;
        }
        Block block = state.getBlock();
        Optional<BooleanProperty> propOpt = FORMED_PROP_CACHE.computeIfAbsent(block, b -> {
            Identifier key = BuiltInRegistries.BLOCK.getKey(b);
            if (key == null || !XENOFLUX_NAMESPACE.equals(key.getNamespace())) {
                return Optional.empty();
            }
            for (Property<?> p : b.getStateDefinition().getProperties()) {
                if (p instanceof BooleanProperty bp && "formed".equals(bp.getName())) {
                    return Optional.of(bp);
                }
            }
            return Optional.empty();
        });
        if (propOpt.isEmpty()) {
            return false;
        }
        BooleanProperty formedProp = propOpt.get();
        return state.hasProperty(formedProp) && Boolean.TRUE.equals(state.getValue(formedProp));
    }
}
