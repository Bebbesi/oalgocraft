package com.seibel.distanthorizons.core.file.fullDatafile.V2;

import com.seibel.distanthorizons.core.file.structure.ISaveStructure;
import com.seibel.distanthorizons.core.level.IDhLevel;
import java.io.File;

public class FullDataSourceProviderV2 {
    protected File saveDir;

    public FullDataSourceProviderV2(IDhLevel level, ISaveStructure saveStructure, File saveDirOverride) {
        this.saveDir = saveDirOverride;
    }
}
