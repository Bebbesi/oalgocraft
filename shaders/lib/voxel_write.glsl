ivec3 GetVoxelIndex(const in vec3 playerPos) {
	vec3 cameraOffset = fract(cameraPosition);
	return ivec3(floor(playerPos + cameraOffset)) + ivec3(VoxelSize3 >> 1u);
}

void SetVoxelBlock(const in vec3 playerPos, const in uint blockId) {
	ivec3 voxelPos = GetVoxelIndex(playerPos);
	if (clamp(voxelPos, ivec3(0), ivec3(VoxelSize-1u)) != voxelPos) return;

	imageStore(imgVoxelMask, voxelPos, uvec4(blockId));
}

void PopulateShadowVoxel(const in vec3 playerPos, const in vec3 faceNormal) {
	const float lpvBound = float(VoxelSize >> 1u) + 2.0;
	if (any(greaterThan(abs(playerPos), vec3(lpvBound)))) return;

	uint voxelId = 0u;
	vec3 originPos = playerPos;
	bool isTerrain = (
		renderStage == MC_RENDER_STAGE_TERRAIN_SOLID || renderStage == MC_RENDER_STAGE_TERRAIN_TRANSLUCENT ||
		renderStage == MC_RENDER_STAGE_TERRAIN_CUTOUT || renderStage == MC_RENDER_STAGE_TERRAIN_CUTOUT_MIPPED
	);

	if (isTerrain) {
		voxelId = uint(max(mc_Entity.x + 0.5, 0.0));

		#ifdef IRIS_FEATURE_BLOCK_EMISSION_ATTRIBUTE
			// Skip co-located fluid geometry inside light-emitting blocks (BLOCK_WATER for waterlogged
			// portals/conduits/lanterns/flora, and BLOCK_SLIME for LatexCraft black/white/goo fluid-logged
			// bioluminescent underwater flora): Iris inherits the host block's light emission in at_midBlock.w
			// while tagging the fluid mesh as BLOCK_WATER (8) or BLOCK_SLIME (318), which would otherwise race
			// with or overwrite the glowing block in imgVoxelMask and strobe LPV lighting.
			if ((voxelId == uint(BLOCK_WATER) || voxelId == uint(BLOCK_SLIME)) && at_midBlock.w > 0.5) return;
			if (voxelId == 0u && at_midBlock.w > 0.5) voxelId = uint(BLOCK_LIGHT_1 + clamp(int(at_midBlock.w + 0.5), 1, 15) - 1);
		#endif

		if (voxelId == 0u) voxelId = 1u;

		if (dot(at_midBlock.xyz, at_midBlock.xyz) >= 0.01) {
			originPos += at_midBlock.xyz / 64.0;
		} else {
			float nLenSq = dot(faceNormal, faceNormal);
			if (nLenSq > 1e-8)
				originPos -= (faceNormal * inversesqrt(nLenSq)) * 0.02;
		}
	}
	
	#ifdef LPV_ENTITY_LIGHTS
		if (voxelId == 0u) {
			if (currentRenderedItemId > 1 && currentRenderedItemId < 1200) {
				if (entityId != ENTITY_ITEM_FRAME && entityId != ENTITY_PLAYER)
					voxelId = uint(currentRenderedItemId);
			}
			else if (renderStage == MC_RENDER_STAGE_BLOCK_ENTITIES) {
				if (blockEntityId > 1 && blockEntityId < 500)
					voxelId = uint(blockEntityId);
			}
			else if (renderStage == MC_RENDER_STAGE_ENTITIES && entityId > 0) {
				switch (entityId) {
					case ENTITY_BLAZE:
					case ENTITY_END_CRYSTAL:
					// case ENTITY_FIREBALL_SMALL:
					case ENTITY_GLOW_SQUID:
					case ENTITY_MAGMA_CUBE:
					case ENTITY_SPECTRAL_ARROW:
					case ENTITY_TNT:
						voxelId = uint(entityId);
						break;
				}
			}

			if (voxelId > 0u) {
				float nLenSq = dot(faceNormal, faceNormal);
				if (nLenSq > 1e-8)
					originPos -= (faceNormal * inversesqrt(nLenSq)) * 0.02;
			}
		}
	#endif

	if (voxelId == 1u && (renderStage == MC_RENDER_STAGE_BLOCK_ENTITIES || renderStage == MC_RENDER_STAGE_ENTITIES))
		return;

	if (voxelId > 0u)
		SetVoxelBlock(originPos, voxelId);
}