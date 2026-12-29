package com.oalgocraft.client.adastra;

import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.GuiPipeline;
import net.minecraft.resources.Identifier;
import net.minecraft.util.Util;
import org.jspecify.annotations.Nullable;

/** The background of the planet menu of Ad Astra: a grid of diagonal lines, and the planets on their orbits. */
public final class PlanetsBackground {
    private static final Identifier[] SOLAR_SYSTEM_TEXTURES = {
            texture("mercury"), texture("venus"), texture("earth"), texture("mars")};
    private static final Identifier SUN_TEXTURE = texture("sun");
    private static final Identifier BLUE_SUN_TEXTURE = texture("blue_sun");
    private static final Identifier GLACIO_TEXTURE = texture("glacio");
    private static final int SIDES = 75;
    private static final double SQRT_2 = Math.sqrt(2.0);
    private static final float DIAG_RIGHT_ROT = (float) (Math.PI / 4.0);
    private static final float DIAG_LEFT_ROT = (float) (Math.PI * 3.0 / 4.0);
    private static final double SIN_HALF_STEP = Math.sin(Math.PI / SIDES);
    private static final float[] CIRCLE_COS = new float[SIDES];
    private static final float[] CIRCLE_SIN = new float[SIDES];
    private static final float[] CIRCLE_ROT = new float[SIDES];

    static {
        for (int i = 0; i < SIDES; i++) {
            double angle = i * 2.0 * Math.PI / SIDES;
            CIRCLE_COS[i] = (float) Math.cos(angle);
            CIRCLE_SIN[i] = (float) Math.sin(angle);
            CIRCLE_ROT[i] = (float) (angle + Math.PI / 2.0 + Math.PI / SIDES);
        }
    }

    private PlanetsBackground() {}

    public static void draw(GuiGraphicsExtractor graphics, int width, int height, @Nullable Identifier solarSystem) {
        graphics.fill(0, 0, width, height, 0xFF000419);
        int diagonal = (int) Math.ceil(height * SQRT_2);
        for (int x = -height; x <= width; x += 24) line(graphics, x, 0, DIAG_RIGHT_ROT, diagonal, 0xFF0F2559);
        for (int x = width + height; x >= 0; x -= 24) line(graphics, x, 0, DIAG_LEFT_ROT, diagonal, 0xFF0F2559);
        if (solarSystem == null) return;

        float rotation = Util.getMillis() / 100F;
        if (solarSystem.getPath().equals("solar_system")) {
            for (int orbit = 1; orbit <= SOLAR_SYSTEM_TEXTURES.length; orbit++) circle(graphics, width, height, 30 * orbit, 0xFF24327B);
            sun(graphics, width, height, SUN_TEXTURE);
            for (int orbit = 1; orbit <= SOLAR_SYSTEM_TEXTURES.length; orbit++) {
                planet(graphics, width, height, SOLAR_SYSTEM_TEXTURES[orbit - 1], 31 * orbit - 10, rotation * (5 - orbit) / 2);
            }
        } else if (solarSystem.getPath().equals("proxima_centauri")) {
            circle(graphics, width, height, 60, 0xFF008080);
            sun(graphics, width, height, BLUE_SUN_TEXTURE);
            planet(graphics, width, height, GLACIO_TEXTURE, 53, rotation);
        }
    }

    private static void line(GuiGraphicsExtractor graphics, float x, float y, float angleRad, int length, int color) {
        graphics.pose().pushMatrix();
        graphics.pose().translate(x, y);
        graphics.pose().rotate(angleRad);
        graphics.fill(0, 0, length, 1, color);
        graphics.pose().popMatrix();
    }

    private static void circle(GuiGraphicsExtractor graphics, int width, int height, int radius, int color) {
        int side = (int) Math.ceil(2.0 * radius * SIN_HALF_STEP);
        float cx = width * 0.5F;
        float cy = height * 0.5F;
        for (int i = 0; i < SIDES; i++) {
            line(graphics, cx + radius * CIRCLE_COS[i], cy + radius * CIRCLE_SIN[i], CIRCLE_ROT[i], side, color);
        }
    }

    private static void sun(GuiGraphicsExtractor graphics, int width, int height, Identifier tex) {
        graphics.blit(GuiPipeline.TEXTURED, tex, width / 2 - 8, height / 2 - 8, 0, 0, 16, 16, 16, 16);
    }

    private static void planet(GuiGraphicsExtractor graphics, int width, int height, Identifier tex, int distance, float degrees) {
        graphics.pose().pushMatrix();
        graphics.pose().translate(width / 2F, height / 2F);
        graphics.pose().rotate((float) Math.toRadians(degrees % 360));
        graphics.pose().translate(distance, 0);
        graphics.blit(GuiPipeline.TEXTURED, tex, 0, 0, 0, 0, 12, 12, 12, 12);
        graphics.pose().popMatrix();
    }

    private static Identifier texture(String name) {
        return Identifier.fromNamespaceAndPath("ad_astra", "textures/environment/" + name + ".png");
    }
}
