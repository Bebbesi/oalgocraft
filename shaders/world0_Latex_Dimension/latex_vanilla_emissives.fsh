// OalgoCraft-Bliss-Vulkan — Latex Dimension Bioluminescent & Creature Emissives Fragment Shader
// Preserves PR #1372 distance occlusion guard + DRAWBUFFERS:2 parity while shaping
// glowing aquatic/land creatures and emissive eye layers with hue-preserving soft-knee radiance
// so bioluminescent fauna pop cleanly underwater and on land without neon blowout.

#include "/lib/settings.glsl"

in vec4 color;
in vec2 texcoord;
#if defined(SPIDER_EYES) || defined(GLOWING)
in float oalgoViewDist;
uniform float far;
uniform int isEyeInWater;
uniform sampler2D depthtex1;
#if defined(DISTANT_HORIZONS)
uniform sampler2D dhDepthTex;
uniform sampler2D dhDepthTex1;
#endif
#endif

uniform sampler2D texture;
uniform sampler2D normals;
uniform sampler2D noisetex;

uniform float frameTimeCounter;

vec3 toLinear(vec3 sRGB){
	return sRGB * (sRGB * (sRGB * 0.305306011 + 0.682171111) + 0.012522878);
}

// Hue-preserving soft-knee compression prevents emissive creatures from clipping to neon white
// under dark-adapted deep-cavern or midnight abyssal ocean auto-exposure.
vec3 latexShapeCreatureEmission(vec3 linearRgb, float underwaterBoost) {
	vec3 safeRgb = max(linearRgb, vec3(0.0));
	float peak = max(safeRgb.r, max(safeRgb.g, safeRgb.b));
	if (peak <= 1e-5) {
		return vec3(0.0);
	}
	float minC = min(safeRgb.r, min(safeRgb.g, safeRgb.b));
	float sat = clamp((peak - minC) / peak, 0.0, 1.0);
	// Slightly favor vivid chromatic bioluminescence while softly compressing high luminance peaks
	float gain = mix(0.88, 1.18, sat) * underwaterBoost;
	vec3 boosted = safeRgb * gain;
	float boostedPeak = max(boosted.r, max(boosted.g, boosted.b));
	float softKnee = boostedPeak / (1.0 + boostedPeak * 0.38);
	return boosted * (softKnee / max(boostedPeak, 1e-5));
}

//////////////////////////////VOID MAIN//////////////////////////////
//////////////////////////////VOID MAIN//////////////////////////////
//////////////////////////////VOID MAIN//////////////////////////////
//////////////////////////////VOID MAIN//////////////////////////////
//////////////////////////////VOID MAIN//////////////////////////////

/* DRAWBUFFERS:2 */

void main() {

	vec4 Albedo = texture2D(texture, texcoord);
	Albedo.rgb = toLinear(max(Albedo.rgb * color.rgb, vec3(0.0)));

	#if defined SPIDER_EYES || defined BEACON_BEAM || defined GLOWING

		#if defined(SPIDER_EYES) || defined(GLOWING)
			if (oalgoViewDist > max(95.0, far * 2.25)) {
				ivec2 fragPx = ivec2(gl_FragCoord.xy);
				if (texelFetch(depthtex1, clamp(fragPx, ivec2(0), max(textureSize(depthtex1, 0) - 1, ivec2(0))), 0).x < 1.0) {
					discard;
					return;
				}
				#if defined(DISTANT_HORIZONS)
					if (texelFetch(dhDepthTex1, clamp(fragPx, ivec2(0), max(textureSize(dhDepthTex1, 0) - 1, ivec2(0))), 0).x < 1.0
						|| texelFetch(dhDepthTex, clamp(fragPx, ivec2(0), max(textureSize(dhDepthTex, 0) - 1, ivec2(0))), 0).x < 1.0) {
						discard;
						return;
					}
				#endif
			}
		#endif

		float safeColorAlpha = clamp(color.a, 0.0, 1.0);
		if(Albedo.a * safeColorAlpha < 0.02 || dot(Albedo.rgb, vec3(0.33333)) < 1.0/255.0) { discard; return; }
		#ifdef DISABLE_VANILLA_EMISSIVES
			vec3 emissiveColor = vec3(0.0);
			Albedo.a = 0.0;
		#else
			#if defined(SPIDER_EYES) || defined(GLOWING)
				// Gentle underwater legibility lift so bioluminescent aquatic creatures gleam clearly
				float uwLift = (isEyeInWater == 1) ? 1.24 : 1.06;
				// Distance-damped organic glow keeps near & mid-range fauna crisp without blowing out
				float distAtten = mix(1.0, 0.82, smoothstep(24.0, 88.0, oalgoViewDist));
				vec3 emissiveColor = latexShapeCreatureEmission(Albedo.rgb * safeColorAlpha, uwLift) * distAtten;
			#else
				vec3 emissiveColor = Albedo.rgb * safeColorAlpha;
			#endif
		#endif

		if (any(isnan(emissiveColor)) || any(isinf(emissiveColor))) {
			emissiveColor = vec3(0.0);
		}
		gl_FragData[0] = vec4(clamp(emissiveColor * 0.1, 0.0, 65000.0), clamp(Albedo.a * sqrt(max(safeColorAlpha, 0.0)), 0.0, 1.0));
	#endif

	#ifdef ENCHANT_GLINT
		Albedo.rgb = clamp(Albedo.rgb, 0.0, 1.0);

		#ifdef DISABLE_ENCHANT_GLINT
			vec3 GlintColor = vec3(0.0);
			Albedo.a = 0.0;
		#else
			vec3 GlintColor = Albedo.rgb * Emissive_Brightness;
		#endif

		gl_FragData[0] = vec4(clamp(GlintColor * 0.1, 0.0, 65000.0), clamp(dot(Albedo.rgb, vec3(0.333)) * Albedo.a, 0.0, 1.0));
	#endif
}
