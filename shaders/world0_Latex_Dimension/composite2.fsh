#version 430 compatibility

#define OVERWORLD_SHADER
#define LATEX_DIMENSION_SHADER

#include "/lib/settings.glsl"
#include "/lib/util.glsl"
#include "/lib/dither.glsl"

#ifdef IS_LPV_ENABLED
#endif

#include "/lib/res_params.glsl"

const bool colortex5MipmapEnabled = true;

#ifdef OVERWORLD_SHADER
	const bool shadowHardwareFiltering = true;
	uniform sampler2DShadow shadow;

	#ifdef TRANSLUCENT_COLORED_SHADOWS
		uniform sampler2D shadowcolor0;
		uniform sampler2DShadow shadowtex0;
		uniform sampler2DShadow shadowtex1;
	#endif

	flat in vec3 averageSkyCol_Clouds;
	flat in vec4 lightCol;
	flat in vec3 moonCol;

	#include "/lib/lightning_stuff.glsl"
#endif

#ifdef NETHER_SHADER
	const bool colortex4MipmapEnabled = true;
	uniform vec3 lightningEffect;
#endif

#ifdef END_SHADER
	uniform vec3 lightningEffect;
	flat in float Flashing;
#endif

uniform int hideGUI;
uniform sampler2D depthtex0;
uniform sampler2D depthtex1;
uniform sampler2D depthtex2;

#ifdef DISTANT_HORIZONS
	uniform sampler2D dhDepthTex;
	uniform sampler2D dhDepthTex1;
#endif

uniform sampler2D colortex0; //clouds
uniform sampler2D colortex1; //albedo(rgb),material(alpha) RGBA16
uniform sampler2D colortex2; //translucents(rgba)
uniform sampler2D colortex3; //filtered shadowmap(VPS)
uniform sampler2D colortex4; //LUT(rgb), quarter res depth(alpha)
uniform sampler2D colortex5; //TAA buffer/previous frame
uniform sampler2D colortex6; //Noise
uniform sampler2D colortex7; //water?
uniform sampler2D colortex8; //Specular
// uniform sampler2D colortex9; //Specular
uniform sampler2D colortex10;
uniform sampler2D colortex11;
uniform sampler2D colortex12;
uniform sampler2D colortex13;
uniform sampler2D colortex14;
uniform sampler2D colortex15; // flat normals(rgb), vanillaAO(alpha)

#ifdef IS_LPV_ENABLED
	uniform usampler1D texBlockData;
	uniform sampler3D texLpv1;
	uniform sampler3D texLpv2;
#endif

uniform float updateFadeTime;
// uniform float centerDepthSmooth;

// uniform float far;
uniform float near;
uniform float farPlane;

flat in vec3 zMults;

uniform vec2 texelSize;
uniform vec2 viewSize;

uniform float eyeAltitude;
flat in vec2 TAA_Offset;

uniform float frameTimeCounter;

uniform float rainStrength;
uniform float wetnessAmount;
uniform float wetness;

uniform int isEyeInWater;
uniform float waterEnteredAltitude;
uniform ivec2 eyeBrightnessSmooth;
uniform float nightVision;

uniform vec3 sunVec;
flat in vec3 WsunVec;
flat in vec3 unsigned_WsunVec;
flat in vec3 WmoonVec;
flat in vec3 albedoSmooth;

#ifdef IS_LPV_ENABLED
	uniform int heldItemId;
	uniform int heldItemId2;
#endif

void convertHandDepth(inout float depth) {
	float ndcDepth = depth * 2.0 - 1.0;
	ndcDepth /= MC_HAND_DEPTH;
	depth = ndcDepth * 0.5 + 0.5;
}

float convertHandDepth_2(in float depth, bool hand) {
	if(!hand) return depth;

	float ndcDepth = depth * 2.0 - 1.0;
	ndcDepth /= MC_HAND_DEPTH;
	return ndcDepth * 0.5 + 0.5;
}

#include "/lib/projections.glsl"

#include "/lib/tonemaps.glsl"
#include "/lib/waterBump.glsl"

#include "/lib/Shadow_Params.glsl"
#include "/lib/Shadows.glsl"
#include "/lib/stars.glsl"
#include "/lib/climate_settings.glsl"
#include "/lib/sky_gradient.glsl"
#include "/lib/ripples.glsl"
#include "/lib/aurora.glsl"
#include "/world0_Latex_Dimension/latex_celestials.glsl"
#include "/lib/rainbow.glsl"

#ifdef OVERWORLD_SHADER
	flat in vec4 dailyWeatherParams0;
	flat in vec4 dailyWeatherParams1;

	#define CLOUDSHADOWSONLY
	#include "/lib/volumetricClouds.glsl"
#endif

#ifdef IS_LPV_ENABLED
	#include "/lib/hsv.glsl"
	#include "/lib/lpv_common.glsl"
	#include "/lib/lpv_render.glsl"
#endif

#define DEFERRED_SPECULAR
#define DEFERRED_ENVIORNMENT_REFLECTION
#define DEFERRED_BACKGROUND_REFLECTION
#define DEFERRED_ROUGH_REFLECTION

#include "/lib/specular.glsl"
#include "/lib/diffuse_lighting.glsl"

#include "/lib/end_fog.glsl"
#include "/lib/DistantHorizons_projections.glsl"

float ld(float dist) {
	return (2.0 * near) / (far + near - dist * (far - near));
}

float linearizeDepthFast(const in float depth, const in float near, const in float far) {
	return (near * far) / (depth * (near - far) + far);
	// return (2.0 * near) / (far + near - depth * (far - near));
}

float triangularize(float dither){
	float center = dither*2.0-1.0;
	dither = center*inversesqrt(max(abs(center), 1e-8));
	return clamp(dither-fsign(center),0.0,1.0);
}

vec3 fp10Dither(vec3 color,float dither){
	const vec3 mantissaBits = vec3(6.,6.,5.);
	vec3 exponent = floor(log2(max(color, vec3(1e-6))));
	return color + dither*exp2(-mantissaBits)*exp2(exponent);
}

vec4 blueNoise(vec2 coord){
	return texelFetch(colortex6, ivec2(coord)%512 , 0) ;
}

vec2 CleanSample(
	int samples, float totalSamples, float noise
){

	// this will be used to make 1 full rotation of the spiral. the mulitplication is so it does nearly a single rotation, instead of going past where it started
	float variance = noise * 0.897;

	// for every sample input, it will have variance applied to it.
	float variedSamples = float(samples) + variance;
	
	// for every sample, the sample position must change its distance from the origin.
	// otherwise, you will just have a circle.
	float spiralShape = sqrt(max(variedSamples / max(totalSamples + variance, 1e-6), 0.0));

	float shape = 2.26; // this is very important. 2.26 is very specific
	float theta = variedSamples * (PI * shape);

	float x =  cos(theta) * spiralShape;
	float y =  sin(theta) * spiralShape;

	return vec2(x, y);
}

float swapperlinZ(float depth, float _near, float _far) {
	return (2.0 * _near) / (_far + _near - depth * (_far - _near));
	// l = (2*n)/(f+n-d(f-n))
	// f+n-d(f-n) = 2n/l
	// -d(f-n) = ((2n/l)-f-n)
	// d = -((2n/l)-f-n)/(f-n)
}

vec2 SSRT_Shadows(vec3 viewPos, bool depthCheck, vec3 lightDir, float noise, bool isSSS, bool hand){

	float handSwitch = hand ? 1.0 : 0.0;

	float steps = 10.0;
	float Shadow = 1.0; 
	float SSS = 0.0;
	// isSSS = true;

	float _near = near; float _far = far*4.0;

	if (depthCheck) {
		_near = dhNearPlane;
		_far = dhFarPlane;
	}

	float twoNear = 2.0 * _near;
	float invTwoNear = 1.0 / max(twoNear, 1e-6);
	float farPlusNear = _far + _near;
	float farMinusNear = _far - _near;

	vec3 clipPosition = toClipSpace3_DH(viewPos, depthCheck);
	//prevents the ray from going behind the camera
	float safeLightZ = abs(lightDir.z) > 1e-5 ? lightDir.z : (lightDir.z < 0.0 ? -1e-5 : 1e-5);
	float rayLength = ((viewPos.z + lightDir.z * _far*sqrt(3.0)) > -_near)
					? (-_near -viewPos.z) / safeLightZ
					: _far*sqrt(3.0);

	vec3 direction = toClipSpace3_DH(viewPos + lightDir*rayLength, depthCheck) - clipPosition;  //convert to clip space

	direction.xyz = direction.xyz / max(max(abs(direction.x)/0.0005, abs(direction.y)/0.0005), 1e-6);	//fixed step size

	// float Stepmult = depthCheck ? (isSSS ? 1.0 : 3.0) : (isSSS ? 1.0 : 3.0);
	float Stepmult = isSSS ? 4.8 : 9.6;

	vec3 rayDir = direction * Stepmult * vec3(RENDER_SCALE,1.0);
	vec3 screenPos = clipPosition * vec3(RENDER_SCALE,1.0) + rayDir*noise - (isSSS ? rayDir*0.9 : vec3(0.0));

	float minZ = screenPos.z;
	float maxZ = screenPos.z;

	// as distance increases, add larger values to the SSS value. this scales the "density" with distance, as far things should appear denser.
	float dist = 1.0 + length(mat3(gbufferModelViewInverse) * viewPos) / 500.0;

	for (int i = 0; i < int(steps); i++) {
		if (any(lessThan(screenPos.xy, vec2(0.0))) || any(greaterThan(screenPos.xy, RENDER_SCALE))) break;

		float samplePos = convertHandDepth_2(texture2D(depthtex1, screenPos.xy).x, hand);
		
		#ifdef DISTANT_HORIZONS
			if(depthCheck) samplePos = texture2D(dhDepthTex1, screenPos.xy).x;
		#endif

		if(samplePos < screenPos.z && (samplePos <= max(minZ,maxZ) && samplePos >= min(minZ,maxZ))){
			vec2 linearZ = vec2(twoNear / max(farPlusNear - screenPos.z * farMinusNear, 1e-6), twoNear / max(farPlusNear - samplePos * farMinusNear, 1e-6));
			float calcthreshold = abs(linearZ.x - linearZ.y) / linearZ.x;

			if (calcthreshold < 0.035) {
				Shadow = 0.0;
				if (!isSSS) break;
			}
			SSS += dist;
		} 
		
		minZ = maxZ - (isSSS ? 1.0 : 0.0001) * ((farPlusNear - samplePos * farMinusNear) * invTwoNear);
		maxZ += rayDir.z;

		screenPos += rayDir;
	}
	return vec2(Shadow, SSS / steps);
}

float SSRT_FlashLight_Shadows(vec3 viewPos, bool depthCheck, vec3 lightDir, float noise){

	float steps = 16.0;
	float Shadow = 1.0; 
	float SSS = 0.0;
	// isSSS = true;

	float _near = near; float _far = far*4.0;

	if (depthCheck) {
		_near = dhNearPlane;
		_far = dhFarPlane;
	}

	vec3 clipPosition = toClipSpace3_DH(viewPos, depthCheck);
	//prevents the ray from going behind the camera
	float safeFlashZ = abs(lightDir.z) > 1e-5 ? lightDir.z : (lightDir.z < 0.0 ? -1e-5 : 1e-5);
	float rayLength = ((viewPos.z + lightDir.z * _far*sqrt(3.0)) > -_near)
					? (-_near -viewPos.z) / safeFlashZ
					: _far*sqrt(3.0);

	vec3 direction = toClipSpace3_DH(viewPos + lightDir*rayLength, depthCheck) - clipPosition; //convert to clip space

	direction.xyz = direction.xyz / max(max(abs(direction.x)/0.0005, abs(direction.y)/0.0005), 1e-6); //fixed step size

	float Stepmult = 6.0;

	vec3 rayDir = direction * Stepmult * vec3(RENDER_SCALE,1.0);
	vec3 screenPos = clipPosition * vec3(RENDER_SCALE,1.0) + rayDir*noise;


	for (int i = 0; i < int(steps); i++) {
		if (any(lessThan(screenPos.xy, vec2(0.0))) || any(greaterThan(screenPos.xy, RENDER_SCALE))) break;

		float samplePos = texture2D(depthtex2, screenPos.xy).x;
		
		#ifdef DISTANT_HORIZONS
			if(depthCheck) samplePos = texture2D(dhDepthTex1, screenPos.xy).x;
		#endif

		if(samplePos < screenPos.z){// && (samplePos <= max(minZ,maxZ) && samplePos >= min(minZ,maxZ))
			// vec2 linearZ = vec2(swapperlinZ(screenPos.z, _near, _far), swapperlinZ(samplePos, _near, _far));
			// float calcthreshold = abs(linearZ.x - linearZ.y) / linearZ.x;

			// if (calcthreshold < 0.035) 
			Shadow = 0.0;
			break;
		} 
		screenPos += rayDir;
	}
	return Shadow;
}

void Emission(
	inout vec3 Lighting,
	vec3 Albedo,
	float Emission
){
	if (Emission > 1e-5 && Emission < 254.5 / 255.0) {
		float eStrength = pow(max(Emission, 1e-5), Emissive_Curve);
		vec3 rawEmissive = max(Albedo, vec3(0.0)) * (2.0 * Emissive_Brightness);
		// Hue-preserving soft-knee rolloff keeps cyan/magenta/crimson emissives rich without neon whiteout
		float peak = max(rawEmissive.r, max(rawEmissive.g, rawEmissive.b));
		vec3 shapedEmissive = peak > 1e-5 ? rawEmissive * (1.0 / (1.0 + peak * 0.16)) : vec3(0.0);
		Lighting = mix(Lighting, shapedEmissive, clamp(eStrength, 0.0, 1.0));
	}
}

#include "/lib/PhotonGTAO.glsl"
#include "/lib/indirect_lighting_effects.glsl"

void BilateralUpscale_REUSE_Z(sampler2D tex1, sampler2D tex2, sampler2D depth, vec2 coord, float referenceDepth, inout vec2 ambientEffects, inout vec3 filteredShadow, bool hand){
	ivec2 scaling = ivec2(1.0);
	ivec2 posDepth  = ivec2(coord) * scaling;
	ivec2 posColor  = ivec2(coord);
  	ivec2 pos = ivec2(gl_FragCoord.xy*texelSize + 1);

	ivec2 getRadius[4] = ivec2[](
		ivec2(-1,-1),
	 	ivec2( 1,-1),
		ivec2( 1, 1),
		ivec2(-1, 1)
  	);

	#ifdef DISTANT_HORIZONS
		float diffThreshold = 0.0005;
	#else
		float diffThreshold = 0.005;
	#endif

	vec3 shadow_RESULT = vec3(0.0);
	vec2 ssao_RESULT = vec2(0.0);
	float SUM = 1.0;

	#ifdef LIGHTING_EFFECTS_BLUR_FILTER
		#if defined Variable_Penumbra_Shadows || indirect_effect == 1
		for (int i = 0; i < 4; i++) {

			ivec2 radius = getRadius[i];

			#ifdef DISTANT_HORIZONS
				float offsetDepth = sqrt(max(texelFetch(depth, posDepth + radius * scaling + pos * scaling,0).a, 0.0)/65000.0);
			#else
				float offsetDepth = ld(texelFetch(depth, posDepth + radius * scaling + pos * scaling, 0).r);
			#endif

			float EDGES = abs(offsetDepth - referenceDepth) < diffThreshold ? 1.0 : 1e-5;

			#ifdef Variable_Penumbra_Shadows
				shadow_RESULT += texelFetch(tex1, posColor + radius + pos, 0).rgb * EDGES;
			#endif

			#if indirect_effect == 1
				ssao_RESULT += texelFetch(tex2, posColor + radius + pos, 0).rg * EDGES;
			#endif

			SUM += EDGES;
		}
		#endif
	#endif

	#ifdef Variable_Penumbra_Shadows
		shadow_RESULT += texture2D(tex1, gl_FragCoord.xy*texelSize).rgb;
		filteredShadow = shadow_RESULT/SUM;
	#endif
	
	#if indirect_effect == 1
		ssao_RESULT += texture2D(tex2, gl_FragCoord.xy*texelSize).rg;
		ambientEffects = ssao_RESULT/SUM;
	#endif
}

vec4 BilateralUpscale_VLFOG(sampler2D tex, sampler2D depth, vec2 coord, float referenceDepth){
	ivec2 scaling = ivec2(1.0/VL_RENDER_RESOLUTION);
	ivec2 posDepth = ivec2(coord*VL_RENDER_RESOLUTION) * scaling;
	ivec2 posColor = ivec2(coord*VL_RENDER_RESOLUTION);
 	ivec2 pos = ivec2(0);
	ivec2 depthMax = textureSize(depth, 0) - 1;
	ivec2 texMax = max(ivec2(vec2(textureSize(tex, 0)) * VL_RENDER_RESOLUTION) - 1, ivec2(0));

	ivec2 getRadius[5] = ivec2[](
    	ivec2(-1,-1),
	 	ivec2( 1, 1),
		ivec2(-1, 1),
		ivec2( 1,-1),
		ivec2( 0, 0)
	);

	float diffThreshold = zMults.x;
	#ifdef DISTANT_HORIZONS
		diffThreshold = 0.01;
	#endif

	vec4 RESULT = vec4(0.0);
	float SUM = 0.0;

	for (int i = 0; i < 4; i++) {
		
		ivec2 radius = getRadius[i];
		ivec2 fetchDepth = clamp(posDepth + radius * scaling + pos * scaling, ivec2(0), depthMax);
		ivec2 fetchColor = clamp(posColor + radius + pos, ivec2(0), texMax);

		#ifdef DISTANT_HORIZONS
			float offsetDepth = sqrt(max(texelFetch(depth, fetchDepth, 0).a, 0.0)/65000.0);
		#else
			float offsetDepth = ld(texelFetch(depth, fetchDepth, 0).r);
		#endif

		float EDGES = abs(offsetDepth - referenceDepth) < diffThreshold ? 1.0 : 1e-5;
		
		RESULT += texelFetch(tex, fetchColor, 0) * EDGES;
		
   		SUM += EDGES;
	}
	return RESULT / SUM;
}

#ifdef OVERWORLD_SHADER
	vec3 ComputeShadowMap_COLOR(in vec3 projectedShadowPosition, float distortFactor, float noise, float shadowBlockerDepth, float NdotL, float maxDistFade, vec3 directLightColor, inout float tShadow, inout vec3 tintedSunlight, bool isSSS, inout float shadowDebug) {
		#if DEBUG_VIEW != debug_SHADOWMAP
			if (maxDistFade <= 1e-4) {
				tShadow = 0.0;
				return directLightColor;
			}
			if (NdotL <= 0.0 && !isSSS) {
				tShadow = 0.0;
				tintedSunlight = vec3(0.0);
				return vec3(0.0);
			}
			if (any(lessThan(projectedShadowPosition.xy, vec2(0.0))) || any(greaterThan(projectedShadowPosition.xy, vec2(1.0))) || projectedShadowPosition.z <= 0.0 || projectedShadowPosition.z >= 1.0) {
				tShadow = 0.0;
				return directLightColor;
			}
		#endif

		float backface = NdotL <= 0.0 ? 1.0 : 0.0;
		vec3 shadowColor = vec3(0.0);
		vec3 translucentTint = vec3(0.0);
		float tShadowAccum = 0.0;

		int samples = 1;
		float rdMul = 0.0;

		#ifdef BASIC_SHADOW_FILTER
			samples = SHADOW_FILTER_SAMPLE_COUNT;
			rdMul = (shadowBlockerDepth * distortFactor * d0 * k / shadowMapResolution) * 0.3;
		#endif

		const float CLEAN_ROT_C = cos(PI * 2.26);
		const float CLEAN_ROT_S = sin(PI * 2.26);
		const mat2 CLEAN_ROT_MAT = mat2(CLEAN_ROT_C, CLEAN_ROT_S, -CLEAN_ROT_S, CLEAN_ROT_C);
		float smVariance = noise * 0.897;
		float smTheta0 = smVariance * (PI * 2.26);
		vec2 smDir = vec2(cos(smTheta0), sin(smTheta0));
		float smInvTotal = 1.0 / max(float(samples - 1) + smVariance, 1e-5);

		vec3 samplePos = projectedShadowPosition;
		for (int i = 0; i < samples; i++) {
			#ifdef BASIC_SHADOW_FILTER
				samplePos.xy = projectedShadowPosition.xy + smDir * ((float(i) + smVariance) * smInvTotal * rdMul);
				smDir = CLEAN_ROT_MAT * smDir;
			#endif

			#ifdef TRANSLUCENT_COLORED_SHADOWS
				float opaqueShadow = shadow2D(shadowtex0, samplePos).x;
				float opaqueShadowT = shadow2D(shadowtex1, samplePos).x;
				vec4 translucentShadow = texture2D(shadowcolor0, samplePos.xy);

				float clampedAlpha = clamp(translucentShadow.a, 0.0, 1.0);
				float shadowAlpha = pow(max(clampedAlpha * (2.0 - clampedAlpha), 0.0), 5.0);
				translucentShadow.rgb = safeNormalize(translucentShadow.rgb * translucentShadow.rgb + 0.0001) * (1.0 - shadowAlpha);

				shadowColor += directLightColor * mix(translucentShadow.rgb * opaqueShadowT, vec3(1.0), opaqueShadow);
				translucentTint += mix(translucentShadow.rgb, vec3(1.0), max(opaqueShadow, backface * step(1.0, shadowAlpha)));
				tShadowAccum += (1.0 - shadowAlpha) * opaqueShadowT;
			#else
				shadowColor += directLightColor * shadow2D(shadow, samplePos).x;
			#endif
		}

		#ifdef debug_SHADOWMAP
			shadowDebug = shadow2D(shadow, projectedShadowPosition).x;
		#endif

		tShadow += tShadowAccum / samples;
		tintedSunlight *= translucentTint.rgb / samples;
		return shadowColor.rgb / samples;
		// return mix(directLightColor, shadowColor.rgb / samples, maxDistFade);
	}
#endif

float CustomPhase(float LightPos){

	float PhaseCurve = max(1.0 - LightPos, 0.0);
	float Final = exp2(sqrt(max(PhaseCurve, 0.0)) * -25.0);
	Final += exp(PhaseCurve * -10.0)*0.5;

	return Final;
}

vec3 SubsurfaceScattering_sun(vec3 albedo, float Scattering, float Density, float lightPos, float shadows, float distantSSS){

	Scattering *= sss_density_multiplier;

	float density = 1e-6 + Density * 2.0;
	float scatterDepth = max(1.0 - Scattering/density, 0.0);
	scatterDepth *= exp(-7.0 * (1.0-scatterDepth));

	vec3 absorbColor = exp(max(luma(albedo) - albedo*vec3(1.0,1.1,1.2), 0.0) * -20.0 * sss_absorbance_multiplier);
	vec3 scatter =  scatterDepth * mix(absorbColor, vec3(1.0), scatterDepth) * (Density > 0.0 ? pow(max(Density, 1e-6), LabSSS_Curve) : 0.0);//* (1-min(max((1-Density)-0.9, 0.0)/(1.0-0.9),1.0));

	scatter *= 1.0 + CustomPhase(lightPos)*6.0; // ~10x brighter at the peak

	return scatter;	
}

vec3 SubsurfaceScattering_sky(vec3 albedo, float Scattering, float Density){

	#ifdef OLD_INDIRECT_SSS
		float scatterDepth = 1.0 - pow(max(1.0-Scattering, 1e-6), 0.5 + Density * 2.5);
		vec3 absorbColor = vec3(1.0) * exp(-(15.0 - 10.0*scatterDepth)  * sss_absorbance_multiplier * 0.01);
		vec3 scatter =  scatterDepth *  absorbColor * (Density > 0.0 ? pow(max(Density, 1e-6), LabSSS_Curve) : 0.0);
	#else
		float scatterDepth = Scattering > 0.0 ? pow(max(Scattering, 1e-6), 3.5) : 0.0;
		float oms = 1.0 - scatterDepth;
		float oms2 = oms * oms;
		scatterDepth = 1.0 - oms2 * oms2 * oms;

		vec3 absorbColor = exp(max(luma(albedo) - albedo*vec3(1.0,1.1,1.2), 0.0) * -20.0 * sss_absorbance_multiplier);
		vec3 scatter = scatterDepth * mix(absorbColor, vec3(1.0), scatterDepth) * (Density > 0.0 ? pow(max(Density, 1e-6), LabSSS_Curve) : 0.0);
	#endif

	// scatter *= 1.0 + exp(-7.0*(-playerPosNormalized.y*0.5+0.5));

	return scatter;
}

void applyPuddles(
	in vec3 worldPos, in vec3 flatNormals, in float lightmap, in bool isWater, inout vec3 albedo, inout vec3 normals, inout float roughness, inout float f0
){
	if (wetnessAmount <= 1e-4 && rainStrength <= 1e-4) return;
	float halfWet = min(wetnessAmount,1.0);
	float fullWet = clamp(wetnessAmount - 2.0,0.0,1.0);

	float noise = texture2D(noisetex, worldPos.xz * 0.02).b;

	float lightmapMax = min(max(lightmap - 0.9,0.0) * 10.0,1.0) ;
	float lightmapMin = min(max(lightmap - 0.8,0.0) * 5.0,1.0) ;
	lightmap = clamp(lightmapMax + noise*lightmapMin*2.0,0.0,1.0);
	float lmInv = 1.0 - lightmap;
	float lmCurve = 1.0 - lmInv * lmInv * lmInv;
	lightmap = lmCurve * lmCurve;
	
	float puddles = max(halfWet - noise,0.0);
	puddles = clamp(halfWet - exp(-25.0 * puddles * puddles * puddles * puddles * puddles),0.0,1.0);
	
	float wetnessStages = mix(puddles, 1.0, fullWet) * lightmap;
	if(isWater) wetnessStages = 0.0;

	#ifdef GROUND_RIPPLES
		if (rainStrength > 1e-4) {
			vec3 rippleNormal = drawRipples(worldPos.xz * 10.0, frameTimeCounter * 1.5) * 0.25 * clamp(1.0 - length(worldPos - cameraPosition) / 32.0, 0.0, 1.0) * rainStrength;
			flatNormals = safeNormalize(flatNormals + rippleNormal);
		}
	#endif

	normals = mix(normals, flatNormals, puddles * lightmap * clamp(flatNormals.y,0.0,1.0));
	#if MATERIAL_WETNESS_TYPE == 0
		roughness = mix(roughness, 1.0, wetnessStages * (roughness * 0.5 + 0.5));
	#elif MATERIAL_WETNESS_TYPE == 1
		roughness = mix(roughness, 1.0, wetnessStages);
	#endif
	if(wetnessStages > 1e-4 && f0 < 229.5/255.0) albedo = pow(max(albedo * (1.0 - 0.08*wetnessStages), vec3(1e-6)), vec3(1.0 + 0.7*wetnessStages));

	//////////////// snow
	// vec3 unchangedNormals = normals;

	// float upnormal = clamp(-(normals / dot(abs(normals),vec3(1.0))).y+clamp(flatNormals.y,0.5,1.0),0,1);
	// halfWet = clamp(halfWet - upnormal - (1.0-lightmap),0.0,1.0);
	// float snow = max(halfWet - noise,0.0);
	// snow = clamp(halfWet - exp(-20.0 * snow*snow*snow*snow*snow),0.0,1.0);
	
	// if(isWater || f0 > 229.5/255.0) snow = 0.0;

	// normals = mix(normals, unchangedNormals, snow);
	// roughness = mix(roughness, 0.5, snow);
	// albedo = mix(albedo, vec3(1.0), snow);
}

void main() {
	vec3 DEBUG = vec3(1.0);

	////// --------------- SETUP STUFF --------------- //////
	vec2 texcoord = gl_FragCoord.xy * texelSize;
	
	float noise_2 = R2_dither();
	vec2 bnoise = blueNoise(gl_FragCoord.xy).rg;

	int seed = 600;
	#ifdef TAA
		seed = (frameCounter*5)%40000;
	#endif

	vec2 r2_sequence = R2_samples(seed).xy;
	vec2 BN = fract(r2_sequence + bnoise);
	float noise = BN.y;
		
	float z0 = texelFetch(depthtex0, ivec2(gl_FragCoord.xy), 0).x;
	float z =  texelFetch(depthtex1, ivec2(gl_FragCoord.xy), 0).x;
	float swappedDepth = z;

	bool isDHrange = z >= 1.0;

	#ifdef DISTANT_HORIZONS
		float DH_mixedLinearZ = sqrt(max(texture2D(colortex12,texcoord).a, 0.0)/65000.0);
		float DH_depth0 = texture2D(dhDepthTex,texcoord).x;
		float DH_depth1 = texture2D(dhDepthTex1,texcoord).x;

		float depthOpaque = z;
		float depthOpaqueL = linearizeDepthFast(depthOpaque, near, farPlane);
			
		float dhDepthOpaque = DH_depth1;
		float dhDepthOpaqueL = linearizeDepthFast(dhDepthOpaque, dhNearPlane, dhFarPlane);

		if (depthOpaque >= 1.0 || (dhDepthOpaqueL < depthOpaqueL && dhDepthOpaque > 0.0)){
			depthOpaque = dhDepthOpaque;
			depthOpaqueL = dhDepthOpaqueL;
		}

		swappedDepth = depthOpaque;
	#else
		float DH_depth0 = 0.0;
		float DH_depth1 = 0.0;
	#endif

	////// --------------- UNPACK OPAQUE GBUFFERS (skip on sky) --------------- //////
	vec3 skyboxCol = vec3(0.0);
	vec3 albedo = vec3(0.0);
	vec3 normal = vec3(0.0, 1.0, 0.0);
	vec2 lightmap = vec2(0.0, 1.0);
	vec4 SpecularTex = vec4(0.0);
	float LabSSS = 0.0;
	vec3 FlatNormals = vec3(0.0, 1.0, 0.0);
	vec3 slopednormal = vec3(0.0, 1.0, 0.0);
	float vanilla_AO = 0.0;
	bool lightningBolt = false;
	bool isLeaf = false;
	bool entities = false;
	bool isGrass = false;
	bool hand = false;
	bool isMoltenLatex = false;
	bool isBiolumSurface = false;
	float translucentMasks = texture2D(colortex7, texcoord).a;
	bool isWater = translucentMasks > 0.99;

	if (swappedDepth < 1.0) {
		vec4 data = texelFetch(colortex1, ivec2(gl_FragCoord.xy), 0);
		vec4 dataUnpacked0 = vec4(decodeVec2(data.x),decodeVec2(data.y)); // albedo, masks
		vec4 dataUnpacked1 = vec4(decodeVec2(data.z),decodeVec2(data.w)); // normals, lightmaps

		albedo = toLinear(vec3(dataUnpacked0.xz,dataUnpacked1.x));
		normal = decode(dataUnpacked0.yw);
		lightmap = dataUnpacked1.yz;
		lightmap.xy = min(max(lightmap.xy - 0.05,0.0)*1.06,1.0);

		#ifndef OVERWORLD_SHADER
			lightmap.y = 1.0;
		#endif

		SpecularTex = texelFetch(colortex8, ivec2(gl_FragCoord.xy), 0);
		LabSSS = clamp((-65.0 + SpecularTex.z * 255.0) / 190.0 ,0.0,1.0);

		vec4 normalAndAO = texture2D(colortex15,texcoord);
		vec3 rawFlatNormal = normalAndAO.rgb * 2.0 - 1.0;
		FlatNormals = dot(rawFlatNormal, rawFlatNormal) > 1e-8 ? safeNormalize(rawFlatNormal) : normal;
		slopednormal = normal;
		vanilla_AO = z < 1.0 ? clamp(normalAndAO.a,0.0,1.0) : 0.0;

		if(isDHrange){
			FlatNormals = normal;
			slopednormal = normal;
		}

		float opaqueMasks = dataUnpacked1.w;
		lightningBolt = abs(opaqueMasks-0.5) <0.01;
		isLeaf = abs(opaqueMasks-0.55) <0.01;
		entities = abs(opaqueMasks-0.45) < 0.01;
		isGrass = abs(opaqueMasks-0.60) < 0.01;
		isMoltenLatex = abs(opaqueMasks-0.65) < 0.01;
		isBiolumSurface = abs(opaqueMasks-0.70) < 0.01;
		hand = abs(opaqueMasks-0.75) < 0.01 && z < 1.0;

		if(hand){
			convertHandDepth(z);
			convertHandDepth(z0);
		}
	} else {
		#if RESOURCEPACK_SKY == 1 || RESOURCEPACK_SKY == 2 || RESOURCEPACK_SKY == 3
			skyboxCol = texelFetch(colortex1, ivec2(gl_FragCoord.xy), 0).rgb;
		#endif
	}

	#ifdef DISTANT_HORIZONS
		vec3 viewPos = toScreenSpace_DH(texcoord/RENDER_SCALE - TAA_Offset*texelSize*0.5, z, DH_depth1);
	#else
		vec3 viewPos = toScreenSpace(vec3(texcoord/RENDER_SCALE - TAA_Offset*texelSize*0.5, z));
	#endif
		
	vec3 feetPlayerPos = mat3(gbufferModelViewInverse) * viewPos;
	vec3 feetPlayerPos_normalized = safeNormalize(feetPlayerPos);

	////// --------------- COLORS --------------- //////

	vec3 waterEpsilon = vec3(Water_Absorb_R, Water_Absorb_G, Water_Absorb_B);
	vec3 dirtEpsilon = vec3(Dirt_Absorb_R, Dirt_Absorb_G, Dirt_Absorb_B);
	vec3 totEpsilon = vec3(Water_Absorb_R, Water_Absorb_G, Water_Absorb_B);
	vec3 scatterCoef = Dirt_Amount * vec3(Dirt_Scatter_R, Dirt_Scatter_G, Dirt_Scatter_B) / 3.14;

	vec3 Absorbtion = vec3(1.0);
	vec3 AmbientLightColor = vec3(0.0);
	vec3 MinimumLightColor = vec3(1.0);
	vec3 Indirect_lighting = vec3(0.0);
	vec3 Indirect_SSS = vec3(0.0);
	vec2 SSAO_SSS = vec2(1.0);

	vec3 DirectLightColor = vec3(0.0);
	vec3 Direct_lighting = vec3(0.0);
	vec3 Direct_SSS = vec3(0.0);
	float cloudShadow = 1.0;
	float Shadows = 1.0;

	vec3 shadowColor = vec3(1.0);
	vec3 SSSColor = vec3(1.0);
	vec3 filteredShadow = vec3(Min_Shadow_Filter_Radius,1.0,0.0);

	float NdotL = 1.0;
	float eyeSkyFactor = smoothstep(0.04, 0.34, clamp(eyeBrightnessSmooth.y / 240.0, 0.0, 1.0));
	float fragCaveMask = 1.0 - smoothstep(0.02, 0.28, lightmap.y);
	float caveUnderground = (1.0 - eyeSkyFactor) * fragCaveMask;
	float caveAmbientMask = clamp(mix(fragCaveMask * 0.55, fragCaveMask, 1.0 - eyeSkyFactor), 0.0, 1.0);
	float llfRaw = clamp(eyeBrightnessSmooth.y / 240.0 + lightmap.y, 0.0, 1.0);
	float lightLeakFix = llfRaw * llfRaw;

	#ifdef OVERWORLD_SHADER
		DirectLightColor = lightCol.rgb / 2400.0;
		AmbientLightColor = averageSkyCol_Clouds / 900.0;

		#ifdef USE_CUSTOM_DIFFUSE_LIGHTING_COLORS
			DirectLightColor.rgb = luma(DirectLightColor.rgb) * vec3(DIRECTLIGHT_DIFFUSE_R,DIRECTLIGHT_DIFFUSE_G,DIRECTLIGHT_DIFFUSE_B);
			AmbientLightColor = luma(AmbientLightColor) * vec3(INDIRECTLIGHT_DIFFUSE_R,INDIRECTLIGHT_DIFFUSE_G,INDIRECTLIGHT_DIFFUSE_B);
		#endif

		shadowColor = DirectLightColor;

		bool inShadowmapBounds = false;
	#endif

	MinimumLightColor = MinimumLightColor + 0.7 * MinimumLightColor * dot(slopednormal, feetPlayerPos_normalized);
	#ifdef OVERWORLD_SHADER
		// Velvety obsidian-violet subterranean cavern ambient with depth-graded directional bounce (preserves Night Vision)
		if (caveAmbientMask > 1e-4) {
			float nvGuard = 1.0 - clamp(nightVision, 0.0, 1.0);
			float cavernUpBounce = clamp(slopednormal.y * 0.5 + 0.5, 0.0, 1.0);
			float deepCavernBand = 1.0 - smoothstep(14.0, 48.0, feetPlayerPos.y + cameraPosition.y);
			vec3 floorTint = mix(vec3(0.58, 0.28, 1.24), vec3(0.52, 0.24, 1.32), deepCavernBand * 0.50);
			vec3 cavernBounceTint = mix(floorTint, vec3(0.74, 0.34, 1.14), cavernUpBounce);
			MinimumLightColor *= mix(vec3(1.0), cavernBounceTint, caveAmbientMask * nvGuard);
		}
	#endif

	////////////////////////////////////////////////////////////////////////////////////////////
	////////////////////////////////	UNDER WATER SHADING		////////////////////////////////
	////////////////////////////////////////////////////////////////////////////////////////////

 	if ((isEyeInWater == 0 && isWater) || (isEyeInWater == 1 && !isWater)){

		feetPlayerPos += gbufferModelViewInverse[3].xyz;

		#ifdef DISTANT_HORIZONS
			vec3 playerPos0 = toWorldSpace(toScreenSpace_DH(texcoord/RENDER_SCALE-TAA_Offset*texelSize*0.5, z0, DH_depth0));
		#else
			vec3 playerPos0 = toWorldSpace(toScreenSpace(vec3(texcoord/RENDER_SCALE-TAA_Offset*texelSize*0.5,z0)));
		#endif

		float Vdiff = distance(feetPlayerPos, playerPos0);
		float estimatedDepth = Vdiff * abs(feetPlayerPos_normalized.y);// assuming water plane

		// Crystal-clear Latex Dimension aquatic absorption (preserves vivid coral, kelp, anemones, manta & jellyfish)
		vec3 latexWaterEpsilon = vec3(Water_Absorb_R * 0.26, Water_Absorb_G * 0.48, Water_Absorb_B * 0.62);

		// force the absorbance to start way closer to the water surface in low light areas, so the water is visible in caves and such.
		#if MINIMUM_WATER_ABSORBANCE > -1
			float minimumAbsorbance = MINIMUM_WATER_ABSORBANCE*0.1;
		#else
			float minimumAbsorbance	= (1.0 - lightLeakFix) * 0.65;
		#endif
		Absorbtion = exp(-latexWaterEpsilon * max(Vdiff, minimumAbsorbance));

		// Snell-refracted downwelling path length inside water (prevents sunset/sunrise underwater blackout)
		float refractedSunY = max(abs(WsunVec.y), 0.35);
		float waterDepthEst = estimatedDepth;
		vec3 sunlightAbsorbtion = exp(-latexWaterEpsilon * 0.72 * (estimatedDepth / refractedSunY));

		if (isEyeInWater == 1){
			estimatedDepth = 1.0;

			// viewerWaterDepth = max(0.9-lightmap.y,0.0)*3.0;
	  		float distanceFromWaterSurface = max(-(feetPlayerPos.y + (cameraPosition.y - waterEnteredAltitude)),0.0) ;
			waterDepthEst = distanceFromWaterSurface;

			Absorbtion = exp(-latexWaterEpsilon * distanceFromWaterSurface);
			
			sunlightAbsorbtion = exp(-latexWaterEpsilon * 0.72 * (distanceFromWaterSurface / refractedSunY));
		}

		DirectLightColor *= sunlightAbsorbtion;

		// brighten up the fully absorbed parts of water when night vision activates.
		if(nightVision > 0.0) Absorbtion += exp(-latexWaterEpsilon * 25.0) * nightVision;

		// Crystal water caustics with subtle chromatic dispersion & shadow-sculpted aqua bounce (sky-gated)
		float uwSkyMask = smoothstep(0.05, 0.35, lightmap.y);
		float causticDepthMask = smoothstep(0.0, 1.25, waterDepthEst) * exp(-waterDepthEst * 0.022);
		float causticBlend = clamp(estimatedDepth, 0.0, 1.0) * uwSkyMask;
		float causticPeak = 0.0;
		if (causticBlend > 1e-4) {
			vec3 causticWorldPos = feetPlayerPos + cameraPosition;
			float cBase = max(waterCaustics(causticWorldPos, WsunVec) * WATER_CAUSTICS_BRIGHTNESS, 1e-5);
			float dispAmount = smoothstep(16.0, 2.0, waterDepthEst) * causticDepthMask;
			float cDisp = dispAmount > 0.05
				? max(waterCaustics(causticWorldPos + vec3(0.09, 0.0, -0.06), WsunVec) * WATER_CAUSTICS_BRIGHTNESS, 1e-5)
				: cBase;
			causticPeak = smoothstep(0.95, 2.55, max(cBase, cDisp)) * uwSkyMask * causticDepthMask;
			float cR = clamp(mix(cBase, cDisp, 0.12) * (1.0 + 0.32 * causticPeak), 1e-5, 3.8);
			float cG = clamp(mix(cBase, cDisp, 0.48) * (1.0 + 0.36 * causticPeak), 1e-5, 3.8);
			float cB = clamp(mix(cBase, cDisp, 0.85) * (1.0 + 0.40 * causticPeak), 1e-5, 3.8);
			vec3 causticRgb = vec3(
				pow(max(mix(1.0, cR, causticBlend), 1e-5), WATER_CAUSTICS_STRENGTH),
				pow(max(mix(1.0, cG, causticBlend), 1e-5), WATER_CAUSTICS_STRENGTH),
				pow(max(mix(1.0, cB, causticBlend), 1e-5), WATER_CAUSTICS_STRENGTH)
			);
			vec3 causticTint = mix(vec3(1.0), mix(vec3(0.95, 1.02, 1.08), vec3(1.14, 1.24, 1.28), causticPeak), causticBlend);
			DirectLightColor *= causticRgb * causticTint;
		}

		// Shadow-sculpted crystalline aqua bounce on coral/kelp/anemones/manta undersides
		float upFacing = clamp(slopednormal.y * 0.5 + 0.5, 0.0, 1.0);
		float sunFacingBounce = 0.55 + 0.45 * clamp(dot(slopednormal, WsunVec), 0.0, 1.0);
		vec3 uwAquaBounce = vec3(0.88, 1.12, 1.22) * (1.0 + 0.26 * causticPeak * upFacing * sunFacingBounce);
		AmbientLightColor *= mix(vec3(1.0), uwAquaBounce, causticBlend);
	}

	if (swappedDepth < 1.0) {

		// idk why this do
		feetPlayerPos += gbufferModelViewInverse[3].xyz;

	////////////////////////////////////////////////////////////////////////////////////////////
	///////////////////////////////////	    FILTER STUFF      //////////////////////////////////
	////////////////////////////////////////////////////////////////////////////////////////////

		#if defined DISTANT_HORIZONS && defined DH_AMBIENT_OCCLUSION
			BilateralUpscale_REUSE_Z(colortex3,	colortex14, colortex12, gl_FragCoord.xy-1.5, DH_mixedLinearZ, SSAO_SSS, filteredShadow, hand);
		#else
			BilateralUpscale_REUSE_Z(colortex3,	colortex14, depthtex0, gl_FragCoord.xy-1.5, ld(z0), SSAO_SSS, filteredShadow, hand);
		#endif

		float ShadowBlockerDepth = filteredShadow.y;

	////////////////////////////////////////////////////////////////////////////////////
	/////////////////////////////	MAJOR LIGHTSOURCE STUFF 	////////////////////////
	////////////////////////////////////////////////////////////////////////////////////

		#ifdef OVERWORLD_SHADER

			float LM_shadowMapFallback =  clamp(lightmap.y, 0.0,1.0);

			float LightningPhase = 0.0;
			float lm10 = lightmap.y * lightmap.y; lm10 = lm10 * lm10 * lightmap.y; lm10 = lm10 * lm10;
			vec3 LightningFlashLighting = Iris_Lightningflash(feetPlayerPos, lightningBoltPosition.xyz, slopednormal, LightningPhase) * lm10;

			NdotL = clamp((-15 + dot(slopednormal, WsunVec)*255.0) / 240.0  ,0.0,1.0);

			// NdotL = 1;
			float flatNormNdotL = clamp((-15 + dot((FlatNormals), WsunVec)*255.0) / 240.0  ,0.0,1.0);

	////////////////////////////////	SHADOWMAP		////////////////////////////////
			// setup shadow projection
			vec3 shadowPlayerPos = toWorldSpace(viewPos);
			if(!hand) GriAndEminShadowFix(shadowPlayerPos, FlatNormals, vanilla_AO, lightmap.y);
			else shadowPlayerPos += FlatNormals * 0.04 + WsunVec * 0.04;

			vec3 projectedShadowPosition = toShadowSpaceProjected(shadowPlayerPos);

			float shadowMapFalloff = smoothstep(0.0, 1.0, min(max(1.0 - length(feetPlayerPos) / (shadowDistance+32.0),0.0)*5.0,1.0));
			float shadowMapFalloff2 = smoothstep(0.0, 1.0, min(max(1.0 - length(feetPlayerPos) / shadowDistance,0.0)*5.0,1.0));

			if(isEyeInWater == 1){
				shadowMapFalloff = 1.0;
				shadowMapFalloff2 = 1.0;
			}

			// un-distort
			float distortFactor = 1.0;
			#ifdef DISTORT_SHADOWMAP
				distortFactor = calcDistort(projectedShadowPosition.xy);
				projectedShadowPosition.xy *= distortFactor;
			#endif

			projectedShadowPosition = projectedShadowPosition * vec3(0.5,0.5,0.5/6.0) + vec3(0.5,0.5,0.5) ;

			#ifdef LPV_SHADOWS
				projectedShadowPosition.xy *= 0.8;
			#endif

			float ShadowAlpha = 0.0; // this is for subsurface scattering later.
			vec3 tintedSunlight = DirectLightColor; // this is for subsurface scattering later.
		
			shadowColor = ComputeShadowMap_COLOR(projectedShadowPosition, distortFactor, noise_2, filteredShadow.x, flatNormNdotL, shadowMapFalloff, DirectLightColor, ShadowAlpha, tintedSunlight, LabSSS > 0.0,Shadows);
		
			// transition to fallback lightmap shadow mask.
			shadowColor *= mix(isWater ? lightLeakFix : LM_shadowMapFallback, 1.0, shadowMapFalloff2);

			#ifdef OLD_LIGHTLEAK_FIX
				if(isEyeInWater != 1) shadowColor *= lightLeakFix; // light leak fix
			#else
				// Guard deep subterranean caverns against stray sunlight shadow leakage
				if(isEyeInWater != 1 && caveUnderground > 1e-4) shadowColor *= mix(1.0, lightLeakFix, caveUnderground);
			#endif
		
	////////////////////////////////	SUN SSS		////////////////////////////////
	
			#if SSS_TYPE != 0
				float sunSSS_density = LabSSS;
				float SSS_shadow = ShadowAlpha;
			
				#ifdef DISTANT_HORIZONS
					shadowMapFalloff2 = smoothstep(0.0, 1.0, min(max(1.0 - length(feetPlayerPos) / min(shadowDistance, max(far-32.0,32.0)),0.0)*5.0,1.0));
				#endif

				#ifndef RENDER_ENTITY_SHADOWS
					if(entities) sunSSS_density = 0.0;
				#endif

				#ifdef SCREENSPACE_CONTACT_SHADOWS
					if (!hand && ((NdotL > 0.0 && max3(shadowColor) > 1e-5) || sunSSS_density > 1e-5)) {
						vec2 SS_directLight = SSRT_Shadows(toScreenSpace_DH(texcoord/RENDER_SCALE, z, DH_depth1), isDHrange, safeNormalize(WsunVec*mat3(gbufferModelViewInverse)), interleaved_gradientNoise_temporal(), sunSSS_density > 0.0 && shadowMapFalloff2 < 1.0, hand);

						// combine shadowmap with a minumum shadow determined by the screenspace shadows.
						shadowColor *= SS_directLight.r;
						ShadowBlockerDepth = max(ShadowBlockerDepth, SS_directLight.g*(1.0-shadowMapFalloff2));
					} else {
						ShadowBlockerDepth = max(ShadowBlockerDepth, (1.0-shadowMapFalloff2) * 10.0);
					}
				#else
					ShadowBlockerDepth = max(ShadowBlockerDepth, (1.0-shadowMapFalloff2) * 10.0);
				#endif

				if (sunSSS_density > 1e-5) {
					#ifdef TRANSLUCENT_COLORED_SHADOWS
						SSSColor = tintedSunlight;
					#else
						SSSColor = DirectLightColor;
					#endif
					SSSColor *= SubsurfaceScattering_sun(albedo, ShadowBlockerDepth, sunSSS_density, clamp(dot(feetPlayerPos_normalized, WsunVec),0.0,1.0), SSS_shadow, shadowMapFalloff2);
					if(isEyeInWater != 1) SSSColor *= lightLeakFix;
				} else {
					SSSColor = vec3(0.0);
				}

				if (max3(shadowColor) > 1e-5 || max3(SSSColor) > 1e-5) {
					float cloudShadows = GetCloudShadow(feetPlayerPos.xyz + cameraPosition, WsunVec);
					shadowColor *= cloudShadows;
					SSSColor *= cloudShadow*cloudShadows;
				}
			#endif
		#endif

		#ifdef END_SHADER
			float vortexBounds = clamp(vortexBoundRange - length(feetPlayerPos+cameraPosition), 0.0,1.0);
			vec3 lightPos = LightSourcePosition(feetPlayerPos+cameraPosition, cameraPosition,vortexBounds);

			float lightningflash = texelFetch(colortex4,ivec2(1,1),0).x/150.0;
			vec3 lightColors = LightSourceColors(vortexBounds, lightningflash);

			float end_NdotL = clamp(dot(slopednormal, safeNormalize(-lightPos))*0.5+0.5,0.0,1.0);
			end_NdotL *= end_NdotL;

			float fogShadow = GetEndFogShadow(feetPlayerPos+cameraPosition, lightPos);
			float endPhase = endFogPhase(lightPos);

			Direct_lighting += lightColors * endPhase * end_NdotL * fogShadow;
		#endif

	/////////////////////////////////////////////////////////////////////////////////
	/////////////////////////////	INDIRECT LIGHTING 	/////////////////////////////
	/////////////////////////////////////////////////////////////////////////////////

		#ifdef OVERWORLD_SHADER
			float skylight = 1.0;
		
			float ssaoSafe = clamp(SSAO_SSS.x, 0.0, 1.0);
			#if indirect_effect == 0 || indirect_effect == 1 || indirect_effect == 2

				vec3 indirectNormal = slopednormal / max(dot(abs(slopednormal),vec3(1.0)), 1e-6);

				float SkylightDir = indirectNormal.y;
				if(isGrass) SkylightDir = 1.0;
				
				SkylightDir = clamp(SkylightDir*0.7+0.3, 0.0, mix(1.0, ssaoSafe, 0.25) * 0.7 + 0.3);

				skylight = mix(0.2 + 2.3*(1.0-lightmap.y), 2.5, SkylightDir);

			#elif indirect_effect == 3
				skylight = 2.5;
			#endif
			
			Indirect_lighting += doIndirectLighting(AmbientLightColor * skylight, MinimumLightColor, lightmap.y);
		#endif

		#ifdef NETHER_SHADER
			Indirect_lighting = volumetricsFromTex(safeNormalize(normal), colortex4, 6).rgb / 1200.0;
			vec3 up = volumetricsFromTex(vec3(0.0,1.0,0.0), colortex4, 6).rgb / 1200.0;
			
			#if indirect_effect == 1
				float ssaoSafeNether = clamp(SSAO_SSS.x, 0.0, 1.0);
				float ssaoNetherRoot = 1.0 - sqrt(max(1.0 - ssaoSafeNether, 0.0));
				Indirect_lighting = mix(up, Indirect_lighting,  clamp(ssaoNetherRoot * ssaoNetherRoot,0.0,1.0));
			#endif
			
			AmbientLightColor = Indirect_lighting;
		#endif
		
		#ifdef END_SHADER
			float ssaoSafeEnd = clamp(SSAO_SSS.x, 0.0, 1.0);
			float ssaoEndRoot = 1.0 - sqrt(max(1.0 - ssaoSafeEnd, 0.0));
			Indirect_lighting = vec3(0.3,0.6,1.0);
			Indirect_lighting = Indirect_lighting + 0.7*mix(-Indirect_lighting, Indirect_lighting * dot(slopednormal, feetPlayerPos_normalized), clamp(ssaoEndRoot * ssaoEndRoot,0.0,1.0));
			Indirect_lighting *= 0.1;

			Indirect_lighting += lightColors * (endPhase*endPhase) * (1.0-exp(vec3(0.6,2.0,2.0) * -(endPhase*0.01))) /1000.0;
		#endif
		
		#ifdef IS_LPV_ENABLED
			vec3 normalOffset = vec3(0.0);

			if (any(greaterThan(abs(FlatNormals), vec3(1.0e-6))))
				normalOffset = 0.5*(FlatNormals);

			#if LPV_NORMAL_STRENGTH > 0
				vec3 texNormalOffset = -normalOffset + slopednormal;
				normalOffset = mix(normalOffset, texNormalOffset, (LPV_NORMAL_STRENGTH*0.01));
			#endif

			float flatLenSq = dot(FlatNormals, FlatNormals);
			if (flatLenSq > 1.0e-6) {
				vec3 unitFlat = FlatNormals * inversesqrt(flatLenSq);
				float flatProj = dot(normalOffset, unitFlat);
				if (flatProj < 0.35)
					normalOffset += unitFlat * (0.35 - flatProj);
			}

			vec3 lpvPos = GetLpvPosition(feetPlayerPos) + normalOffset;
		#else
			const vec3 lpvPos = vec3(0.0);
		#endif

		vec3 blockLightColor = doBlockLightLighting(vec3(TORCH_R,TORCH_G,TORCH_B), lightmap.x, feetPlayerPos, lpvPos, FlatNormals);
		#if indirect_effect == 0 || indirect_effect == 1 || indirect_effect == 2
			vec3 baseIndirect = Indirect_lighting;
		#endif
		Indirect_lighting += blockLightColor;

	/////////////////////////////////////////////////////////////////////////////////////
	/////////////////////////////	EFFECTS FOR INDIRECT	/////////////////////////////
	/////////////////////////////////////////////////////////////////////////////////////

		float SkySSS = 1.0;
		vec3 AO = vec3(1.0);

		#if indirect_effect == 0
			float vaoBase = clamp(1.0 - vanilla_AO*vanilla_AO, 0.0, 1.0);
			float vao2 = vaoBase * vaoBase;
			AO = vec3(mix(1.0, vao2, 0.35));
			Indirect_lighting = baseIndirect * AO + blockLightColor;

		#elif indirect_effect == 1
			SkySSS = SSAO_SSS.y;
			float ssaoClamped = clamp(SSAO_SSS.x, 0.0, 1.0);
			float ssaoSq = ssaoClamped * ssaoClamped;
			float SSAO_curve = mix(1.0, ssaoSq, 0.25);

			AO = vec3(SSAO_curve);
			Indirect_lighting = baseIndirect * AO + blockLightColor;

		// GTAO... this is so dumb but whatevverrr
		#elif indirect_effect == 2
			float vaoBase2 = clamp(1.0 - vanilla_AO*vanilla_AO, 0.0, 1.0);
			float vao2Sq = vaoBase2 * vaoBase2;
			float vanillaAO_curve = vao2Sq;

			vec2 r2 = fract(R2_samples((frameCounter%40000) + frameCounter*2) + bnoise);
			float GTAO =  !hand ? ambient_occlusion(vec3(texcoord/RENDER_SCALE-TAA_Offset*texelSize*0.5, z), viewPos, worldToView(slopednormal), r2) : 1.0;

			AO = vec3(mix(1.0, min(vanillaAO_curve, GTAO), 0.35));
			Indirect_lighting = baseIndirect * AO + blockLightColor;

		// SSGI
		#elif indirect_effect == 3
			if(!hand) Indirect_lighting = ApplySSRT(Indirect_lighting, blockLightColor, MinimumLightColor, viewPos, normal, vec3(bnoise, noise_2), lightmap.y, isGrass, isDHrange);
		#endif

		vec4 flashLightSpecularData = vec4(0.0);
		#ifdef FLASHLIGHT
			vec3 newViewPos = viewPos;

			float flashlightshadows = SSRT_FlashLight_Shadows(toScreenSpace_DH(texcoord/RENDER_SCALE, z, DH_depth1), isDHrange, newViewPos, interleaved_gradientNoise_temporal());

			vec3 ssrtFLASHLIGHT = calculateFlashlight(texcoord, viewPos, albedoSmooth, slopednormal, flashLightSpecularData, hand);
			Indirect_lighting += ssrtFLASHLIGHT;
		#endif

	////////////////////////////////////////////////////////////////////////////////
	///////////////////////// SUB SURFACE SCATTERING	/////////////////////////
	////////////////////////////////////////////////////////////////////////////////
	
	/////////////////////////////	SKY SSS /////////////////////////////

		#if defined Ambient_SSS && defined OVERWORLD_SHADER && indirect_effect == 1
			if (!hand && LabSSS > 1e-5){
				vec3 ambientColor = AmbientLightColor * ambientsss_brightness * ambient_brightness * 3.0;

				Indirect_SSS = SubsurfaceScattering_sky(albedo, SkySSS, LabSSS);
				Indirect_SSS *= lightmap.y;

				// if(texcoord.x>0.5) oIndirect_SSS *= 0.0;
				// apply to ambient light.

				float thingy = pow(max(SkySSS, 0.0), 3.5);
				float omt = 1.0 - thingy;
				float omt2 = omt * omt;
				thingy = 1.0 - omt2 * omt2 * omt;

				Indirect_lighting = Indirect_lighting + Indirect_SSS * ambientColor;
				// Indirect_lighting = max(Indirect_lighting, Indirect_SSS * ambientColor);
				// Indirect_lighting += Indirect_SSS * ambientColor;

				// #ifdef OVERWORLD_SHADER
				// 	if(LabSSS > 0.0) Indirect_lighting += (1.0-SkySSS) * LightningPhase * lightningEffect * pow(lightmap.y,10);
				// #endif
			}
		#endif
	
	/////////////////////////////////////////////////////////////////////////
	/////////////////////////////	FINALIZE	/////////////////////////////
	/////////////////////////////////////////////////////////////////////////

		#ifdef SSS_view
			albedo = vec3(1);
			NdotL = 0;
		#endif

		#ifdef END_SHADER
			Direct_lighting *= AO;
		#endif

		#ifdef OVERWORLD_SHADER
			#ifdef AO_in_sunlight
				Direct_lighting = shadowColor*NdotL*(AO*0.7+0.3) + SSSColor * (1.0-NdotL);
			#else
				Direct_lighting = shadowColor*NdotL + SSSColor * (1.0-NdotL);
			#endif

			#ifdef DEFERRED_SPECULAR
				if(!hand && !entities && !isMoltenLatex) applyPuddles(feetPlayerPos + cameraPosition, FlatNormals, lightmap.y, isWater, albedo, normal, SpecularTex.r, SpecularTex.g);
			#endif
		#endif

		vec3 FINAL_COLOR = (Indirect_lighting + Direct_lighting) * albedo;

		if (isMoltenLatex) {
			// Molten Black Latex Lava: pitch-black glossy obsidian crust + single-pass crimson-amber molten veins.
			// Attenuate self-LPV/SSGI diffuse washout on the cooled crust and avoid double-emitting through Emission().
			float moltenVein = (SpecularTex.a > 1e-4 && SpecularTex.a < 254.5 / 255.0) ? SpecularTex.a : 0.0;
			float veinCore = smoothstep(0.16, 0.85, moltenVein);
			float crustMaskInit = 1.0 - smoothstep(0.10, 0.55, moltenVein);
			vec3 cappedDiffuse = (Indirect_lighting * 0.22 + Direct_lighting * 0.45) * albedo;
			vec3 darkCrust = cappedDiffuse * (0.35 + 0.65 * (1.0 - crustMaskInit)) * vec3(0.45, 0.42, 0.50);
			// Rich volcanic crimson -> molten magma-amber gradient (strictly clamped below whiteout/peach shoulder)
			vec3 veinHue = mix(vec3(0.88, 0.06, 0.14), vec3(1.45, 0.34, 0.06), veinCore);
			vec3 veinTint = mix(max(albedo, vec3(0.02)) * vec3(1.25, 0.45, 0.40), veinHue, 0.78);
			float veinBoost = moltenVein * (0.55 + 0.65 * veinCore);
			vec3 veinGlow = veinTint * (veinBoost / (1.0 + veinBoost * 0.62));
			FINAL_COLOR = mix(darkCrust, veinGlow, smoothstep(0.06, 0.42, moltenVein)) + veinGlow * (0.28 * veinCore);
		} else {
			Emission(FINAL_COLOR, albedo, SpecularTex.a);
			if (isBiolumSurface) {
				// Subtle organic living shimmer on bioluminescent flora, emissive spire tips, and glowing crystals
				float bioEmit = (SpecularTex.a > 1e-4 && SpecularTex.a < 254.5 / 255.0) ? SpecularTex.a : 0.0;
				if (bioEmit > 0.02) {
					vec3 bioWorldPos = feetPlayerPos + cameraPosition;
					float bioPulse = 0.93 + 0.07 * sin(frameTimeCounter * 1.35 + dot(bioWorldPos, vec3(0.42, 0.28, 0.42)));
					float bioBoost = bioEmit * (isEyeInWater == 1 ? 0.58 : 0.36) * bioPulse;
					vec3 bioChroma = max(albedo, vec3(0.0));
					float bioPeak = max(bioChroma.r, max(bioChroma.g, bioChroma.b));
					if (bioPeak > 1e-4) {
						vec3 richHue = mix(bioChroma, bioChroma * (1.15 / max(bioPeak, 0.35)), 0.35);
						FINAL_COLOR += richHue * (bioBoost / (1.0 + bioBoost * 0.35));
					}
				}
			}
		}

		if(lightningBolt) FINAL_COLOR = vec3(77.0, 153.0, 255.0);

		#ifdef DEFERRED_SPECULAR	
			vec3 specularNoises = vec3(BN.xy, blueNoise());
			vec3 specularNormal = normal;
			if (dot(normal, (feetPlayerPos_normalized)) > 0.0) specularNormal = FlatNormals;
			
			if (isMoltenLatex) {
				// Keep deferred specular tight & dark-obsidian on Molten Black Latex Lava (prevent pale sky/LPV washout)
				vec3 preSpecMolten = FINAL_COLOR;
				vec3 reflMolten = specularReflections(viewPos, feetPlayerPos_normalized, WsunVec, specularNoises, specularNormal, min(SpecularTex.r, 0.80), SpecularTex.g, albedo * 0.35, preSpecMolten, shadowColor, lightmap.y, hand, flashLightSpecularData);
				FINAL_COLOR = mix(preSpecMolten, reflMolten, 0.28);
			} else {
				FINAL_COLOR = specularReflections(viewPos, feetPlayerPos_normalized, WsunVec, specularNoises, specularNormal, SpecularTex.r, SpecularTex.g, albedo, FINAL_COLOR, shadowColor, lightmap.y, hand, flashLightSpecularData);
			}

			#ifdef OVERWORLD_SHADER
				// Glossy dielectric latex clearcoat Fresnel rim & tight liquid-vinyl micro-specular highlight
				float latexGlossMask = smoothstep(0.68, 0.88, SpecularTex.r)
					* smoothstep(0.035, 0.11, SpecularTex.g)
					* (1.0 - step(229.5 / 255.0, SpecularTex.g));
				if (isMoltenLatex) {
					float moltenVeinSpec = (SpecularTex.a > 1e-4 && SpecularTex.a < 254.5 / 255.0) ? SpecularTex.a : 0.0;
					float crustMask = 1.0 - smoothstep(0.14, 0.60, moltenVeinSpec);
					vec3 viewDirM = -feetPlayerPos_normalized;
					float ndotvM = clamp(dot(specularNormal, viewDirM), 0.0, 1.0);
					float omvM = 1.0 - ndotvM;
					float omvM2 = omvM * omvM;
					float fresnelM = omvM2 * omvM2 * omvM;

					// Subtle grazing-angle obsidian mirror sheen (NO straight-on sky/LPV washout)
					vec3 reflSky = skyFromTex(reflect(feetPlayerPos_normalized, specularNormal), colortex4) / 1200.0;
					if (any(isnan(reflSky)) || any(isinf(reflSky))) reflSky = vec3(0.0);
					vec3 obsidianMirror = min(max(reflSky, vec3(0.0)), vec3(0.65)) * (0.14 * clamp(lightmap.y, 0.12, 1.0))
						+ vec3(0.09, 0.012, 0.025) * (0.15 + 0.25 * caveAmbientMask);
					FINAL_COLOR += obsidianMirror * (0.02 + 0.62 * fresnelM) * crustMask;

					// Razor-sharp obsidian-latex specular glint (pure multiply chain = ndoth^64, zero pow)
					if (max3(shadowColor) > 1e-5 && dot(specularNormal, WsunVec) > 0.0) {
						vec3 halfM = safeNormalize(WsunVec + viewDirM);
						float ndhM = clamp(dot(specularNormal, halfM), 0.0, 1.0);
						float m2 = ndhM * ndhM;
						float m4 = m2 * m2;
						float m8 = m4 * m4;
						float m16 = m8 * m8;
						float m32 = m16 * m16;
						float m64 = m32 * m32;
						FINAL_COLOR += shadowColor * (m64 * (0.22 + 0.28 * fresnelM) * crustMask);
					}
				} else if (latexGlossMask > 1e-3 && !isWater) {
					vec3 viewDirW = -feetPlayerPos_normalized;
					float ndotv = clamp(dot(specularNormal, viewDirW), 0.0, 1.0);
					float omv = 1.0 - ndotv;
					float omv2 = omv * omv;
					float fresnelRim = omv2 * omv2 * omv;
					float handScale = hand ? 0.55 : 1.0;

					// Shaded-canopy / twilight sky clearcoat sheen & local crystal/neon/molten cavern rim
					vec3 skyCoat = skyFromTex(reflect(feetPlayerPos_normalized, specularNormal), colortex4) / 1200.0;
					if (any(isnan(skyCoat)) || any(isinf(skyCoat))) skyCoat = vec3(0.0);
					float localRimGain = mix(0.22, 0.28, caveAmbientMask);
					vec3 clearcoatEnv = max(skyCoat, vec3(0.0)) * (0.18 * smoothstep(0.10, 0.85, lightmap.y))
						+ max(blockLightColor, vec3(0.0)) * localRimGain;
					FINAL_COLOR += clearcoatEnv * fresnelRim * latexGlossMask * handScale;

					// Tight liquid-vinyl pinpoint highlight (pure multiply chain = ndoth^32, zero pow)
					if (max3(shadowColor) > 1e-5 && dot(specularNormal, WsunVec) > 0.0) {
						vec3 halfVec = safeNormalize(WsunVec + viewDirW);
						float ndoth = clamp(dot(specularNormal, halfVec), 0.0, 1.0);
						float h2 = ndoth * ndoth;
						float h4 = h2 * h2;
						float h8 = h4 * h4;
						float h16 = h8 * h8;
						float h32 = h16 * h16;
						FINAL_COLOR += shadowColor * (h32 * (0.14 + 0.16 * fresnelRim) * latexGlossMask * handScale);
					}
				}
			#endif
		#endif

		if (any(isnan(FINAL_COLOR)) || any(isinf(FINAL_COLOR))) FINAL_COLOR = vec3(0.0);
		gl_FragData[0].rgb = clamp(FINAL_COLOR, 0.0, 65000.0);
	}else{
		vec3 Background = vec3(0.0);

		#ifdef OVERWORLD_SHADER
			float agY = clamp(feetPlayerPos_normalized.y + 0.025, 0.0, 1.0);
			float atmosphereGround = 1.0 - exp2(-50.0 * (agY * agY)); // darken the ground in the sky.

			#if RESOURCEPACK_SKY == 0 || RESOURCEPACK_SKY == 1 || RESOURCEPACK_SKY == 3
				vec3 orbitstar = safeNormalize(mat3(gbufferModelViewInverse) * toScreenSpace(vec3(texcoord/RENDER_SCALE,1.0)));
				float radiance = 2.39996 - worldTime/24000.0 * STAR_MOVEMENT_MULT;
				mat2 rotationMatrix  = mat2(vec2(cos(radiance), -sin(radiance)), vec2(sin(radiance), cos(radiance)));
				orbitstar.xy *= rotationMatrix;

 				#ifdef TWILIGHT_FOREST_FLAG
 					Background += stars(orbitstar) * 100.0;
   				#else
 					if (unsigned_WsunVec.y < 0.0) {
 						Background += stars(orbitstar) * 10.0 * clamp(-unsigned_WsunVec.y*2.0,0.0,1.0);
 					}
 				#endif

				#if !defined ambientLight_only && (RESOURCEPACK_SKY == 0 || RESOURCEPACK_SKY == 1)

					Background += drawSun(dot(unsigned_WsunVec, feetPlayerPos_normalized), 0, DirectLightColor,vec3(0.0));

					vec3 moonLightCol = moonCol / 2400.0;

					Background += drawMoon(feetPlayerPos_normalized, WmoonVec, moonLightCol, Background); 
				#endif

				Background *= atmosphereGround;
			#endif

			// Latex Dimension surreal ringed celestial planet, twin crescent, rose-violet aurora & twilight stars
			{
				float latexDayMix = smoothstep(-0.08, 0.22, unsigned_WsunVec.y);
				float latexNightMix = 1.0 - latexDayMix;

				// Crisp pearl-rose shimmering stars throughout velvety rose-plum twilight & night
				if (latexNightMix > 0.02) {
					vec3 latexOrbitStar = feetPlayerPos_normalized;
					float latexStarRad = 2.39996 - float(worldTime) / 24000.0 * STAR_MOVEMENT_MULT;
					mat2 latexStarRot = mat2(vec2(cos(latexStarRad), -sin(latexStarRad)), vec2(sin(latexStarRad), cos(latexStarRad)));
					latexOrbitStar.xy *= latexStarRot;
					float starTwinkle = 0.84 + 0.16 * sin(frameTimeCounter * 2.4 + dot(latexOrbitStar, vec3(37.0, 53.0, 71.0)));
					vec3 starSparkle = stars(latexOrbitStar) * vec3(1.10, 0.88, 1.08) * (15.0 * latexNightMix * starTwinkle) * atmosphereGround;
					Background += starSparkle;
				}

				// Surreal dark-pearl ringed celestial planet & companion crescent moon
				vec4 latexCelestials = drawLatexCelestials(feetPlayerPos_normalized, unsigned_WsunVec, float(worldTime), latexDayMix, latexNightMix);
				Background = Background * (1.0 - latexCelestials.a) + latexCelestials.rgb * atmosphereGround;

				// Iridescent rose-violet upper-dome aurora shimmer (replaces default overworld aurora pass)
				Background += drawLatexAurora(feetPlayerPos_normalized, noise, latexDayMix, latexNightMix) * max(AURORA_BRIGHTNESS, 0.65);

				// Harmonized twilight Belt-of-Venus & nocturnal rose-magenta horizon glow
				float latexTwilight = clamp(4.0 * latexDayMix * latexNightMix, 0.0, 1.0);
				float horizonRing = exp(-14.0 * max(feetPlayerPos_normalized.y, 0.0)) * smoothstep(-0.06, 0.04, feetPlayerPos_normalized.y);
				Background += (vec3(0.11, 0.026, 0.082) * latexNightMix + vec3(0.15, 0.058, 0.105) * latexTwilight) * horizonRing;
			}

			#if RAINBOW == 1 || RAINBOW == 2
				vec3 rainbow = drawRainbow(viewPos, feetPlayerPos_normalized, noise);
				if(isEyeInWater == 0) Background += rainbow * RAINBOW_STRENGTH;
			#endif

			#ifndef ISOLATE_RESOURCEPACK_SKY
				vec3 Sky = skyFromTex(feetPlayerPos_normalized, colortex4)/1200.0 * Sky_Brightness;
				Background += Sky;
			#endif

			#if RESOURCEPACK_SKY == 1 || RESOURCEPACK_SKY == 2 || RESOURCEPACK_SKY == 3
				vec3 resourcePackskyBox = skyboxCol * 50.0 * clamp(unsigned_WsunVec.y * 255.0, 0.1, 1.0);

				#if defined SKY_GROUND && !defined ISOLATE_RESOURCEPACK_SKY
					resourcePackskyBox *= atmosphereGround;
				#endif

				Background += resourcePackskyBox;
			#endif
		#endif

		#ifdef END_SHADER
			Background += stars(feetPlayerPos_normalized) * 20.0;
		#endif

		vec3 finalBg = fp10Dither(Background, triangularize(noise_2));
		if (any(isnan(finalBg)) || any(isinf(finalBg))) finalBg = vec3(0.0);
		gl_FragData[0].rgb = clamp(finalBg, 0.0, 65000.0);
	}

	if(translucentMasks > 0.0 && isEyeInWater != 1){
		// Preserve bioluminescent coral, kelp, crystals, and glowing aquatic creatures seen through water surface
		float surfaceEmit = (SpecularTex.a > 1e-4 && SpecularTex.a < 254.5 / 255.0) ? SpecularTex.a : 0.0;
		float uwBioPreserve = clamp(smoothstep(0.08, 0.55, surfaceEmit) + (isBiolumSurface ? 0.35 : 0.0), 0.0, 1.0);
		vec3 effectiveAbsorb = mix(Absorbtion, sqrt(max(Absorbtion, vec3(1e-4))), uwBioPreserve * 0.68);
		gl_FragData[0].rgb *= effectiveAbsorb;

		#ifdef DISTANT_HORIZONS
			vec4 vlBehingTranslucents = BilateralUpscale_VLFOG(colortex13, colortex12, gl_FragCoord.xy - 1.5, DH_mixedLinearZ);
		#else
			vec4 vlBehingTranslucents = BilateralUpscale_VLFOG(colortex13, depthtex1, gl_FragCoord.xy - 1.5, ld(z));
		#endif
		#ifdef OVERWORLD_SHADER
			if (swappedDepth < 1.0 && eyeSkyFactor < 0.999) {
				float vlCavernAtten = 1.0 - eyeSkyFactor;
				vlBehingTranslucents.rgb *= mix(1.0, 0.10, vlCavernAtten);
				vlBehingTranslucents.a = mix(vlBehingTranslucents.a, 1.0, vlCavernAtten);
			}
		#endif

		gl_FragData[0].rgb = gl_FragData[0].rgb * vlBehingTranslucents.a + vlBehingTranslucents.rgb;
	}

	////// DEBUG VIEW STUFF
	#if DEBUG_VIEW == debug_SHADOWMAP	
		gl_FragData[0].rgb = vec3(1.0) * (Shadows * 0.9 + 0.1);
		
		if(dot(feetPlayerPos_normalized, unsigned_WsunVec) > 0.999 ) gl_FragData[0].rgb = vec3(10,10,0);
		if(dot(feetPlayerPos_normalized, -WmoonVec) > 0.999 ) gl_FragData[0].rgb = vec3(1,1,10);
	#elif DEBUG_VIEW == debug_NORMALS
		if(swappedDepth >= 1.0) Direct_lighting = vec3(1.0);
		gl_FragData[0].rgb = normal ;
	#elif DEBUG_VIEW == debug_SPECULAR
		if(swappedDepth >= 1.0) Direct_lighting = vec3(1.0);
		gl_FragData[0].rgb = SpecularTex.rgb;
	#elif DEBUG_VIEW == debug_INDIRECT
		if(swappedDepth >= 1.0) Direct_lighting = vec3(5.0);
		gl_FragData[0].rgb = Indirect_lighting;
	#elif DEBUG_VIEW == debug_DIRECT
		if(swappedDepth < 1.0) gl_FragData[0].rgb = vec3(NdotL);
	#elif DEBUG_VIEW == debug_VIEW_POSITION
		gl_FragData[0].rgb = viewPos * 0.001;
	#elif DEBUG_VIEW == debug_FILTERED_STUFF
		if(hideGUI == 0){
			float value = pow(max(SSAO_SSS.y, 0.0), 3.5);
			float omv = 1.0 - value;
			float omv2 = omv * omv;
			value = 1.0 - omv2 * omv2 * omv;

			if(hideGUI == 1) {
				float a2 = SSAO_SSS.x * SSAO_SSS.x;
				value = a2 * a2 * a2;
			}
			gl_FragData[0].rgb = vec3(value);

			if(swappedDepth >= 1.0) gl_FragData[0].rgb  = vec3(1.0);
		}
	#endif

	/* RENDERTARGETS:3 */
}
