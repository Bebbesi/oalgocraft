#include "/lib/settings.glsl"

in vec4 color;
in vec2 texcoord;
#if defined(SPIDER_EYES) || defined(GLOWING)
in float oalgoViewDist;
uniform float far;
uniform sampler2D depthtex1;
#if defined(DISTANT_HORIZONS)
uniform sampler2D dhDepthTex;
uniform sampler2D dhDepthTex1;
#endif
#endif

uniform sampler2D texture;
uniform sampler2D normals;
uniform sampler2D noisetex;

// flat in float exposure;

uniform float frameTimeCounter;

vec3 toLinear(vec3 sRGB){
	return sRGB * (sRGB * (sRGB * 0.305306011 + 0.682171111) + 0.012522878);
}

//////////////////////////////VOID MAIN//////////////////////////////
//////////////////////////////VOID MAIN//////////////////////////////
//////////////////////////////VOID MAIN//////////////////////////////
//////////////////////////////VOID MAIN//////////////////////////////
//////////////////////////////VOID MAIN//////////////////////////////

/* DRAWBUFFERS:2 */

void main() {

	vec4 Albedo = texture2D(texture, texcoord);
	Albedo.rgb = toLinear(Albedo.rgb * color.rgb);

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

		if(Albedo.a < 0.02 || dot(Albedo.rgb, vec3(0.33333)) < 1.0/255.0) { discard; return; }

		float minimumBrightness = 0.5;

		#ifdef BEACON_BEAM
			minimumBrightness = 10.0;
		#endif

		// float autoBrightnessAdjust = mix(minimumBrightness, 100.0, clamp(exp(-10.0*exposure),0.0,1.0));

		float safeColorAlpha = clamp(color.a, 0.0, 1.0);
		#ifdef DISABLE_VANILLA_EMISSIVES
			vec3 emissiveColor = vec3(0.0);
			Albedo.a = 0.0;
		#else
			vec3 emissiveColor =  Albedo.rgb * safeColorAlpha ;//* autoBrightnessAdjust;
		#endif
        
		gl_FragData[0] = vec4(emissiveColor*0.1, clamp(Albedo.a * sqrt(safeColorAlpha), 0.0, 1.0));
	#endif

	#ifdef ENCHANT_GLINT
		// float autoBrightnessAdjust = mix(0.1, 100.0, clamp(exp(-10.0*exposure),0.0,1.0));

		Albedo.rgb = clamp(Albedo.rgb ,0.0,1.0); // for safety

		#ifdef DISABLE_ENCHANT_GLINT
			vec3 GlintColor = vec3(0.0);
			Albedo.a = 0.0;
		#else
			vec3 GlintColor = Albedo.rgb * Emissive_Brightness;
		#endif

		gl_FragData[0] = vec4(GlintColor*0.1, dot(Albedo.rgb,vec3(0.333)) * Albedo.a);
	#endif
}