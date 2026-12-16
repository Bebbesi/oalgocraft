// How far light propagates (block, sky)
const vec2 LpvBlockSkyRange = vec2(LPV_BLOCKLIGHT_SCALE, 24.0);

const uint LpvSize = 1u << LPV_SIZE;
const uvec3 LpvSize3 = uvec3(LpvSize);

vec3 GetLpvPosition(const in vec3 playerPos) {
	vec3 cameraOffset = fract(cameraPosition);
	return playerPos + cameraOffset + vec3(LpvSize3 >> 1u);
}
