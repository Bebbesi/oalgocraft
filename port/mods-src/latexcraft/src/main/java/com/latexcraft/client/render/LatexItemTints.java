package com.latexcraft.client.render;

import com.latexcraft.ModDataComponents;
import com.latexcraft.ModIds;
import com.mojang.serialization.MapCodec;
import com.mojang.serialization.codecs.RecordCodecBuilder;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.client.color.item.ItemTintSource;
import net.minecraft.client.core.registries.ClientRegistries;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.core.component.DataComponents;
import net.minecraft.resources.Identifier;
import net.minecraft.util.ARGB;
import net.minecraft.util.ExtraCodecs;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.component.DyedItemColor;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.registries.DeferredHolder;
import net.neoforged.neoforge.registries.DeferredRegister;
import org.jspecify.annotations.Nullable;

/**
 * Client-only MC 26.4 / NeoForge 26.4 {@link ItemTintSource} registration for live inventory,
 * hotbar, GUI, and dropped-item dyeing of LatexCraft wearables.
 *
 * <p>Registers {@code latexcraft:latex_color} into {@link ClientRegistries#ITEM_TINT_SOURCE_TYPE}.
 * Referenced by the 10 dyeable wearable item definitions under
 * {@code assets/latexcraft/items/<wearable>.json} on {@code layer0} ({@code *_tint_base.png}),
 * while {@code layer1} ({@code *_hardware_overlay.png}) remains untinted so chrome buckles,
 * D-rings, zippers, lenses, cyan NV optics, crimson heel outsoles, and wet-latex specular glints
 * stay crisp at every dye color.
 *
 * <p>Must ONLY be wired from {@code Dist.CLIENT} setup (e.g. {@link LatexClientSetup#initClient}).
 */
public final class LatexItemTints {
    /** Canonical registry path ({@code "latex_color"}) for {@link LatexColorTintSource}. */
    public static final String TINT_SOURCE_PATH = ModIds.COMPONENT_LATEX_COLOR;

    /** Full identifier ({@code latexcraft:latex_color}) used in {@code assets/latexcraft/items/*.json}. */
    public static final Identifier TINT_SOURCE_ID = ModIds.id(TINT_SOURCE_PATH);

    /** Default opaque obsidian jet-black ARGB tint ({@code 0xFF14161A}). */
    public static final int DEFAULT_TINT_ARGB = ModDataComponents.DEFAULT_LATEX_COLOR;

    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);

    public static final DeferredRegister<MapCodec<? extends ItemTintSource>> ITEM_TINT_SOURCES =
            DeferredRegister.create(ClientRegistries.ITEM_TINT_SOURCE_TYPE, ModIds.MOD_ID);

    public static final DeferredHolder<MapCodec<? extends ItemTintSource>, MapCodec<LatexColorTintSource>> LATEX_COLOR =
            ITEM_TINT_SOURCES.register(TINT_SOURCE_PATH, () -> LatexColorTintSource.MAP_CODEC);

    private LatexItemTints() {}

    /**
     * Idempotently attaches {@link #ITEM_TINT_SOURCES} to the mod event bus on {@code Dist.CLIENT}.
     */
    public static void register(IEventBus modEventBus) {
        if (modEventBus != null && REGISTERED.compareAndSet(false, true)) {
            ITEM_TINT_SOURCES.register(modEventBus);
        }
    }

    /** Returns {@code true} if {@link #register(IEventBus)} has already been invoked. */
    public static boolean isRegistered() {
        return REGISTERED.get();
    }

    /**
     * Pure-Java ARGB tint resolution priority (unit-testable without booting Minecraft):
     * <ol>
     *   <li>Custom {@link ModDataComponents#LATEX_COLOR} when set to a non-default tint (any opaque
     *       ARGB other than {@link #DEFAULT_TINT_ARGB}), so commands or mods setting only
     *       {@code latexcraft:latex_color} tint live immediately.</li>
     *   <li>Vanilla {@link DataComponents#DYED_COLOR} fallback, so stacks carrying default
     *       {@code LATEX_COLOR} plus vanilla {@code minecraft:dyed_color} still tint cleanly.</li>
     *   <li>Configured {@code defaultColor} (normalized to opaque ARGB, defaulting to
     *       {@link #DEFAULT_TINT_ARGB}).</li>
     * </ol>
     */
    public static int resolveTintColor(
            @Nullable Integer latexColor,
            @Nullable Integer dyedRgb,
            int defaultColor
    ) {
        if (latexColor != null) {
            int opaqueCustom = ARGB.opaque(latexColor);
            if (opaqueCustom != DEFAULT_TINT_ARGB) {
                return opaqueCustom;
            }
        }
        if (dyedRgb != null) {
            return ARGB.opaque(dyedRgb);
        }
        return ARGB.opaque(defaultColor);
    }

    /**
     * Resolves the opaque ARGB tint color for an {@link ItemStack} using
     * {@link ModDataComponents#LATEX_COLOR} with {@link DataComponents#DYED_COLOR} fallback and
     * {@code defaultColor} default.
     */
    public static int resolveStackTint(@Nullable ItemStack stack, int defaultColor) {
        if (stack == null || stack.isEmpty()) {
            return ARGB.opaque(defaultColor);
        }
        Integer latexColor = stack.get(ModDataComponents.LATEX_COLOR.get());
        DyedItemColor dyed = stack.get(DataComponents.DYED_COLOR);
        Integer dyedRgb = dyed != null ? dyed.rgb() : null;
        return resolveTintColor(latexColor, dyedRgb, defaultColor);
    }

    /**
     * Custom MC 26.4 {@link ItemTintSource} ({@code "type": "latexcraft:latex_color"}).
     *
     * <p>Accepts an optional {@code "default"} RGB/ARGB integer or float vector in JSON (defaulting
     * to {@code 0xFF14161A} / {@code -15460838}).
     */
    public record LatexColorTintSource(int defaultColor) implements ItemTintSource {
        public static final MapCodec<LatexColorTintSource> MAP_CODEC = RecordCodecBuilder.mapCodec(
                instance -> instance.group(
                        ExtraCodecs.RGB_COLOR_CODEC
                                .optionalFieldOf("default", DEFAULT_TINT_ARGB)
                                .forGetter(LatexColorTintSource::defaultColor)
                ).apply(instance, LatexColorTintSource::new)
        );

        public LatexColorTintSource {
            defaultColor = ARGB.opaque(defaultColor);
        }

        public LatexColorTintSource() {
            this(DEFAULT_TINT_ARGB);
        }

        @Override
        public int calculate(
                ItemStack itemStack,
                @Nullable ClientLevel level,
                @Nullable LivingEntity owner
        ) {
            return resolveStackTint(itemStack, this.defaultColor);
        }

        @Override
        public MapCodec<LatexColorTintSource> type() {
            return MAP_CODEC;
        }
    }
}
