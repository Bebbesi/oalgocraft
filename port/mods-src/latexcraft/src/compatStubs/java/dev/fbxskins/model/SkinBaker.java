package dev.fbxskins.model;

import java.io.IOException;
import java.util.Collection;
import java.util.List;
import java.util.Map;

public final class SkinBaker {
    private SkinBaker() {
    }

    public static Result bake(byte[] bytes, ModelSettings settings, Images images, int maxTextureSize) throws IOException {
        throw new UnsupportedOperationException("compileOnly stub");
    }

    public interface Images {
        String locate(List<String> wanted);

        Collection<String> guessable();

        byte[] read(String key);

        String model();

        TextureData decode(byte[] bytes);

        byte[] encodePng(TextureData data) throws IOException;

        Map<String, Ready> cache();
    }

    public record Ready(byte[] png, boolean translucent) {
    }

    public record Look(String name, String image, byte[] embedded, int part) {
    }

    public record Result(
            SkinModel model,
            List<String> boneNames,
            List<Look> looks
    ) {
    }
}
