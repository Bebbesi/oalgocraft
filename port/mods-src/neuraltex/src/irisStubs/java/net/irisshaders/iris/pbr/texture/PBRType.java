package net.irisshaders.iris.pbr.texture;

public enum PBRType {
    NORMAL,
    SPECULAR;

    public String getSuffix() { return this == NORMAL ? "_n" : "_s"; }
}
