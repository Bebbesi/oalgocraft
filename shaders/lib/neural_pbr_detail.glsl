// ============================================================================
// OalgoCraft NeuralTex 256x PBR + Bliss Vulkan Shader Integration Library
// - GPU Mathematical Seamless Sub-Texel Micro-Detail (0..16m)
// - Dynamic Distance-Based Mip LOD Biasing (sharp 256x near, light far)
// - Upgraded Binary-Refined POM + Tangent-Space POM Self-Shadowing
// - Distant Horizons Triplanar Seamless Micro-Detail & LabPBR Specular
// ============================================================================

float neuralHash31(vec3 p) {
	p = fract(p * 0.1031);
	p += dot(p, p.yzx + 33.33);
	return fract((p.x + p.y) * p.z);
}

float neuralValueNoise3D(vec3 p) {
	vec3 i = floor(p);
	vec3 f = fract(p);
	f = f * f * (3.0 - 2.0 * f);

	float n000 = neuralHash31(i + vec3(0.0, 0.0, 0.0));
	float n100 = neuralHash31(i + vec3(1.0, 0.0, 0.0));
	float n010 = neuralHash31(i + vec3(0.0, 1.0, 0.0));
	float n110 = neuralHash31(i + vec3(1.0, 1.0, 0.0));
	float n001 = neuralHash31(i + vec3(0.0, 0.0, 1.0));
	float n101 = neuralHash31(i + vec3(1.0, 0.0, 1.0));
	float n011 = neuralHash31(i + vec3(0.0, 1.0, 1.0));
	float n111 = neuralHash31(i + vec3(1.0, 1.0, 1.0));

	float nx00 = mix(n000, n100, f.x);
	float nx10 = mix(n010, n110, f.x);
	float nx01 = mix(n001, n101, f.x);
	float nx11 = mix(n011, n111, f.x);
	float nxy0 = mix(nx00, nx10, f.y);
	float nxy1 = mix(nx01, nx11, f.y);
	return mix(nxy0, nxy1, f.z);
}

float neuralFbm3D(vec3 p) {
	float v = 0.0;
	float a = 0.52;
	v += neuralValueNoise3D(p) * a; p = p * 2.07 + vec3(13.1, 7.7, 19.3); a *= 0.5;
	v += neuralValueNoise3D(p) * a; p = p * 2.09 + vec3(5.3, 17.9, 11.1); a *= 0.5;
	v += neuralValueNoise3D(p) * a;
	return v / 0.91;
}

// Dynamic distance-adaptive texture LOD bias:
// - Close (0..14m): sharper negative bias reveals full 256x256 micro-detail
// - Far  (28..120m): positive bias dynamically downscales mip level to save bandwidth & prevent aliasing
float neuralDynamicLodBias(float dist, float baseBias) {
	#ifdef DYNAMIC_LOD_BIAS
		float nearSharp = mix(-0.55, 0.0, smoothstep(4.0, 16.0, dist));
		float farDownscale = smoothstep(26.0, 118.0, dist) * 1.85;
		return baseBias + nearSharp + farDownscale;
	#else
		return baseBias;
	#endif
}

// Close-up sub-texel seamless micro-normal perturbation in tangent space (fades cleanly to 0 by 14m)
vec3 neuralApplyMicroDetailNormal(vec3 tangentNormal, vec3 worldPos, float dist, float roughnessMask) {
	#ifdef NEURAL_MICRO_DETAIL
		float fade = 1.0 - smoothstep(4.0, 15.0, dist);
		if (fade <= 0.001) return tangentNormal;
		vec3 wp = worldPos * 14.0;
		float eps = 0.08;
		float h0 = neuralFbm3D(wp);
		float hx = neuralFbm3D(wp + vec3(eps, 0.0, 0.0)) - h0;
		float hy = neuralFbm3D(wp + vec3(0.0, eps, 0.0)) - h0;
		float hz = neuralFbm3D(wp + vec3(0.0, 0.0, eps)) - h0;
		vec2 microGrad = vec2(hx + hz * 0.65, hy + hz * 0.65);
		float strength = 0.16 * fade * clamp(roughnessMask, 0.02, 1.0);
		vec3 perturbed = normalize(vec3(tangentNormal.xy + microGrad * strength, max(tangentNormal.z, 0.15)));
		return perturbed;
	#else
		return tangentNormal;
	#endif
}

// Distant Horizons world-space seamless triplanar micro-albedo + normal perturbation + LabPBR specular
void neuralApplyDhMicroDetail(
	inout vec3 albedo,
	inout vec3 worldNormal,
	out vec2 dhSpecularRG,
	vec3 worldPos,
	float viewDist,
	int dhMatId,
	float rainFactor,
	float skyLightmap
) {
	float fade = 1.0 - smoothstep(48.0, float(NOISE_DROPOFF), viewDist);
	float detailVal = 0.5;
	if (fade > 0.005) {
		float scale = mix(2.2, 0.45, smoothstep(64.0, 384.0, viewDist));
		vec3 p = worldPos * scale;
		detailVal = neuralFbm3D(p);
		float ridge = 1.0 - abs(neuralValueNoise3D(p * 1.9 + vec3(4.2)) * 2.0 - 1.0);

		// Subtle world-space geological micro-variation matching close-up 256x mathematical stone/grass/snow
		float shift = ((detailVal - 0.5) * 0.16 + (ridge - 0.5) * 0.10) * fade;
		albedo = clamp(albedo * (1.0 + shift), 0.0, 1.0);

		// Perturb DH world normal slightly so directional sunlight & clouds reveal terrain relief
		float eps = 0.18;
		vec3 grad = vec3(
			neuralValueNoise3D(p + vec3(eps, 0.0, 0.0)) - detailVal,
			neuralValueNoise3D(p + vec3(0.0, eps, 0.0)) - detailVal,
			neuralValueNoise3D(p + vec3(0.0, 0.0, eps)) - detailVal
		);
		// Project gradient onto tangent plane of worldNormal
		grad -= worldNormal * dot(grad, worldNormal);
		worldNormal = normalize(worldNormal + grad * (0.28 * fade));
	}

	// Material-aware LabPBR smoothness (R) and F0 (G) for Distant Horizons reflections!
	float smoothness = 0.14 + 0.12 * detailVal;
	float f0 = 0.04;
	if (dhMatId == DH_BLOCK_SNOW) {
		smoothness = 0.28 + 0.18 * detailVal;
		f0 = 0.04;
	} else if (dhMatId == DH_BLOCK_LEAVES || dhMatId == DH_BLOCK_GRASS) {
		smoothness = 0.16 + 0.08 * detailVal;
		f0 = 0.035;
	} else if (dhMatId == DH_BLOCK_WATER) {
		smoothness = 0.92;
		f0 = 0.025;
	}
	// Wetness boost during rain on sky-exposed DH terrain
	float wet = clamp(rainFactor * skyLightmap * clamp(worldNormal.y * 0.5 + 0.5, 0.0, 1.0), 0.0, 1.0);
	smoothness = max(smoothness, mix(smoothness, 0.78, wet * 0.7));
	dhSpecularRG = vec2(clamp(smoothness, 0.02, 0.98), clamp(f0, 0.02, 0.25));
}
