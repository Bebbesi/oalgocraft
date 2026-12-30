// OalgoCraft-Bliss-Vulkan — Latex Dimension NaN-Proof Particle Fragment Shader
// Guarded variant of /dimensions/all_particles.fsh ensuring:
//  - All 3 render targets (colortex2, colortex9, colortex11) are cleanly initialized on Vulkan/SPIR-V
//  - Zero NaN/Inf/black-box artifacts on DustParticleOptions, NightGooRainFx orbs, and glow trails
//  - Gentle self-luminous ambient sheen floor so rose/pearl nighttime goo orbs read vividly at night

#include "/lib/settings.glsl"
#include "/lib/util.glsl"
#include "/lib/res_params.glsl"

in vec4 lmtexcoord;
in vec4 color;

#ifdef OVERWORLD_SHADER
	const bool shadowHardwareFiltering = true;
	uniform sampler2DShadow shadow;

	#ifdef TRANSLUCENT_COLORED_SHADOWS
		uniform sampler2D shadowcolor0;
		uniform sampler2DShadow shadowtex0;
		uniform sampler2DShadow shadowtex1;
	#endif

	flat in vec3 WsunVec;
	flat in vec3 averageSkyCol_Clouds;
	flat in vec4 lightCol;
#endif

uniform int renderStage;
uniform int isEyeInWater;

uniform sampler2D texture;
uniform sampler2D colortex4;
uniform sampler2D noisetex;

#ifdef IS_LPV_ENABLED
	uniform usampler1D texBlockData;
	uniform sampler3D texLpv1;
	uniform sampler3D texLpv2;
#endif

uniform int frameCounter;
uniform float frameTimeCounter;
#include "/lib/Shadow_Params.glsl"

uniform vec2 texelSize;
uniform ivec2 eyeBrightnessSmooth;
uniform float rainStrength;
uniform float waterEnteredAltitude;
uniform float nightVision;
uniform float sunElevation;

flat in float HELD_ITEM_BRIGHTNESS;

#include "/lib/projections.glsl"

#ifdef OVERWORLD_SHADER
	uniform int worldTime;
	uniform int worldDay;

	flat in vec4 dailyWeatherParams0;
	flat in vec4 dailyWeatherParams1;

	#define CLOUDSHADOWSONLY
	#include "/lib/volumetricClouds.glsl"
#endif

#ifdef IS_LPV_ENABLED
	uniform int heldItemId;
	uniform int heldItemId2;

	#include "/lib/hsv.glsl"
	#include "/lib/lpv_common.glsl"
	#include "/lib/lpv_render.glsl"
#endif

#include "/lib/diffuse_lighting.glsl"
#include "/lib/sky_gradient.glsl"

uniform int framemod8;
#include "/lib/TAA_jitter.glsl"

#ifdef OVERWORLD_SHADER
	float ComputeShadowMap(inout vec3 directLightColor, vec3 playerPos, float maxDistFade) {
		vec3 projectedShadowPosition = toShadowSpaceProjected(playerPos);

		float distortFactor = 1.0;
		#ifdef DISTORT_SHADOWMAP
			distortFactor = calcDistort(projectedShadowPosition.xy);
			projectedShadowPosition.xy *= distortFactor;
		#endif

		projectedShadowPosition = projectedShadowPosition * vec3(0.5, 0.5, 0.5 / 6.0) + vec3(0.5);

		#ifdef LPV_SHADOWS
			projectedShadowPosition.xy *= 0.8;
		#endif

		if (any(lessThan(projectedShadowPosition.xy, vec2(0.0)))
				|| any(greaterThan(projectedShadowPosition.xy, vec2(1.0)))
				|| projectedShadowPosition.z <= 0.0
				|| projectedShadowPosition.z >= 1.0) {
			return 1.0;
		}

		float shadowmap = 0.0;
		vec3 translucentTint = vec3(0.0);

		#ifdef TRANSLUCENT_COLORED_SHADOWS
			float opaqueShadow = shadow2D(shadowtex0, projectedShadowPosition).x;
			float opaqueShadowT = shadow2D(shadowtex1, projectedShadowPosition).x;
			vec4 translucentShadow = texture2D(shadowcolor0, projectedShadowPosition.xy);

			float clampedAlpha = clamp(translucentShadow.a, 0.0, 1.0);
			float shadowAlpha = pow(max(clampedAlpha * (2.0 - clampedAlpha), 0.0), 5.0);
			translucentShadow.rgb = normalize(translucentShadow.rgb * translucentShadow.rgb + 0.0001) * (1.0 - shadowAlpha);

			shadowmap += mix(opaqueShadowT, 1.0, opaqueShadow);
			translucentTint += mix(translucentShadow.rgb, vec3(1.0), opaqueShadow);
			directLightColor *= mix(vec3(1.0), translucentTint.rgb, maxDistFade);
		#else
			shadowmap += shadow2D(shadow, projectedShadowPosition).x;
		#endif

		return clamp(shadowmap, 0.0, 1.0);
	}
#endif

uniform float near;
uniform vec3 eyePosition;

/* RENDERTARGETS:2,9,11 */

void main() {
	// Always initialize all 3 Vulkan render targets cleanly (prevents colortex9/11 undefined garbage)
	gl_FragData[0] = vec4(0.0);
	gl_FragData[1] = vec4(0.0);
	gl_FragData[2] = vec4(0.0);

	vec4 TEXTURE = texture2D(texture, lmtexcoord.xy) * color;
	if (TEXTURE.a < 0.004) {
		discard;
	}

	vec2 tempOffset = offsets[framemod8];
	vec3 viewPos = toScreenSpace(gl_FragCoord.xyz * vec3(texelSize / RENDER_SCALE, 1.0) - vec3(vec2(tempOffset) * texelSize * 0.5, 0.0));
	vec3 feetPlayerPos = mat3(gbufferModelViewInverse) * viewPos;
	vec3 worldPos = feetPlayerPos + cameraPosition;

	#ifdef WhiteWorld
		TEXTURE.rgb = vec3(0.5);
	#endif

	vec3 Albedo = toLinear(max(TEXTURE.rgb, vec3(0.0)));
	vec2 lightmap = clamp(lmtexcoord.zw, 0.0, 1.0);

	#if defined Hand_Held_lights && !defined LPV_ENABLED
		#ifdef IS_IRIS
			vec3 playerCamPos = eyePosition;
		#else
			vec3 playerCamPos = cameraPosition;
		#endif
		if (HELD_ITEM_BRIGHTNESS > 0.0) {
			float pointLight = clamp(1.0 - (length(worldPos - playerCamPos) - 1.0) / HANDHELD_LIGHT_RANGE, 0.0, 1.0);
			lightmap.x = mix(lightmap.x, HELD_ITEM_BRIGHTNESS, pointLight * pointLight);
		}
	#endif

	gl_FragData[0].a = clamp(TEXTURE.a, 0.0, 1.0);

	vec3 Direct_lighting = vec3(0.0);
	vec3 directLightColor = vec3(0.0);
	vec3 Indirect_lighting = vec3(0.0);
	vec3 AmbientLightColor = vec3(0.0);
	vec3 Torch_Color = vec3(TORCH_R, TORCH_G, TORCH_B);
	vec3 MinimumLightColor = vec3(1.0);

	if (lightmap.x >= 0.9) Torch_Color *= LIT_PARTICLE_BRIGHTNESS;

	#ifdef OVERWORLD_SHADER
		directLightColor = max(lightCol.rgb, vec3(0.0)) / 2400.0;
		AmbientLightColor = max(averageSkyCol_Clouds, vec3(0.0)) / 900.0;

		#ifdef USE_CUSTOM_DIFFUSE_LIGHTING_COLORS
			directLightColor = luma(directLightColor) * vec3(DIRECTLIGHT_DIFFUSE_R, DIRECTLIGHT_DIFFUSE_G, DIRECTLIGHT_DIFFUSE_B);
			AmbientLightColor = luma(AmbientLightColor) * vec3(INDIRECTLIGHT_DIFFUSE_R, INDIRECTLIGHT_DIFFUSE_G, INDIRECTLIGHT_DIFFUSE_B);
		#endif

		vec3 shadowPlayerPos = toWorldSpace(viewPos);
		float shadowMapFalloff = smoothstep(0.0, 1.0, min(max(1.0 - length(shadowPlayerPos) / (shadowDistance + 16.0), 0.0) * 5.0, 1.0));
		float shadowMapFalloff2 = smoothstep(0.0, 1.0, min(max(1.0 - length(shadowPlayerPos) / (shadowDistance + 11.0), 0.0) * 5.0, 1.0));
		float LM_shadowMapFallback = min(max(lightmap.y - 0.8, 0.0) * 25.0, 1.0);

		float Shadows = ComputeShadowMap(directLightColor, shadowPlayerPos, shadowMapFalloff);
		Shadows *= mix(LM_shadowMapFallback, 1.0, shadowMapFalloff2);
		Shadows *= clamp(GetCloudShadow(worldPos, WsunVec), 0.0, 1.0);
		float eyeSkyFactor = smoothstep(0.04, 0.34, clamp(eyeBrightnessSmooth.y / 240.0, 0.0, 1.0));
		float fragCaveMask = 1.0 - smoothstep(0.02, 0.28, lightmap.y);
		float caveUnderground = (1.0 - eyeSkyFactor) * fragCaveMask;
		if (isEyeInWater != 1 && caveUnderground > 1e-4) {
			float llfRawP = clamp(eyeBrightnessSmooth.y / 240.0 + lightmap.y, 0.0, 1.0);
			Shadows *= mix(1.0, llfRawP * llfRawP, caveUnderground);
		}

		if (isEyeInWater == 1) {
			float distanceFromWaterSurface = max(-(feetPlayerPos.y + (cameraPosition.y - waterEnteredAltitude)), 0.0);
			vec3 latexWaterEpsilon = vec3(Water_Absorb_R * 0.26, Water_Absorb_G * 0.48, Water_Absorb_B * 0.62);
			directLightColor *= exp(-latexWaterEpsilon * 0.72 * distanceFromWaterSurface);
		}
		Direct_lighting = directLightColor * Shadows;

		#ifdef IS_IRIS
			AmbientLightColor *= 2.5;
		#else
			AmbientLightColor *= 0.5;
		#endif

		Indirect_lighting = doIndirectLighting(AmbientLightColor, MinimumLightColor, lightmap.y);
	#endif

	#ifdef IS_LPV_ENABLED
		vec3 lpvPos = GetLpvPosition(feetPlayerPos);
	#else
		const vec3 lpvPos = vec3(0.0);
	#endif

	Indirect_lighting += doBlockLightLighting(Torch_Color, lightmap.x, feetPlayerPos, lpvPos, mat3(gbufferModelViewInverse) * vec3(0.0, 1.0, 0.0));

	// Gentle luminous twilight & deep-cavern sheen floor so goo-orb rain, geode spores, crystal sparkles & molten embers gleam cleanly
	float nightBoost = 1.0 - smoothstep(-0.06, 0.18, sunElevation);
	float cavernBoost = (1.0 - smoothstep(0.04, 0.34, clamp(eyeBrightnessSmooth.y / 240.0, 0.0, 1.0))) * (1.0 - smoothstep(0.02, 0.28, lightmap.y));
	float deepCavernBoost = mix(0.65, 0.88, 1.0 - smoothstep(16.0, 48.0, worldPos.y));
	float glowBoost = max(nightBoost, cavernBoost * deepCavernBoost);
	float chroma = max(Albedo.r, max(Albedo.g, Albedo.b)) - min(Albedo.r, min(Albedo.g, Albedo.b));
	vec3 twilightSheen = Albedo * (0.08 + 0.34 * glowBoost * clamp(chroma * 1.4 + luma(Albedo) * 0.5, 0.0, 1.0));

	vec3 litColor = (Indirect_lighting + Direct_lighting) * Albedo + twilightSheen;

	// World-border distance fade preserved from Bliss all_particles.fsh
	if (TEXTURE.a < 0.7 && TEXTURE.a > 0.2) {
		float fade = clamp(1.0 - length(feetPlayerPos) / 100.0, 0.0, 1.0);
		litColor *= fade;
		gl_FragData[0].a *= fade;
	}

	litColor *= 0.1;
	if (any(isnan(litColor)) || any(isinf(litColor))) {
		litColor = vec3(0.0);
	}
	gl_FragData[0].rgb = clamp(litColor, 0.0, 65000.0);
}
