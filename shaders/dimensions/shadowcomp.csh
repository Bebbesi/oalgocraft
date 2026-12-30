#define RENDER_SHADOWCOMP

layout (local_size_x = 8, local_size_y = 8, local_size_z = 8) in;

#if LPV_SIZE == 8
	const ivec3 workGroups = ivec3(32, 32, 32);
#elif LPV_SIZE == 7
	const ivec3 workGroups = ivec3(16, 16, 16);
#elif LPV_SIZE == 6
	const ivec3 workGroups = ivec3(8, 8, 8);
#endif

#ifdef IS_LPV_ENABLED
	shared vec4 lpvSharedData[10*10*10];
	shared uint voxelSharedData[10*10*10];

	const vec2 LpvBlockSkyFalloff = vec2(0.96, 0.96);
	const ivec3 lpvFlatten = ivec3(1, 10, 100);

	uniform vec3 cameraPosition;
	uniform vec3 previousCameraPosition;
	uniform int frameCounter;

	#include "/lib/hsv.glsl"
	#include "/lib/util.glsl"
	#include "/lib/blocks.glsl"
	#include "/lib/lpv_common.glsl"
	#include "/lib/lpv_blocks.glsl"
	#include "/lib/lpv_buffer.glsl"
	#include "/lib/voxel_common.glsl"

	#ifdef LPV_SHADOWS
		#include "/lib/cube/lightData.glsl"
		shared uint lightSharedData[10*10*10];
		shared vec3 shActiveLightPos[LPV_SHADOWS_LIGHT_COUNT];
		shared uint shActiveLightCount;
		uniform usampler1D texCloseLights;
	#endif

	int sumOf(ivec3 vec) {return vec.x + vec.y + vec.z;}

	int getSharedIndex(ivec3 pos) {
		return sumOf(pos * lpvFlatten);
	}

	vec4 GetLpvValue(in ivec3 texCoord) {
		if (clamp(texCoord, ivec3(0), ivec3(LpvSize) - 1) != texCoord) return vec4(0.0);

		vec4 lpvSample = (frameCounter % 2) == 0 ? imageLoad(imgLpv2, texCoord) : imageLoad(imgLpv1, texCoord);
		if (dot(lpvSample, vec4(1.0)) <= 1e-6) return vec4(0.0);

		vec4 hsv_sky = vec4(RgbToHsv(lpvSample.rgb), lpvSample.a);
		hsv_sky.zw = exp2(hsv_sky.zw * LpvBlockSkyRange) - 1.0;
		lpvSample = vec4(HsvToRgb(hsv_sky.xyz), hsv_sky.w);

		return lpvSample;
	}
    
	uint GetVoxelBlock(const in ivec3 voxelPos) {
		if (clamp(voxelPos, ivec3(0), ivec3(VoxelSize3-1u)) != voxelPos)
			return BLOCK_EMPTY;
		return imageLoad(imgVoxelMask, voxelPos).r;
	}

	void PopulateSharedIndex(const in ivec3 imgCoordOffset, const in ivec3 workGroupOffset, const in uint i) {
		uint iz = i / 100u;
		uint irem = i - iz * 100u;
		uint iy = irem / 10u;
		uint ix = irem - iy * 10u;
		ivec3 pos = workGroupOffset + ivec3(int(ix), int(iy), int(iz));

		lpvSharedData[i] = GetLpvValue(imgCoordOffset + pos);
		voxelSharedData[i] = GetVoxelBlock(pos);
		#ifdef LPV_SHADOWS
			lightSharedData[i] = 0u;
			vec3 posF = vec3(pos);
			for (uint l = 0u; l < shActiveLightCount; l++) {
				vec3 ld = posF - shActiveLightPos[l];
				if (dot(ld, ld) < 2.25) {
					lightSharedData[i] = 1u;
					break;
				}
			}
		#endif
	}

	vec4 sampleShared(ivec3 pos, int mask_index) {
		int shared_index = getSharedIndex(pos + 1);
		vec4 sharedVal = lpvSharedData[shared_index];
		if (dot(sharedVal, vec4(1.0)) <= 1e-6) return vec4(0.0);

		uint mask = 0xFFFFu;
		uint blockId = voxelSharedData[shared_index];
        
		if (blockId > 0u && blockId != uint(BLOCK_EMPTY)) {
			uvec2 blockData = imageLoad(imgBlockData, int(blockId)).rg;
			mask = (blockData.g >> 24u) & 0xFFFFu;
		}

		return sharedVal * float((mask >> uint(mask_index)) & 1u);
	}

	vec4 mixNeighbours(const in ivec3 fragCoord, const in uint mask) {
		uvec3 m1 = (uvec3(mask) >> uvec3(0u, 2u, 4u)) & uvec3(1u);
		uvec3 m2 = (uvec3(mask) >> uvec3(1u, 3u, 5u)) & uvec3(1u);

		vec4 sX1 = m1.x != 0u ? sampleShared(fragCoord + ivec3(-1,  0,  0), 1) : vec4(0.0);
		vec4 sX2 = m2.x != 0u ? sampleShared(fragCoord + ivec3( 1,  0,  0), 0) : vec4(0.0);
		vec4 sY1 = m1.y != 0u ? sampleShared(fragCoord + ivec3( 0, -1,  0), 3) : vec4(0.0);
		vec4 sY2 = m2.y != 0u ? sampleShared(fragCoord + ivec3( 0,  1,  0), 2) : vec4(0.0);
		vec4 sZ1 = m1.z != 0u ? sampleShared(fragCoord + ivec3( 0,  0, -1), 5) : vec4(0.0);
		vec4 sZ2 = m2.z != 0u ? sampleShared(fragCoord + ivec3( 0,  0,  1), 4) : vec4(0.0);

		const vec4 avgFalloff = (1.0/6.0) * LpvBlockSkyFalloff.xxxy;
		return (sX1 + sX2 + sY1 + sY2 + sZ1 + sZ2) * avgFalloff;
	}
#endif

////////////////////////////// VOID MAIN //////////////////////////////

void main() {
	#ifdef IS_LPV_ENABLED
		uvec3 chunkPos = gl_WorkGroupID * gl_WorkGroupSize;
		if (any(greaterThanEqual(chunkPos, LpvSize3))) return;

		ivec3 imgCoordOffset = ivec3(floor(cameraPosition) - floor(previousCameraPosition));
		ivec3 workGroupOffset = ivec3(gl_WorkGroupID * gl_WorkGroupSize) - 1;

		#ifdef LPV_SHADOWS
			if (gl_LocalInvocationIndex == 0u) {
				uint activeCount = 0u;
				vec3 wgMin = vec3(workGroupOffset);
				vec3 wgMax = vec3(workGroupOffset + ivec3(9));
				float lpvHalf = float(int(LpvSize >> 1u) - 15);
				for (int l = 0; l < LPV_SHADOWS_LIGHT_COUNT; l++) {
					float dist; ivec3 lpos; uint id;
					if (getLightData(texelFetch(texCloseLights, l, 0).r, dist, lpos, id)) {
						if (dist < 13.0) {
							vec3 center = vec3(lpos) + lpvHalf;
							vec3 d = center - clamp(center, wgMin, wgMax);
							if (dot(d, d) < 2.25) {
								shActiveLightPos[activeCount++] = center;
							}
						}
					} else {
						break;
					}
				}
				shActiveLightCount = activeCount;
			}
			memoryBarrierShared();
			barrier();
		#endif

		// Pre-populate shared-memory buffer for improved sampling performance
		uint i = uint(gl_LocalInvocationIndex) * 2u;
		if (i < 1000u) {
			PopulateSharedIndex(imgCoordOffset, workGroupOffset, i);
			PopulateSharedIndex(imgCoordOffset, workGroupOffset, i + 1u);
		}

		memoryBarrierShared();
		barrier();

		// Exit early if outside LPV buffer size
		ivec3 imgCoord = ivec3(gl_GlobalInvocationID);
		if (any(greaterThanEqual(imgCoord, ivec3(LpvSize3)))) return;

		vec4 lightValue = vec4(0.0);
		vec3 lightColor = vec3(0.0);
		vec3 tintColor = vec3(1.0);
		float lightRange = 0.0;
		uint mixMask = 0xFFFFu;
    
		// Decode light data for current voxel
		int index = getSharedIndex(ivec3(gl_LocalInvocationID) + 1);
		uint blockId = voxelSharedData[index];

		if (blockId > 0u) {
			uvec2 blockData = imageLoad(imgBlockData, int(blockId)).rg;
			vec4 lightColorRange = unpackUnorm4x8(blockData.r);
			lightRange = lightColorRange.a * 255.0;
			if (lightRange > 0.0) {
				lightColor = srgbToLinear(lightColorRange.rgb);
			}
			vec4 tintColorMask = unpackUnorm4x8(blockData.g);
			tintColor = (all(equal(tintColorMask.rgb, vec3(1.0))) || all(equal(tintColorMask.rgb, vec3(0.0))))
				? tintColorMask.rgb
				: srgbToLinear(tintColorMask.rgb);
			mixMask = (blockData.g >> 24u) & 0xFFFFu;
		}

		// Mix neighbor voxel light values
		if (any(greaterThan(tintColor, vec3(0.0)))) {
			vec4 lightMixed = mixNeighbours(ivec3(gl_LocalInvocationID), mixMask);
			lightMixed.rgb *= tintColor;
			lightValue += lightMixed;
		}

		// Add light for current voxel
		if (lightRange > 0.0) {
			vec3 hsv = RgbToHsv(lightColor);
			hsv.z = exp2(lightRange) - 1.0;
			#ifdef LPV_SHADOWS
				if (lightSharedData[index] != 0u) hsv.z *= LPV_SHADOWS_LIGHT_MULT;
			#endif
			lightValue.rgb += HsvToRgb(hsv);
		}

		// Convert back to linear RGB space
		if (dot(lightValue, vec4(1.0)) > 1e-6) {
			vec4 hsv_sky = vec4(RgbToHsv(lightValue.rgb), lightValue.a);
			hsv_sky.zw = log2(max(hsv_sky.zw, vec2(0.0)) + 1.0) / LpvBlockSkyRange;
			lightValue = vec4(HsvToRgb(hsv_sky.xyz), hsv_sky.w);
		} else {
			lightValue = vec4(0.0);
		}

		// Store final value
		if (frameCounter % 2 == 0)
			imageStore(imgLpv1, imgCoord, lightValue);
		else
			imageStore(imgLpv2, imgCoord, lightValue);
	#endif
}
