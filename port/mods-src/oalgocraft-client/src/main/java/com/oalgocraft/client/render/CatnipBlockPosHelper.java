package com.oalgocraft.client.render;

import net.minecraft.core.BlockPos;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.nbt.Tag;

/**
 * Decodes legacy Create/Catnip {@code {X:int, Y:int, Z:int}} compound {@link BlockPos} tags
 * directly before {@code CompoundTag.read(key, BlockPos.CODEC)} logs a spurious
 * {@code Failed to read field (Pos={X:...,Y:...,Z:...}): Not a list} error on legacy Ponder
 * schematics (such as {@code assets/create/ponder/mechanical_arm/setup.nbt}).
 */
public final class CatnipBlockPosHelper {
    private CatnipBlockPosHelper() {}

    public static BlockPos tryReadLegacyCompoundPos(CompoundTag tag, String key) {
        if (tag == null || key == null) {
            return null;
        }
        Tag raw = tag.get(key);
        if (raw instanceof CompoundTag posTag) {
            return new BlockPos(
                    posTag.getIntOr("X", 0),
                    posTag.getIntOr("Y", 0),
                    posTag.getIntOr("Z", 0));
        }
        return null;
    }
}
