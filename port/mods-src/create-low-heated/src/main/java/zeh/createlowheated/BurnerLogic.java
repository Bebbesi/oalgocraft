package zeh.createlowheated;

import java.util.function.Predicate;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.util.Mth;
import net.minecraft.world.phys.Vec3;

/** Pure burner decision and geometry helpers shared by BasicBurnerBlock and BasicBurnerBlockEntity. */
final class BurnerLogic {
    enum StarterAction {
        DAMAGE_FLINT_AND_STEEL,
        CONSUME_FIRE_CHARGE
    }

    private BurnerLogic() {
    }

    static StarterAction starterAction(boolean damageable) {
        return damageable ? StarterAction.DAMAGE_FLINT_AND_STEEL : StarterAction.CONSUME_FIRE_CHARGE;
    }

    /** Blocks hoppers/funnels/chutes from pulling unburned fuel out while permitting non-fuel remainders (e.g. buckets). */
    static boolean shouldBlockExtraction(boolean requestedIsFuel, boolean storedIsFuel) {
        return requestedIsFuel || storedIsFuel;
    }

    /**
     * Picks the first clear horizontal neighbor for fuel remainders so items never spawn inside a Basin or Boiler
     * directly above the burner; falls back to the burner's own block center when boxed in on all four sides.
     */
    static Vec3 remainderDropPos(BlockPos origin, Predicate<BlockPos> isOpen) {
        for (Direction dir : Direction.Plane.HORIZONTAL) {
            BlockPos side = origin.relative(dir);
            if (isOpen.test(side)) {
                return Vec3.atCenterOf(side);
            }
        }
        return Vec3.atCenterOf(origin);
    }

    static boolean canAddFuel(boolean insideEmpty, boolean insideIsFuel, boolean sameItem,
            int insideCount, int insideMaxStack, boolean incomingEmpty) {
        if (incomingEmpty) {
            return false;
        }
        if (insideEmpty || !insideIsFuel) {
            return true;
        }
        return sameItem && insideCount < insideMaxStack;
    }

    static int computeMovedCount(int insideCount, int incomingCount, int maxStackSize) {
        if (incomingCount <= 0 || maxStackSize <= 0) {
            return 0;
        }
        return Math.max(0, Math.min(incomingCount, maxStackSize - Math.max(0, insideCount)));
    }

    static int redstoneSignal(int count, int maxStackSize) {
        if (count <= 0 || maxStackSize <= 0) {
            return 0;
        }
        return 1 + Mth.floor(14.0F * Math.min(count, maxStackSize) / maxStackSize);
    }

    static boolean isHeatedForTooltip(boolean lit, boolean burning) {
        return lit && burning;
    }
}
