package dev.fbxskins.model;

import java.io.IOException;
import java.nio.file.Path;

public final class ModelSettings {
    public float scale;
    public float offsetY;
    public float rotateY;
    public float tilt;
    public String hideBody;

    public ModelSettings() {
    }

    public ModelSettings effective() {
        return this;
    }

    public static ModelSettings load(Path path) throws IOException {
        return new ModelSettings();
    }
}
