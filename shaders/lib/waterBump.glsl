const mat2 WATER_ROT_MAT = mat2(-0.737368878, -0.675490294, 0.675490294, -0.737368878);
const vec2 WATER_WAVE_INV_SIZE[3] = vec2[](
	vec2(1.0 / 48.0, 1.0 / 12.0),
	vec2(1.0 / 12.0, 1.0 / 48.0),
	vec2(1.0 / 32.0, 1.0 / 32.0)
);

float waterCaustics(vec3 worldPos, vec3 sunVec) {

	float sy = (sunVec.y >= 0.0 ? 1.0 : -1.0) * max(abs(sunVec.y), 0.05);
	vec3 projectedPos = worldPos - (sunVec / sy * worldPos.y);
	vec2 pos = projectedPos.xz;

	float movement = frameTimeCounter * 0.035 * WATER_WAVE_SPEED;

	float largeWaves = texture2D(noisetex, pos / 600.0).b;
 	float largeWavesCurved = pow(max(1.0 - pow(max(1.0 - largeWaves, 0.0), 2.5), 0.0), 4.5);

	float heightSum = 0.0;
	for (int i = 0; i < 3; i++){
		pos = WATER_ROT_MAT * pos;
		heightSum += pow(max(abs(abs(texture2D(noisetex, pos * WATER_WAVE_INV_SIZE[i] + largeWavesCurved * 0.5 + movement).b * 2.0 - 1.0) * 2.0 - 1.0), 1e-5), 1.0 + largeWavesCurved);
	}
	return exp((1.0 + 5.0 * sqrt(largeWavesCurved)) * (heightSum / 3.0 - 0.5));
}

float getWaterHeightmap(vec2 posxz, in float largeWaves, in float largeWavesCurved) {
	vec2 pos = posxz;

	float movement = frameTimeCounter * 0.035 * WATER_WAVE_SPEED;

	float heightSum = 0.0;
	for (int i = 0; i < 3; i++){
		pos = WATER_ROT_MAT * pos;
		heightSum += texture2D(noisetex, pos * WATER_WAVE_INV_SIZE[i] + largeWavesCurved * 0.5 + movement).b;
	}
	return (heightSum/4.5) * mix(0.3, 1.0, largeWavesCurved);
}

vec3 getWaveNormal(vec3 waterPos, vec3 playerpos, bool isLOD){

	float largeWaves = texture2D(noisetex, waterPos.xy / 600.0).b;
	float omt = max(1.0 - largeWaves, 0.0);
	float omt2 = omt * omt;
	float omc = max(1.0 - omt2, 0.0);
 	float largeWavesCurved = omc * omc * sqrt(omc);

	#ifdef HYPER_DETAILED_WAVES
		float deltaPos = 0.025;
 	#else
 		float deltaPos = mix(1.0, 0.15, largeWavesCurved);
 		// reduce high frequency detail as distance increases. reduces noise on waves. why have more details than pixels?
 		float range = min(length(playerpos) / (16.0 * 24.0), 3.0);
 		deltaPos += range;
	#endif

	vec2 coord = waterPos.xy;

	float h0 = getWaterHeightmap(coord, largeWaves, largeWavesCurved);
 	float h1 = getWaterHeightmap(coord + vec2(deltaPos,0.0), largeWaves,largeWavesCurved);
 	float h3 = getWaterHeightmap(coord + vec2(0.0,deltaPos), largeWaves,largeWavesCurved);

	float xDelta = (h1-h0)/deltaPos;
	float yDelta = (h3-h0)/deltaPos;

	float dSum = xDelta + yDelta;
	vec3 wave = safeNormalize(vec3(xDelta, yDelta, max(1.0 - dSum * dSum, 0.05)));

	return wave;
}