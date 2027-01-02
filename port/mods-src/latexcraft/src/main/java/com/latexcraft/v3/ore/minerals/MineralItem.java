package com.latexcraft.v3.ore.minerals;

import java.util.Objects;
import net.minecraft.world.item.Item;

/**
 * Standalone LatexCraft-exclusive mineral material item (raw ore, crystal, shard, gem, ingot,
 * dust, nugget, sheet, plate, or refined core).
 *
 * <p>Exposes pure data metadata ({@link MineralSpec}, {@link MineralSpec.MineralForm}, catalyst
 * potency, and elastomer conductivity) so LatexCraft machines, recipes, and balance tests can
 * inspect material properties directly without client-only dependencies.
 */
public class MineralItem extends Item {

    private final MineralSpec spec;
    private final MineralSpec.MineralForm form;

    public MineralItem(
            MineralSpec spec,
            MineralSpec.MineralForm form,
            Item.Properties properties
    ) {
        super(properties);
        this.spec = Objects.requireNonNull(spec, "spec");
        this.form = Objects.requireNonNull(form, "form");
    }

    public MineralSpec spec() {
        return spec;
    }

    public MineralSpec.MineralForm form() {
        return form;
    }

    /**
     * Effective vulcanization catalyst multiplier for this item form (dusts and crystals react
     * faster than raw ore chunks).
     */
    public float effectiveCatalystPotency() {
        float formFactor = switch (form) {
            case DUST -> 1.25f;
            case CRYSTAL, GEM, SHARD, REFINED -> 1.15f;
            case INGOT, PLATE, SHEET -> 1.0f;
            case RAW, CHUNK -> 0.8f;
            case NUGGET -> 0.15f;
        };
        return spec.catalystPotency() * formFactor;
    }

    public float elastomerConductivity() {
        return spec.elastomerConductivity();
    }
}
