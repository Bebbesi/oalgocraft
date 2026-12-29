package com.oalgocraft.createcontrol.model;

import java.util.Locale;
import net.minecraft.network.chat.Component;

public enum MachineCategory {
    /** Uses stress: press, mixer, drill, deployer... */
    MACHINE,
    /** Adds stress capacity: water wheel, windmill, steam engine... */
    GENERATOR,
    /** Only passes rotation on: shaft, cogwheel, gearbox, belt. */
    TRANSMISSION,
    /** Create block entities that do not rotate: depot, basin, tank, vault, copycat... */
    LOGISTICS,
    /** Moving structures. */
    CONTRAPTION,
    TRAIN;

    public static MachineCategory ofKinetic(float stressImpact, float stressCapacity) {
        if (stressCapacity > 0) {
            return GENERATOR;
        }
        return stressImpact > 0 ? MACHINE : TRANSMISSION;
    }

    public Component label() {
        return Component.translatable("create_control.category." + this.name().toLowerCase(Locale.ROOT));
    }
}
