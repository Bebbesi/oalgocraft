package com.oalgocraft.neuraltex.nn;

import java.io.BufferedInputStream;
import java.io.DataInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.Collections;
import java.util.HashMap;
import java.util.Map;

/**
 * Loader for our RTX 5090-trained {@code ntr_v1.ntrw} binary neural texture reconstruction weights.
 */
public final class NtrWeights {
    public static final String RESOURCE_PATH = "/assets/oalgoneuraltex/models/ntr_v1.ntrw";
    private static final int MAGIC = 0x4E545257; // "NTRW"
    private static final int EXPECTED_VERSION = 1;

    public static final class Tensor {
        public final int[] shape;
        public final float[] data;

        public Tensor(int[] shape, float[] data) {
            this.shape = shape;
            this.data = data;
        }
    }

    private final Map<String, Tensor> tensors;
    private final int totalParameters;

    private NtrWeights(Map<String, Tensor> tensors, int totalParameters) {
        this.tensors = Collections.unmodifiableMap(tensors);
        this.totalParameters = totalParameters;
    }

    public Tensor require(String name) {
        Tensor t = tensors.get(name);
        if (t == null) {
            throw new IllegalStateException("Missing NTR weight tensor: " + name);
        }
        return t;
    }

    public int totalParameters() {
        return totalParameters;
    }

    public int tensorCount() {
        return tensors.size();
    }

    public static NtrWeights loadFromClasspath() throws IOException {
        try (InputStream is = NtrWeights.class.getResourceAsStream(RESOURCE_PATH)) {
            if (is == null) {
                throw new IOException("Bundled neural model weights not found at classpath:" + RESOURCE_PATH);
            }
            return load(is);
        }
    }

    public static NtrWeights load(InputStream is) throws IOException {
        DataInputStream dis = new DataInputStream(new BufferedInputStream(is, 65536));
        int magic = dis.readInt();
        if (magic != MAGIC) {
            throw new IOException(String.format("Invalid NTRW magic: 0x%08X", magic));
        }
        int version = dis.readInt();
        if (version != EXPECTED_VERSION) {
            throw new IOException("Unsupported NTRW version: " + version);
        }
        int count = dis.readInt();
        Map<String, Tensor> map = new HashMap<>(count * 2);
        int totalParams = 0;
        for (int i = 0; i < count; i++) {
            int nameLen = dis.readUnsignedShort();
            byte[] nb = new byte[nameLen];
            dis.readFully(nb);
            String name = new String(nb, StandardCharsets.UTF_8);

            int ndim = dis.readInt();
            int[] shape = new int[ndim];
            int size = 1;
            for (int d = 0; d < ndim; d++) {
                shape[d] = dis.readInt();
                size *= shape[d];
            }
            float[] data = new float[size];
            for (int k = 0; k < size; k++) {
                data[k] = dis.readFloat();
            }
            map.put(name, new Tensor(shape, data));
            totalParams += size;
        }
        return new NtrWeights(map, totalParams);
    }
}
