// OalgoCraft-Bliss-Vulkan — Latex Dimension Calibrated Bloom & Tonemap Pass (composite12.fsh)
// Exact DRAWBUFFERS:7 parity with /dimensions/composite11.fsh, adding a chroma-preserving
// soft-knee bloom limiter so bioluminescent reefs, crystals, emissive spire tips, molten
// black latex veins, and glowing creatures bloom richly with zero neon blowout or white-out.

#include "/lib/settings.glsl"
#include "/lib/res_params.glsl"

flat in vec4 exposure;
flat in vec2 rodExposureDepth;
in vec2 texcoord;

const bool colortex5MipmapEnabled = true;
uniform sampler2D colortex5;
uniform sampler2D colortex3;
uniform sampler2D colortex7;
uniform sampler2D colortex9;
uniform sampler2D depthtex0;
uniform sampler2D depthtex1;
uniform sampler2D noisetex;
uniform vec2 texelSize;

uniform ivec2 eyeBrightnessSmooth;
uniform float viewWidth;
uniform float viewHeight;
uniform float frameTimeCounter;
uniform int frameCounter;
uniform int isEyeInWater;
uniform float near;
uniform float aspectRatio;
uniform float far;
uniform float rainStrength;
uniform float screenBrightness;
uniform vec4 Moon_Weather_properties;
uniform int hideGUI;

uniform int framemod8;
#include "/lib/TAA_jitter.glsl"

uniform mat4 gbufferModelViewInverse;
uniform mat4 gbufferProjectionInverse;
vec4 Weather_properties;

#include "/lib/tonemaps.glsl"
#include "/lib/color_dither.glsl"
#include "/lib/bokeh.glsl"

float cdist(vec2 coord) {
	return max(abs(coord.s - 0.5), abs(coord.t - 0.5)) * 2.0;
}

float blueNoise() {
	return fract(texelFetch(noisetex, ivec2(gl_FragCoord.xy) % 512, 0).a + 1.0 / 1.6180339887 * frameCounter);
}

float ld(float depth) {
	return (2.0 * near) / (far + near - depth * (far - near));
}

#ifdef DISTANT_HORIZONS
	uniform sampler2D dhDepthTex;
#endif
uniform float dhNearPlane;
uniform float dhFarPlane;

float linearizeDepthFast(const in float depth, const in float near, const in float far) {
	return (near * far) / (depth * (near - far) + far);
}

const float BLOOM_WEIGHT_SUM = 1.0 + 1.0/2.0 + 1.0/3.0 + 1.0/5.5 + 1.0/8.0 + 1.0/10.0 + 1.0/12.0;

const mat3 ACESInputMat =
mat3(0.59719, 0.35458, 0.04823,
	0.07600, 0.90834, 0.01566,
	0.02840, 0.13383, 0.83777
);

// ODT_SAT => XYZ => D60_2_D65 => sRGB
const mat3 ACESOutputMat =
mat3( 1.60475, -0.53108, -0.07367,
	-0.10208,  1.10813, -0.00605,
	-0.00327, -0.07276,  1.07602
);

vec3 LinearTosRGB(in vec3 color) {
	vec3 x = color * 12.92f;
	vec3 y = 1.055f * pow(clamp(color, 0.0, 1.0), vec3(1.0f / 2.4f)) - 0.055f;

	vec3 clr = color;
	clr.r = color.r < 0.0031308f ? x.r : y.r;
	clr.g = color.g < 0.0031308f ? x.g : y.g;
	clr.b = color.b < 0.0031308f ? x.b : y.b;

	return clr;
}

uniform sampler2D colortex6;

// Chroma-preserving soft-knee HDR bloom limiter: keeps cyan/violet/crimson bioluminescence
// and molten lava halos luscious and crisp without blowing out in dark caverns or deep oceans.
vec3 latexCalibrateBloom(vec3 rawBloom, float exposureScalar, bool underwater) {
	vec3 safeBloom = max(rawBloom, vec3(0.0));
	float bLuma = dot(safeBloom, vec3(0.2126, 0.7152, 0.0722));
	if (bLuma <= 1e-6) {
		return vec3(0.0);
	}
	float maxC = max(safeBloom.r, max(safeBloom.g, safeBloom.b));
	float minC = min(safeBloom.r, min(safeBloom.g, safeBloom.b));
	float chromaRatio = clamp((maxC - minC) / max(maxC, 1e-5), 0.0, 1.0);

	// Soft-knee compression prevents extreme emissive spikes from turning into flat white washout
	float kneeFactor = 1.0 / (1.0 + bLuma * (underwater ? 0.42 : 0.34));
	// Gently rein in bloom amplification when auto-exposure ramps high in dark abysses/caverns
	float darkAdaptGuard = 1.0 / (1.0 + max(exposureScalar - 1.15, 0.0) * 0.24);
	// Preserve jewel-toned saturation on chromatic bioluminescence
	vec3 chromaPreserved = mix(vec3(bLuma), safeBloom, mix(1.0, 1.10, chromaRatio));
	return max(chromaPreserved * kneeFactor * darkAdaptGuard, vec3(0.0));
}

void main() {
  /* DRAWBUFFERS:7 */
	Weather_properties = Moon_Weather_properties;

	float vignette = (1.5 - dot(texcoord - 0.5, texcoord - 0.5) * 2.0);
	vec3 col = texture2D(colortex5, texcoord).rgb;
	if (any(isnan(col)) || any(isinf(col))) col = vec3(0.0);

	#if DOF_QUALITY >= 0
		float z = ld(texture2D(depthtex1, texcoord.st * RENDER_SCALE).r) * far;
		#if MANUAL_FOCUS == -2
			float focus = rodExposureDepth.y * far;
		#elif MANUAL_FOCUS == -1
			float focus = mix(pow(512.0, clamp(screenBrightness, 0.0, 1.0)), 512.0 * screenBrightness, 0.25);
		#elif MANUAL_FOCUS > 0
			float focus = MANUAL_FOCUS;
		#endif

		#if DOF_QUALITY < 5
			float cocDenom = z * (focus - focal / 100.0);
			float pcoc = min(abs(aperture * (focal / 100.0 * (z - focus)) / (abs(cocDenom) > 1e-4 ? cocDenom : 1e-4)), texelSize.x * 15.0);

			#ifdef FAR_BLUR_ONLY
				pcoc *= float(z > focus);
			#endif

			#ifdef REMOVE_HAND_BLUR
				pcoc *= float(z > 0.56);
			#endif

			vec3 bcolor = vec3(0.0);
			float dofLodLevel = pcoc * 200.0;
			vec2 dispersion = (texcoord - 0.5) * pcoc * 200.0 * DOF_DISPERSION_MULT;

			for (int i = 0; i < BOKEH_SAMPLES; i++) {
				bcolor.r += textureLod(colortex5, texcoord.xy + (bokeh_offsets[i] + dispersion) * pcoc * vec2(DOF_ANAMORPHIC_RATIO, aspectRatio), dofLodLevel).r;
				bcolor.g += textureLod(colortex5, texcoord.xy + bokeh_offsets[i] * pcoc * vec2(DOF_ANAMORPHIC_RATIO, aspectRatio), dofLodLevel).g;
				bcolor.b += textureLod(colortex5, texcoord.xy + (bokeh_offsets[i] - dispersion) * pcoc * vec2(DOF_ANAMORPHIC_RATIO, aspectRatio), dofLodLevel).b;
			}
			col = bcolor / float(BOKEH_SAMPLES);
		#endif
	#endif

	vec2 clampedRes = max(vec2(viewWidth, viewHeight), vec2(1920.0, 1080.0));

	vec2 resScale = vec2(1920.0, 1080.0) / clampedRes;
	vec2 bloomTileUV = (((gl_FragCoord.xy) * 2.0 + 0.5) * texelSize / 2.0) / clampedRes * vec2(1920.0, 1080.0);

	vec3 bloomTile0 = texture2D(colortex3, bloomTileUV / 2.0).rgb;
	vec3 bloomTile1 = texture2D(colortex6, bloomTileUV / 4.0).rgb;
	vec3 bloomTile2 = texture2D(colortex6, bloomTileUV / 8.0 + vec2(0.25 * resScale.x + 2.5 * texelSize.x, 0.0)).rgb;
	vec3 bloomTile3 = texture2D(colortex6, bloomTileUV / 16.0 + vec2(0.375 * resScale.x + 4.5 * texelSize.x, 0.0)).rgb;
	vec3 bloomTile4 = texture2D(colortex6, bloomTileUV / 32.0 + vec2(0.4375 * resScale.x + 6.5 * texelSize.x, 0.0)).rgb;
	vec3 bloomTile5 = texture2D(colortex6, bloomTileUV / 64.0 + vec2(0.46875 * resScale.x + 8.5 * texelSize.x, 0.0)).rgb;
	vec3 bloomTile6 = texture2D(colortex6, bloomTileUV / 128.0 + vec2(0.484375 * resScale.x + 10.5 * texelSize.x, 0.0)).rgb;

	float expScalar = max(dot(exposure.rgb, vec3(0.3333)), 0.0);

	#ifdef OLD_BLOOM
		vec3 rawBloom = (bloomTile0 + bloomTile1 + bloomTile2 + bloomTile3 + bloomTile4 + bloomTile5 + bloomTile6) / 7.0;
		vec3 bloom = latexCalibrateBloom(rawBloom, expScalar, isEyeInWater == 1);
		vec3 fogBloom = bloom;

		float lightScat = clamp((BLOOM_STRENGTH + 3.0) * 0.05 * pow(max(exposure.a, 0.0), 0.2), 0.0, 1.0) * vignette;
	#else
		const float weights[7] = float[](1.0, 1.0/2.0, 1.0/3.0, 1.0/5.5, 1.0/8.0, 1.0/10.0, 1.0/12.0);
		vec3 rawBloom = (bloomTile0 * weights[0] + bloomTile1 * weights[1] + bloomTile2 * weights[2] + bloomTile3 * weights[3] + bloomTile4 * weights[4] + bloomTile5 * weights[5] + bloomTile6 * weights[6]) / BLOOM_WEIGHT_SUM;
		vec3 rawFogBloom = (bloomTile0 + bloomTile1 + bloomTile2 + bloomTile3 + bloomTile4 + bloomTile5 + bloomTile6) / 7.0;

		vec3 bloom = latexCalibrateBloom(rawBloom, expScalar, isEyeInWater == 1);
		vec3 fogBloom = latexCalibrateBloom(rawFogBloom, expScalar, isEyeInWater == 1);

		float lightScat = clamp(BLOOM_STRENGTH * 0.28, 0.0, 1.0) * vignette;
	#endif

	#ifdef AUTO_EXPOSURE
		float purkinje = clamp(exposure.a * exposure.a, 0.0, 1.0) * clamp(rodExposureDepth.x / (1.0 + rodExposureDepth.x) * Purkinje_strength, 0.0, 1.0);
	#else
		float purkinje = clamp(rodExposureDepth.x / (1.0 + rodExposureDepth.x) * Purkinje_strength, 0.0, 1.0);
	#endif

	float VL_abs = texture2D(colortex7, texcoord * RENDER_SCALE).r;

	float cdistClamped = clamp(cdist(texcoord.xy), 0.0, 1.0);
	VL_abs = clamp((1.0 - VL_abs) * BLOOMY_FOG * 0.75 * (1.0 + rainStrength) * (1.0 - purkinje * 0.3), 0.0, 1.0) * clamp(1.0 - pow(max(cdistClamped, 0.0), 15.0), 0.0, 1.0);

	col = (mix(col, fogBloom, VL_abs) + bloom * lightScat) * exposure.rgb;

	float lum = dot(col, vec3(0.15, 0.3, 0.55));
	float lum2 = dot(col, vec3(0.85, 0.7, 0.45));
	float rodLum = lum2 * 200.0;
	float rodCurve = clamp(mix(1.0, rodLum / (2.5 + rodLum), purkinje), 0.0, 1.0);

	col = mix(lum * vec3(Purkinje_R, Purkinje_G, Purkinje_B) * Purkinje_Multiplier, col, rodCurve);

	#ifdef USE_ACES_COLORSPACE_APPROXIMATION
		col = col * ACESInputMat;
		col = TONEMAP(col);
		col = LinearTosRGB(clamp(col * ACESOutputMat, 0.0, 1.0));
	#else
		col = LinearTosRGB(TONEMAP(col));
	#endif

	if (any(isnan(col)) || any(isinf(col))) col = vec3(0.0);
	gl_FragData[0] = vec4(clamp(int8Dither(col, texcoord), 0.0, 1.0), 0.0);

	#if DOF_QUALITY == 5
		#if FOCUS_LASER_COLOR == 0
			vec3 laserColor = vec3(25, 0, 0);
		#elif FOCUS_LASER_COLOR == 1
			vec3 laserColor = vec3(0, 25, 0);
		#elif FOCUS_LASER_COLOR == 2
			vec3 laserColor = vec3(0, 0, 25);
		#elif FOCUS_LASER_COLOR == 3
			vec3 laserColor = vec3(25, 10, 15);
		#elif FOCUS_LASER_COLOR == 4
			vec3 laserColor = vec3(25, 25, 0);
		#elif FOCUS_LASER_COLOR == 5
			vec3 laserColor = vec3(25);
		#endif
		float depth = texture(depthtex0, texcoord).r;

		#ifdef DISTANT_HORIZONS
			float _near = near;
			float _far = far * 4.0;

			if (depth >= 1.0) {
				depth = texture2D(dhDepthTex, texcoord).x;
				_near = dhNearPlane;
				_far = dhFarPlane;
			}

			depth = linearizeDepthFast(depth, _near, _far);
		#else
			depth = linearizeDepthFast(depth, near, far);
		#endif

		if (hideGUI < 1) gl_FragData[0].rgb += laserColor * pow(clamp(1.0 - abs(focus - abs(depth)), 0.0, 1.0), 25.0);
	#endif
}
