package com.oalgocraft.client.adastra;

import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.GuiPipeline;
import net.minecraft.resources.Identifier;
import net.minecraft.util.Util;
import org.jspecify.annotations.Nullable;

/** The background of the planet menu of Ad Astra: a grid of diagonal lines, and the planets on their orbits. */
public final class PlanetsBackground {
    private static final String[] SOLAR_SYSTEM = {"mercury", "venus", "earth", "mars"};
    private static final int SIDES = 75;

    private PlanetsBackground() {}

    public static void draw(GuiGraphicsExtractor graphics, int width, int height, @Nullable Identifier solarSystem) {
        graphics.fill(0, 0, width, height, 0xFF000419);
        int diagonal = (int) Math.ceil(height * Math.sqrt(2));
        for (int x = -height; x <= width; x += 24) line(graphics, x, 0, Math.PI / 4, diagonal, 0xFF0F2559);
        for (int x = width + height; x >= 0; x -= 24) line(graphics, x, 0, Math.PI * 3 / 4, diagonal, 0xFF0F2559);
        if (solarSystem == null) return;

        float rotation = Util.getMillis() / 100F;
        if (solarSystem.getPath().equals("solar_system")) {
            for (int orbit = 1; orbit <= SOLAR_SYSTEM.length; orbit++) circle(graphics, width, height, 30 * orbit, 0xFF24327B);
            sun(graphics, width, height, "sun");
            for (int orbit = 1; orbit <= SOLAR_SYSTEM.length; orbit++) {
                planet(graphics, width, height, SOLAR_SYSTEM[orbit - 1], 31 * orbit - 10, rotation * (5 - orbit) / 2);
            }
        } else if (solarSystem.getPath().equals("proxima_centauri")) {
            circle(graphics, width, height, 60, 0xFF008080);
            sun(graphics, width, height, "blue_sun");
            planet(graphics, width, height, "glacio", 53, rotation);
        }
    }

    private static void line(GuiGraphicsExtractor graphics, float x, float y, double angle, int length, int color) {
        graphics.pose().pushMatrix();
        graphics.pose().translate(x, y);
        graphics.pose().rotate((float) angle);
        graphics.fill(0, 0, length, 1, color);
        graphics.pose().popMatrix();
    }

    private static void circle(GuiGraphicsExtractor graphics, int width, int height, int radius, int color) {
        int side = (int) Math.ceil(2 * radius * Math.sin(Math.PI / SIDES));
        for (int i = 0; i < SIDES; i++) {
            double angle = i * 2 * Math.PI / SIDES;
            line(graphics, (float) (width / 2F + radius * Math.cos(angle)), (float) (height / 2F + radius * Math.sin(angle)),
                    angle + Math.PI / 2 + Math.PI / SIDES, side, color);
        }
    }

    private static void sun(GuiGraphicsExtractor graphics, int width, int height, String name) {
        graphics.blit(GuiPipeline.TEXTURED, texture(name), width / 2 - 8, height / 2 - 8, 0, 0, 16, 16, 16, 16);
    }

    private static void planet(GuiGraphicsExtractor graphics, int width, int height, String name, int distance, float degrees) {
        graphics.pose().pushMatrix();
        graphics.pose().translate(width / 2F, height / 2F);
        graphics.pose().rotate((float) Math.toRadians(degrees % 360));
        graphics.pose().translate(distance, 0);
        graphics.blit(GuiPipeline.TEXTURED, texture(name), 0, 0, 0, 0, 12, 12, 12, 12);
        graphics.pose().popMatrix();
    }

    private static Identifier texture(String name) {
        return Identifier.fromNamespaceAndPath("ad_astra", "textures/environment/" + name + ".png");
    }
}
