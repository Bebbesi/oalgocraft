package com.latexcraft.v3.ore.minerals;

import java.util.Objects;
import net.minecraft.util.valueproviders.UniformInt;
import net.minecraft.world.level.block.DropExperienceBlock;
import net.minecraft.world.level.block.state.BlockBehaviour;

/**
 * LatexCraft-exclusive mineral ore block embedded in either upper/mid-strata Vulcanized Rock or
 * deep-cavern Abyssal Rubberstone.
 *
 * <p>Extends {@link DropExperienceBlock} so NeoForge's {@code getExpDrop} hook naturally awards
 * Fortune/Silk-Touch-aware mining experience using each mineral's stratified XP curve.
 * Strictly dedicated-server safe (zero client rendering imports).
 */
public class MineralOreBlock extends DropExperienceBlock {

    private final MineralSpec spec;
    private final MineralSpec.HostRock hostRock;

    public MineralOreBlock(
            MineralSpec spec,
            MineralSpec.HostRock hostRock,
            BlockBehaviour.Properties properties
    ) {
        super(
                UniformInt.of(
                        Objects.requireNonNull(spec, "spec").xpMin(),
                        spec.xpMax()
                ),
                properties
        );
        this.spec = spec;
        this.hostRock = Objects.requireNonNull(hostRock, "hostRock");
    }

    public MineralSpec spec() {
        return spec;
    }

    public MineralSpec.HostRock hostRock() {
        return hostRock;
    }

    public boolean isEmissive() {
        return spec.oreLight() > 0;
    }
}
