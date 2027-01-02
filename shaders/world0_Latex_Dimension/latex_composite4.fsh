#include "/lib/settings.glsl"
#include "/lib/util.glsl"
#include "/lib/dither.glsl"

flat in vec3 zMults;

flat in vec2 TAA_Offset;
flat in vec3 WsunVec;

#if defined(OVERWORLD_SHADER) && defined(BorderFog)
	flat in vec3 skyGroundColor;
#endif

uniform sampler2D depthtex0;
uniform sampler2D depthtex1;

#ifdef DISTANT_HORIZONS
	uniform sampler2D dhDepthTex;
	uniform sampler2D dhDepthTex1;
#endif

uniform sampler2D colortex0;
uniform sampler2D colortex1;
uniform sampler2D colortex2;
uniform sampler2D colortex3;
uniform sampler2D colortex4;
uniform sampler2D colortex5;
uniform sampler2D colortex6;
uniform sampler2D colortex7;
uniform sampler2D colortex8;
uniform sampler2D colortex9;
uniform sampler2D colortex10;
uniform sampler2D colortex11;
uniform sampler2D colortex12;
uniform sampler2D colortex13;
uniform sampler2D colortex14;
uniform sampler2D colortex15;
uniform vec2 texelSize;

uniform float viewHeight;
uniform float viewWidth;
uniform vec3 sunVec;
uniform float frameTimeCounter;
uniform float far;
uniform float near;
uniform float farPlane;

uniform int hideGUI;
uniform int dhRenderDistance;
uniform int isEyeInWater;
uniform ivec2 eyeBrightnessSmooth;
uniform ivec2 eyeBrightness;
uniform float rainStrength;
uniform float blindness;
uniform float darknessFactor;
uniform float darknessLightFactor;
uniform float caveDetection;

#include "/lib/waterBump.glsl"
#include "/lib/res_params.glsl"

#ifdef OVERWORLD_SHADER
	#include "/lib/climate_settings.glsl"
#endif

#include "/lib/sky_gradient.glsl"
#include "/lib/projections.glsl"

uniform float eyeAltitude;
uniform float sunElevation;
uniform vec3 fogColor;

float ld(float depth) {
	return 1.0 / (zMults.y - depth * zMults.z);		// (-depth * (far - near)) = (2.0 * near)/ld - far - near
}

#include "/lib/DistantHorizons_projections.glsl"

vec4 blueNoise(vec2 coord){
	return texelFetch(colortex6, ivec2(coord)%512 , 0) ;
}

vec3 normVec (vec3 vec){
	return vec*inversesqrt(max(dot(vec,vec), 1e-8));
}

float linearizeDepthFast(const in float depth, const in float near, const in float far) {
	return (near * far) / (depth * (near - far) + far);
}

vec3 doRefractionEffect(inout vec2 texcoord, vec2 normal, float linearDistance, bool isReflectiveEntity){
  
	// make the tangent space normals match the directions of the texcoord UV, this greatly improves the refraction effect.
	vec2 UVNormal = vec2(normal.x,-normal.y);
  
	float refractionMult = 0.3 / (1.0 + linearDistance);
	float diffractionMult = 0.035;
	float smudgeMult = 1.0;

	if(isReflectiveEntity) refractionMult *= 0.5;

	// for diffraction, i wanted to know *when* normals were at an angle, not what the
	float clampValue = 0.2;
	vec2 abberationOffset = (clamp(UVNormal,-clampValue, clampValue)/clampValue) * diffractionMult;

	// return vec3(abs(abberationOffset), 0.0);

	#ifdef REFRACTION_SMUDGE
		vec2 directionalSmudge = abberationOffset * (blueNoise()-0.5) * smudgeMult;
	#else
		vec2 directionalSmudge = vec2(0.0);
	#endif

	vec2 refractedUV = texcoord - (UVNormal + directionalSmudge)*refractionMult;

	#ifdef FAKE_DISPERSION_EFFECT
		refractionMult *= min(decodeVec2(texelFetch(colortex11, ivec2((texcoord - ((UVNormal + abberationOffset) + directionalSmudge)*refractionMult)/texelSize),0).b).g,
							decodeVec2(texelFetch(colortex11, ivec2((texcoord + ((UVNormal + abberationOffset) + directionalSmudge)*refractionMult)/texelSize),0).b).g) > 0.0 ? 1.0 : 0.0;
	#else
		refractionMult *= decodeVec2(texelFetch(colortex11, ivec2(refractedUV/texelSize),0).b).g > 0.0 ? 1.0 : 0.0;
	#endif

	// a max bound around screen edges and edges of the refracted screen
	vec2 vignetteSides = clamp(min((1.0 - refractedUV)/0.05, refractedUV/0.05)+0.5,0.0,1.0);
	float vignette = vignetteSides.x*vignetteSides.y;
	refractionMult *= vignette;

	vec3 color = vec3(0.0);

	#ifdef FAKE_DISPERSION_EFFECT
		ivec2 c3Max = textureSize(colortex3, 0) - 1;
		//// RED
		refractedUV = clamp(texcoord - ((UVNormal + abberationOffset) + directionalSmudge)*refractionMult ,0.0,1.0);
		color.r = texelFetch(colortex3, clamp(ivec2(refractedUV/texelSize), ivec2(0), c3Max),0).r;
		//// GREEN
		refractedUV = clamp(texcoord - (UVNormal + directionalSmudge)*refractionMult ,0.0,1.0);
		color.g = texelFetch(colortex3, clamp(ivec2(refractedUV/texelSize), ivec2(0), c3Max),0).g;
		//// BLUE
		refractedUV = clamp(texcoord - ((UVNormal - abberationOffset) + directionalSmudge)*refractionMult ,0.0,1.0);
		color.b = texelFetch(colortex3, clamp(ivec2(refractedUV/texelSize), ivec2(0), c3Max),0).b;
	#else
		refractedUV = clamp(texcoord - (UVNormal + directionalSmudge)*refractionMult,0.0,1.0);
		color = texture2D(colortex3, refractedUV).rgb;
	#endif

	texcoord = texcoord - (UVNormal + directionalSmudge)*refractionMult;

	return color;
}

vec3 closestToCamera5taps(vec2 texcoord, sampler2D depth){
	vec2 du = vec2(texelSize.x*2., 0.0);
	vec2 dv = vec2(0.0, texelSize.y*2.);

	vec3 dtl = vec3(texcoord,0.) + vec3(-texelSize, 				texture2D(depth, texcoord - dv - du).x);
	vec3 dtr = vec3(texcoord,0.) + vec3( texelSize.x, -texelSize.y, texture2D(depth, texcoord - dv + du).x);
	vec3 dmc = vec3(texcoord,0.) + vec3( 0.0, 0.0, 					texture2D(depth, texcoord).x);
	vec3 dbl = vec3(texcoord,0.) + vec3(-texelSize.x, texelSize.y, 	texture2D(depth, texcoord + dv - du).x);
	vec3 dbr = vec3(texcoord,0.) + vec3( texelSize.x, texelSize.y, 	texture2D(depth, texcoord + dv + du).x);

	vec3 dmin = dmc;
	dmin = dmin.z > dtr.z ? dtr : dmin;
	dmin = dmin.z > dtl.z ? dtl : dmin;
	dmin = dmin.z > dbl.z ? dbl : dmin;
	dmin = dmin.z > dbr.z ? dbr : dmin;
	
	#ifdef TAA_UPSCALING
		dmin.xy = dmin.xy/RENDER_SCALE;
	#endif

	return dmin;
}

vec4 bilateralUpsample(out float outerEdgeResults, float referenceDepth, sampler2D depth){

	vec4 colorSum = vec4(0.0);
	float edgeSum = 0.0;
	float threshold = 0.005;
	bool refIsSky = referenceDepth >= 0.995;

	vec2 vlPos = gl_FragCoord.xy * VL_RENDER_RESOLUTION - 0.5;
	ivec2 baseColor = ivec2(floor(vlPos));
	vec2 frac = clamp(vlPos - vec2(baseColor), 0.0, 1.0);
	ivec2 depthMax = textureSize(depth, 0) - 1;
	ivec2 colorMax = max(ivec2(vec2(textureSize(colortex0, 0)) * VL_RENDER_RESOLUTION) - 1, ivec2(0));

	ivec2[4] OFFSET = ivec2[4] (
		ivec2(0, 0),
		ivec2(1, 0),
		ivec2(0, 1),
		ivec2(1, 1)
	);
	float[4] BILINEAR_W = float[4] (
		(1.0 - frac.x) * (1.0 - frac.y),
		frac.x * (1.0 - frac.y),
		(1.0 - frac.x) * frac.y,
		frac.x * frac.y
	);

	float maxDepthDiff = 0.0;
	bool skyTerrainMismatch = false;
	for(int i = 0; i < 4; i++) {
		ivec2 fetchColor = clamp(baseColor + OFFSET[i], ivec2(0), colorMax);
		// Align with composite2.fsh full-res depth tap: (vec2(fetchColor) + 0.5) / VL_RENDER_RESOLUTION
		ivec2 fetchDepth = clamp(ivec2((vec2(fetchColor) + 0.5) / VL_RENDER_RESOLUTION), ivec2(0), depthMax);
		#ifdef DISTANT_HORIZONS
			float offsetDepth = sqrt(max(texelFetch(depth, fetchDepth, 0).a, 0.0)/65000.0);
		#else
			float offsetDepth = ld(texelFetch(depth, fetchDepth, 0).r);
		#endif

		bool tapIsSky = offsetDepth >= 0.995;
		float diff = abs(offsetDepth - referenceDepth);
		maxDepthDiff = max(maxDepthDiff, diff);
		if (refIsSky != tapIsSky) skyTerrainMismatch = true;

		float edgeDiff = (refIsSky == tapIsSky && diff < threshold) ? max(BILINEAR_W[i], 1e-4) : 0.0;

		vec4 offsetColor = texelFetch(colortex0, fetchColor, 0).rgba;
		colorSum += offsetColor * edgeDiff;
		edgeSum += edgeDiff;
	}

	outerEdgeResults = (skyTerrainMismatch || maxDepthDiff > 0.05) ? 1.0 : 0.0;

	if (edgeSum > 1e-6) {
		return colorSum / edgeSum;
	}

	// Thin distant tree silhouettes can fall between all 4 half-res sky taps: probe 1 ring out for terrain,
	// else return neutral transmittance rather than bleeding sky clouds over trees.
	if (!refIsSky) {
		ivec2[4] RING = ivec2[4] (ivec2(-1, 0), ivec2(2, 0), ivec2(0, -1), ivec2(0, 2));
		for(int i = 0; i < 4; i++) {
			ivec2 fetchColor = clamp(baseColor + RING[i], ivec2(0), colorMax);
			ivec2 fetchDepth = clamp(ivec2((vec2(fetchColor) + 0.5) / VL_RENDER_RESOLUTION), ivec2(0), depthMax);
			#ifdef DISTANT_HORIZONS
				float offsetDepth = sqrt(max(texelFetch(depth, fetchDepth, 0).a, 0.0)/65000.0);
			#else
				float offsetDepth = ld(texelFetch(depth, fetchDepth, 0).r);
			#endif
			if (offsetDepth < 0.995 && abs(offsetDepth - referenceDepth) < 0.05) {
				colorSum += texelFetch(colortex0, fetchColor, 0).rgba;
				edgeSum += 1.0;
			}
		}
		if (edgeSum > 0.5) return colorSum / edgeSum;
		return vec4(0.0, 0.0, 0.0, 1.0);
	}

	return texelFetch(colortex0, clamp(ivec2(gl_FragCoord.xy * VL_RENDER_RESOLUTION), ivec2(0), colorMax), 0).rgba;
}

vec4 VLTemporalFiltering(vec3 viewPos, in float referenceDepth, sampler2D depth, bool isDH){
	vec2 offsetTexcoord = gl_FragCoord.xy * texelSize;
	vec2 VLtexCoord = offsetTexcoord * VL_RENDER_RESOLUTION;

	float outerEdgeResults = 0.0;
	vec4 upsampledCurrentFrame = bilateralUpsample(outerEdgeResults, referenceDepth, depth);
	vec4 currentFrame = outerEdgeResults > 0.5 ? upsampledCurrentFrame : texture2D(colortex0, VLtexCoord);

	if (outerEdgeResults > 0.5) return clamp(upsampledCurrentFrame, 0.0, 65000.0);

	// get previous frames position stuff for UV
	vec3 previousPosition = toPreviousPos(viewPos);
	if (previousPosition.z >= -1e-4) return currentFrame;
	previousPosition = toClipSpace3Prev_DH(previousPosition, isDH);

	vec2 velocity = previousPosition.xy - offsetTexcoord;
	previousPosition.xy = offsetTexcoord + velocity;

	if (previousPosition.z < 0.0 || previousPosition.x < 0.0 || previousPosition.y < 0.0 || previousPosition.x > 1.0 || previousPosition.y > 1.0) return currentFrame;

	vec4 col1 = texture2D(colortex0, VLtexCoord + vec2( texelSize.x, texelSize.y));
	vec4 col2 = texture2D(colortex0, VLtexCoord + vec2( texelSize.x, -texelSize.y));
	vec4 col3 = texture2D(colortex0, VLtexCoord + vec2(-texelSize.x, -texelSize.y));
	vec4 col4 = texture2D(colortex0, VLtexCoord + vec2(-texelSize.x, texelSize.y));
	vec4 col5 = texture2D(colortex0, VLtexCoord + vec2( 0.0, texelSize.y));
	vec4 col6 = texture2D(colortex0, VLtexCoord + vec2( 0.0, -texelSize.y));
	vec4 col7 = texture2D(colortex0, VLtexCoord + vec2(-texelSize.x, 0.0));
	vec4 col8 = texture2D(colortex0, VLtexCoord + vec2( texelSize.x, 0.0));

	vec4 colMax = max(currentFrame,max(col1,max(col2,max(col3, max(col4, max(col5, max(col6, max(col7, col8))))))));
	vec4 colMin = min(currentFrame,min(col1,min(col2,min(col3, min(col4, min(col5, min(col6, min(col7, col8))))))));

	vec4 frameHistory = texture2D(colortex10, previousPosition.xy*RENDER_SCALE);
	if (any(isnan(frameHistory)) || any(isinf(frameHistory))) frameHistory = currentFrame;
	vec4 clampedFrameHistory = clamp(frameHistory, colMin, colMax);

	float blendingFactor = mix(0.08, 0.35, smoothstep(0.05, 0.35, abs(clampedFrameHistory.a - frameHistory.a)));

	vec4 reprojectFrame = mix(clampedFrameHistory, currentFrame, blendingFactor);

	return clamp(reprojectFrame, 0.0, 65000.0);
}

uniform float waterEnteredAltitude;

void main() {
  /* RENDERTARGETS:7,3,10 */

	////// --------------- SETUP STUFF --------------- //////
	vec2 texcoord = gl_FragCoord.xy*texelSize;

	float z = texelFetch(depthtex0, ivec2(gl_FragCoord.xy),0).x;//texture2D(depthtex0, texcoord).x;
	float z2 = texture2D(depthtex1, texcoord).x;
	float frDepth = ld(z);

	float swappedDepth = z;

	#ifdef DISTANT_HORIZONS
		float DH_depth0 = texture2D(dhDepthTex,texcoord).x;
		float depthOpaque = z;
		float depthOpaqueL = linearizeDepthFast(depthOpaque, near, farPlane);
		
		float dhDepthOpaque = DH_depth0;
		float dhDepthOpaqueL = linearizeDepthFast(dhDepthOpaque, dhNearPlane, dhFarPlane);
		if (depthOpaque >= 1.0 || (dhDepthOpaqueL < depthOpaqueL && dhDepthOpaque > 0.0)){
			depthOpaque = dhDepthOpaque;
			depthOpaqueL = dhDepthOpaqueL;
		}

		swappedDepth = depthOpaque;
	#else
		float DH_depth0 = 0.0;
	#endif

	vec3 viewPos = toScreenSpace_DH(texcoord/RENDER_SCALE, z, DH_depth0);
	vec3 playerPos = toWorldSpace(viewPos);

	vec3 playerPos_normalized = normVec(playerPos);

	float linearDistance = length(playerPos);
	float linearDistance_cylinder = length(playerPos.xz);

	float llf = clamp(eyeBrightnessSmooth.y / 240.0, 0.0, 1.0);
	float lightleakfix = llf * llf;
	float lightleakfixfast = clamp(eyeBrightness.y / 240.0, 0.0, 1.0);
	// Sky visibility & deep cavern factor (stays active in lit crystal/neon/goo caverns where caveDetection == 0)
	float cavernSkyMask = smoothstep(0.04, 0.34, llf);
	float cavernDepthFactor = clamp(max(caveDetection, 1.0 - cavernSkyMask), 0.0, 1.0);

	////// --------------- UNPACK OPAQUE GBUFFERS --------------- //////
	// float opaqueMasks = decodeVec2(texture2D(colortex1,texcoord).a).y;
	// bool isOpaque_entity = abs(opaqueMasks-0.45) < 0.01;

	////// --------------- UNPACK TRANSLUCENT GBUFFERS --------------- //////
	vec4 data = texelFetch(colortex11,ivec2(texcoord/texelSize),0).rgba;
	vec4 unpack0 = vec4(decodeVec2(data.r),decodeVec2(data.g)) ;
	vec4 unpack1 = vec4(decodeVec2(data.b),decodeVec2(data.a)) ;
	
	vec4 albedo = vec4(unpack0.ba,unpack1.rg);
	vec2 tangentNormals = unpack0.xy*2.0-1.0;
  
	bool nameTagMask = abs(unpack1.a - 0.1) < 0.01;
	float nametagbackground = nameTagMask ? 0.25 : 1.0;

	if(albedo.a < 0.01) tangentNormals = vec2(0.0);

	////// --------------- UNPACK MISC --------------- //////
	// 1.0 = water mask
	// 0.9 = entity mask
	// 0.8 = reflective entities
	// 0.7 = reflective blocks
  float translucentMasks = texture2D(colortex7, texcoord).a;

	bool isWater = translucentMasks > 0.99;
	bool isReflectiveEntity = abs(translucentMasks - 0.8) < 0.01;
	bool isReflective = abs(translucentMasks - 0.7) < 0.01 || isWater || isReflectiveEntity;
	bool isEntity = abs(translucentMasks - 0.9) < 0.01 || isReflectiveEntity;

  ////// --------------- get volumetrics

	bool isDH = false;
	#ifdef DISTANT_HORIZONS
		isDH = z >= 1.0;
	#endif

	#ifdef OVERWORLD_SHADER 
		float DH_mixedLinearZ = sqrt(max(texelFetch(colortex12,ivec2(gl_FragCoord.xy),0).a, 0.0)/65000.0);
		vec4 temporallyFilteredVL = VLTemporalFiltering(viewPos, DH_mixedLinearZ, colortex12, isDH);
	#else
		vec4 temporallyFilteredVL = VLTemporalFiltering(viewPos, frDepth, depthtex0, isDH);
	#endif

	gl_FragData[2] = temporallyFilteredVL;

	float bloomyFogMult = 1.0;

  ////// --------------- distort texcoords as a refraction effect
  vec2 refractedCoord = texcoord;

	////// --------------- MAIN COLOR BUFFER
	#ifdef FAKE_REFRACTION_EFFECT
		vec3 color = (albedo.a >= 0.01 && dot(tangentNormals, tangentNormals) > 1e-8)
			? doRefractionEffect(refractedCoord, tangentNormals.xy, linearDistance, isReflectiveEntity)
			: texelFetch(colortex3, ivec2(gl_FragCoord.xy), 0).rgb;
	#else
		vec3 color = texelFetch(colortex3, ivec2(refractedCoord/texelSize),0).rgb;
	#endif

	////// --------------- MOLTEN BLACK LATEX HEAT SHIMMER (depth-guarded convective haze)
	#ifdef OVERWORLD_SHADER
		if (isEyeInWater == 0 && linearDistance < 50.0) {
			ivec2 pxCoord = ivec2(gl_FragCoord.xy);
			ivec2 c1Max = textureSize(colortex1, 0) - 1;
			ivec2 d0Max = textureSize(depthtex0, 0) - 1;
			ivec2 c3Max = textureSize(colortex3, 0) - 1;

			float selfMask = decodeVec2(texelFetch(colortex1, clamp(pxCoord, ivec2(0), c1Max), 0).a).y;
			bool selfMolten = abs(selfMask - 0.65) < 0.01;

			int plumeStep1 = max(int(round(viewHeight * 0.011)), 4);
			int plumeStep2 = max(int(round(viewHeight * 0.024)), 9);
			ivec2 tap1 = clamp(pxCoord - ivec2(0, plumeStep1), ivec2(0), c1Max);
			ivec2 tap2 = clamp(pxCoord - ivec2(0, plumeStep2), ivec2(0), c1Max);

			float maskBelow1 = decodeVec2(texelFetch(colortex1, tap1, 0).a).y;
			float maskBelow2 = decodeVec2(texelFetch(colortex1, tap2, 0).a).y;
			float depthBelow1 = texelFetch(depthtex0, clamp(tap1, ivec2(0), d0Max), 0).x;
			float depthBelow2 = texelFetch(depthtex0, clamp(tap2, ivec2(0), d0Max), 0).x;

			// Depth guard prevents background lava behind a foreground wall/weapon from warping the foreground
			float heatFactor = selfMolten ? 0.55 : 0.0;
			if (abs(maskBelow1 - 0.65) < 0.01 && depthBelow1 <= z + 0.0025) {
				heatFactor = max(heatFactor, 0.92);
			}
			if (abs(maskBelow2 - 0.65) < 0.01 && depthBelow2 <= z + 0.0025) {
				heatFactor = max(heatFactor, 0.58);
			}

			if (heatFactor > 0.01) {
				float distFade = smoothstep(50.0, 3.0, linearDistance);
				vec2 edgeFade = clamp(min((1.0 - refractedCoord) / 0.04, refractedCoord / 0.04), 0.0, 1.0);
				float shimmerMask = heatFactor * distFade * edgeFade.x * edgeFade.y;
				float ht = frameTimeCounter * 4.2;
				float waveX = sin(refractedCoord.y * 145.0 - ht * 1.45 + refractedCoord.x * 28.0) * 0.65
					+ cos(refractedCoord.y * 230.0 - ht * 2.10 - refractedCoord.x * 42.0) * 0.35;
				float waveY = cos(refractedCoord.x * 110.0 + refractedCoord.y * 95.0 - ht * 1.75) * 0.50;
				vec2 heatOffset = vec2(waveX, waveY * 0.65) * (0.0019 * shimmerMask);
				vec2 heatUV = clamp(refractedCoord + heatOffset, vec2(0.0), vec2(1.0));
				ivec2 heatPx = clamp(ivec2(heatUV / texelSize), ivec2(0), c3Max);
				float heatSampleDepth = texelFetch(depthtex0, clamp(heatPx, ivec2(0), d0Max), 0).x;
				if (heatSampleDepth >= z - 0.003 || selfMolten) {
					vec3 shimmerCol = texelFetch(colortex3, heatPx, 0).rgb;
					if (!any(isnan(shimmerCol)) && !any(isinf(shimmerCol))) {
						color = mix(color, shimmerCol, clamp(shimmerMask * 0.85, 0.0, 0.85));
					}
				}
				// Subtle volcanic ember thermal haze right above active molten latex pools
				if (!selfMolten) {
					color += vec3(0.042, 0.007, 0.014) * (shimmerMask * (0.35 + 0.65 * cavernDepthFactor));
				}
			}
		}
	#endif

	// Smooth 62-biome atmosphere fog color decoded from Minecraft / LatexDimensionAtmosphereV3
	vec3 safeFogSrgb = (any(isnan(fogColor)) || any(isinf(fogColor))) ? vec3(0.88, 0.48, 0.60) : clamp(fogColor, 0.0, 1.0);
	vec3 biomeFogLinear = toLinear(safeFogSrgb);
	float biomeFogLuma = luma(biomeFogLinear);
	bool hasValidBiomeFog = biomeFogLuma > 0.004;
	vec3 biomeFogChroma = hasValidBiomeFog ? clamp(biomeFogLinear / max(biomeFogLuma, 0.08), vec3(0.25), vec3(1.85)) : vec3(1.0);

	vec4 TranslucentShader = texture2D(colortex2, texcoord);
	// color = vec3(texcoord-0.5,0.0) * mat3(gbufferModelViewInverse);
	// apply block breaking effect (gbuffers_damagedblock encodes data.a = 1.0 -> unpack1.ba > 0.5).
	bool isDamageOverlay = unpack1.b > 0.5 && unpack1.a > 0.5;
	if(isDamageOverlay && albedo.a > 0.01 && !isWater && TranslucentShader.a <= 0.0 && !isEntity) color = mix(color*6.0, color, luma(albedo.rgb)) * albedo.rgb;

  ////// --------------- BLEND TRANSLUCENT GBUFFERS 
  //////////// and do border fog on opaque and translucents
  
  	#if defined(OVERWORLD_SHADER) && defined(BorderFog)
		float fog = 0.0;
		if(swappedDepth < 1.0 && isEyeInWater == 0){
			#ifdef DISTANT_HORIZONS
				fog = smoothstep(0.68, 0.95, linearDistance_cylinder / max(getDhRenderDistanceBlocks(dhRenderDistance, far), 1.0));
			#else
				fog = smoothstep(0.65, 0.97, linearDistance_cylinder / max(far, 1.0));
			#endif

			float fogY = clamp(playerPos_normalized.y, 0.0, 1.0);
			fog *= exp(-4.0 * (fogY * fogY));

			fog *= (1.0 - cavernDepthFactor);

			if(fog > 1e-5){
				vec3 borderFogColor = skyFromTex(playerPos_normalized, colortex4) / 1200.0 * Sky_Brightness;
				if (any(isnan(borderFogColor)) || any(isinf(borderFogColor))) borderFogColor = skyGroundColor;

				color.rgb = mix(color.rgb, max(borderFogColor, vec3(0.0)), fog);
			}
		}
	#else
		float fog = 0.0;
	#endif

	if (TranslucentShader.a > 0.0){
		#ifdef Glass_Tint
			if(!isWater) color *= mix(safeNormalize(albedo.rgb+1e-7), vec3(1.0), max(fog, min(max(0.1-albedo.a,0.0) * 10.0,1.0)));
		#endif

		#if defined(OVERWORLD_SHADER) && defined(BorderFog)
			TranslucentShader = mix(TranslucentShader, vec4(0.0), fog);
		#endif

		color *= clamp(1.0 - TranslucentShader.a, 0.0, 1.0);
		color += max(TranslucentShader.rgb, vec3(0.0)) * 10.0; 
	}

////// --------------- VARIOUS FOG EFFECTS (behind volumetric fog)
//////////// blindness, liquid fogs and misc fogs

////// --------------- underwater fog (Latex Dimension crystal-clear aquatic optics)
	if (isEyeInWater == 1){
		// Crystal-clear bioluminescent aquatic absorption: preserves vivid coral, kelp, anemones, manta & jellyfish
		vec3 latexWaterEpsilon = vec3(Water_Absorb_R * 0.26, Water_Absorb_G * 0.48, Water_Absorb_B * 0.62);

		float uwDayMix = smoothstep(-0.08, 0.22, sunElevation);
		float uwEmissiveLuma = luma(max(color.rgb, vec3(0.0)));
		float uwEmissivePop = smoothstep(0.28, 1.30, uwEmissiveLuma);
		float effectiveUwDist = mix(linearDistance, linearDistance * 0.42, uwEmissivePop);

		vec3 transmittance = exp(-latexWaterEpsilon * effectiveUwDist);
		color.rgb *= transmittance;

		// Clean depth-graded crystalline aqua-sapphire (day) / indigo-violet (night/cave) water scatter (zero gray washout)
		float eyeSubmergeDepth = max(waterEnteredAltitude - cameraPosition.y, 0.0);
		float surfaceLightFactor = exp(-eyeSubmergeDepth * 0.022);
		float uwDepthScatter = smoothstep(4.0, 22.0, linearDistance) * (1.0 - exp(-max(linearDistance - 3.0, 0.0) * 0.030));
		float uwVerticalShade = mix(0.58, 1.24, clamp(playerPos_normalized.y * 0.5 + 0.5, 0.0, 1.0));
		vec3 ambUw = max(texelFetch(colortex4, ivec2(0, 37), 0).rgb, vec3(0.0)) / 1200.0;
		float uwEnergy = clamp(luma(ambUw) * 0.85, mix(0.14, 0.42, uwDayMix), 0.95);
		vec3 openWaterTint = mix(vec3(0.036, 0.052, 0.135), vec3(0.042, 0.155, 0.235), uwDayMix) * mix(0.48, 1.0, surfaceLightFactor);
		if (hasValidBiomeFog) {
			// Gently harmonize underwater water tint across all 10 bioluminescent aquatic & coastal biomes
			openWaterTint = mix(openWaterTint, openWaterTint * mix(vec3(1.0), biomeFogChroma, 0.35), 0.55);
		}
		vec3 caveWaterTint = vec3(0.018, 0.010, 0.042);
		vec3 uwScatterColor = mix(caveWaterTint, openWaterTint * uwEnergy, cavernSkyMask) * uwVerticalShade;
		float scatterBlend = clamp(uwDepthScatter * 0.68 * (1.0 - 0.62 * uwEmissivePop), 0.0, 0.60);
		color.rgb = mix(color.rgb, uwScatterColor, scatterBlend);

		// Keep foreground razor-sharp underwater (avoid Bliss's murky 0.5x bloomy-fog washout)
		bloomyFogMult *= mix(0.92, 0.76, smoothstep(8.0, 42.0, linearDistance));
	}

////// --------------- BLEND FOG INTO SCENE
//////////// apply VL fog over opaque and translucents

	vec4 sceneVL = temporallyFilteredVL;
	if (any(isnan(sceneVL)) || any(isinf(sceneVL))) {
		sceneVL = vec4(0.0, 0.0, 0.0, 1.0);
	}
	#ifdef OVERWORLD_SHADER
		if (isEyeInWater == 1) {
			// Refine volumetric underwater god-rays: suppress murky gray-mauve dirt scatter while keeping crisp light shafts
			float uwDayMix = smoothstep(-0.08, 0.22, sunElevation);
			vec3 uwRayTint = mix(vec3(0.74, 0.68, 1.12), vec3(0.66, 1.08, 1.24), uwDayMix);
			uwRayTint = mix(vec3(0.45, 0.28, 0.72), uwRayTint, cavernSkyMask);
			float uwRayScale = mix(0.20, mix(0.44, 0.62, uwDayMix), cavernSkyMask);
			sceneVL.rgb = clamp(max(sceneVL.rgb, vec3(0.0)) * uwRayTint * uwRayScale, vec3(0.0), vec3(1.8));
			sceneVL.a = 1.0;
		} else if (swappedDepth < 1.0 && cavernDepthFactor > 1e-4) {
			// Suppress daytime pink surface volumetric sky-scatter bleed inside deep subterranean caverns
			sceneVL.rgb *= mix(1.0, 0.08, cavernDepthFactor);
			sceneVL.a = mix(sceneVL.a, 1.0, cavernDepthFactor);
		}
	#endif

	bloomyFogMult *= sceneVL.a;
  
	#ifdef IS_IRIS
		// if(z >= 1.0) color = vec3(0,255,0);
		// else color = vec3(0.01);

		color *= min(sceneVL.a + (1.0-nametagbackground),1.0);
		color += sceneVL.rgb * nametagbackground;
	#else
		color *= sceneVL.a ;
		color += sceneVL.rgb ;
	#endif

////// --------------- LATEX DIMENSION SUBTERRANEAN CAVERN BIOLUMINESCENCE & MOLTEN ABYSS HARMONY
	#if defined OVERWORLD_SHADER && defined CAVE_FOG
		if (cavernDepthFactor > 1e-4 && swappedDepth < 1.0 && isEyeInWater == 0 && eyeAltitude < 1500.0 && linearDistance > 8.0) {
			float cavernDist = (1.0 - exp(-max(linearDistance - 10.0, 0.0) * 0.017)) * smoothstep(8.0, 26.0, linearDistance);
			float cavernFarBoost = smoothstep(28.0, clamp(far * 0.70, 72.0, 150.0), linearDistance) * 0.24;
			float cavernFogAmount = clamp((cavernDist * 0.44 + cavernFarBoost) * cavernDepthFactor, 0.0, 0.50);

			// Depth-graded deep-cavern air (Y=10..48): adapts smoothly between bioluminescent geode caverns & molten obsidian abyss
			float cavernWorldY = playerPos.y + cameraPosition.y;
			float abyssDepthMix = 1.0 - smoothstep(12.0, 46.0, cavernWorldY);
			float verticalShade = mix(1.18, 0.72, clamp(playerPos_normalized.y * 0.5 + 0.5, 0.0, 1.0));
			float cavernBioLight = smoothstep(0.15, 0.85, clamp(eyeBrightnessSmooth.x / 240.0, 0.0, 1.0));

			vec3 safeCavCol = max(color.rgb, vec3(0.0));
			float emissiveLuma = luma(safeCavCol);
			float moltenWarmth = smoothstep(0.08, 0.55, safeCavCol.r - safeCavCol.b * 1.15)
				* smoothstep(0.04, 0.35, safeCavCol.r)
				* (1.0 - smoothstep(18.0, 48.0, cavernWorldY));
			float geodeCool = smoothstep(0.06, 0.45, safeCavCol.b - safeCavCol.g * 0.45)
				* smoothstep(0.04, 0.35, safeCavCol.b);

			vec3 baseCavernMist = mix(vec3(0.028, 0.009, 0.052), vec3(0.020, 0.006, 0.060), abyssDepthMix);
			vec3 bioCavernMist = mix(vec3(0.042, 0.014, 0.076), vec3(0.030, 0.015, 0.088), abyssDepthMix);
			vec3 geodeCavernMist = mix(bioCavernMist, vec3(0.034, 0.022, 0.096), geodeCool * 0.45);
			vec3 moltenAbyssMist = vec3(0.062, 0.016, 0.022);
			vec3 cavernMistColor = mix(baseCavernMist, geodeCavernMist, cavernBioLight * 0.68);
			cavernMistColor = mix(cavernMistColor, moltenAbyssMist, moltenWarmth * 0.72) * verticalShade;
			if (hasValidBiomeFog) {
				// Smoothly honor subterranean biome palettes (flooded biolum grottos vs molten magma vaults vs root tunnels)
				cavernMistColor = mix(cavernMistColor, clamp(biomeFogLinear * 0.14, vec3(0.010), vec3(0.095)) * verticalShade, 0.30);
			}

			// Preserve razor-sharp emissive glow pop (lava, geodes, crystals, lanterns, beacons, neon, vents)
			float emissivePop = smoothstep(0.28, 1.35, emissiveLuma);
			float effectiveCavernFog = cavernFogAmount * (1.0 - 0.78 * emissivePop);
			color.rgb = mix(color.rgb, cavernMistColor, effectiveCavernFog);
		}
	#endif
  
////// --------------- LATEX DIMENSION VALLEY HEIGHT-FOG & DAWN/DUSK HORIZON MIST
	#ifdef OVERWORLD_SHADER
		float skyExposure = clamp((1.0 - caveDetection) * cavernSkyMask, 0.0, 1.0);
		if (swappedDepth < 1.0 && isEyeInWater == 0 && skyExposure > 0.002 && linearDistance > 8.0) {
			float worldY = playerPos.y + cameraPosition.y;
			float latexDayMix = smoothstep(-0.08, 0.22, sunElevation);
			float latexNightMix = 1.0 - latexDayMix;
			float spDelta = (sunElevation - 0.06) * 7.2;
			float latexSunsetPeak = exp(-(spDelta * spDelta));
			float twDelta = (sunElevation - 0.03) * 6.5;
			float latexTwilight = exp(-(twDelta * twDelta));

			// Gentle valley height-fog hugging Latex Basin lakes/valleys (Y ~ 56..74) without washing out silhouettes
			float basinBand = exp(-max(worldY - 62.0, 0.0) * 0.085) * smoothstep(44.0, 56.0, worldY);
			float basinDist = (1.0 - exp(-max(linearDistance - 10.0, 0.0) * 0.011)) * smoothstep(8.0, 26.0, linearDistance);
			float basinMist = clamp(basinBand * basinDist * skyExposure * (0.18 + 0.08 * latexSunsetPeak), 0.0, 0.22);

			// Harmonized midday rose-gold <-> twilight gilded-orchid <-> night plum horizon aerial perspective
			float horizonElev = exp(-12.0 * max(playerPos_normalized.y, 0.0)) * smoothstep(-0.18, 0.02, playerPos_normalized.y);
			float horizonDist = smoothstep(34.0, clamp(far * 0.85, 96.0, 220.0), linearDistance);
			float dawnDuskMist = clamp(horizonElev * horizonDist * skyExposure * (0.08 * latexDayMix + 0.14 * latexSunsetPeak + 0.06 * latexNightMix), 0.0, 0.20);

			float totalMist = clamp(max(basinMist, dawnDuskMist) + 0.20 * min(basinMist, dawnDuskMist), 0.0, 0.26) * (1.0 - fog);
			if (totalMist > 0.002) {
				vec3 ambLight = max(texelFetch(colortex4, ivec2(0, 37), 0).rgb, vec3(0.0)) / 1200.0;
				vec3 sunLight = max(texelFetch(colortex4, ivec2(6, 37), 0).rgb, vec3(0.0)) / 2400.0;
				float sunDot = max(dot(playerPos_normalized, WsunVec), 0.0);
				float sunScatter = sunDot * sunDot * sunDot;

				vec3 dayTint = mix(vec3(1.28, 0.76, 0.68), vec3(1.52, 0.88, 0.54), clamp(latexSunsetPeak * 0.65 + sunScatter * 0.45, 0.0, 1.0));
				vec3 twilightTint = mix(vec3(1.06, 0.40, 0.78), vec3(1.56, 0.72, 0.56), sunScatter);
				vec3 nightTint = vec3(0.60, 0.20, 0.56);
				vec3 mistHue = mix(mix(nightTint, dayTint, latexDayMix), twilightTint, latexTwilight * 0.55);
				if (hasValidBiomeFog) {
					// Smooth 62-biome surface fog transition across lush jungles, volcanic calderas, abyssal coasts & crystal plains
					mistHue = mix(mistHue, biomeFogChroma * mix(0.65, 1.28, latexDayMix), 0.34);
				}

				float mistEnergy = max(luma(ambLight) * 1.15 + luma(sunLight) * (0.30 + 0.45 * sunScatter), mix(0.065, 0.38, latexDayMix));
				vec3 mistRadiance = mistHue * mistEnergy;
				if (!any(isnan(mistRadiance)) && !any(isinf(mistRadiance))) {
					color.rgb = mix(color.rgb, mistRadiance, totalMist);
				}
			}
		}
	#endif

////// --------------- VARIOUS FOG EFFECTS (in front of volumetric fog)
//////////// blindness, liquid fogs and misc fogs

////// --------------- rain / weather compositing (in front of clouds and volumetric fog)
	#ifdef OVERWORLD_SHADER
		vec4 rainSample = texture2D(colortex9, texcoord);
		float rainMask = clamp(rainSample.a, 0.0, 1.0);
		float rainDrops = rainMask * RAIN_VISIBILITY;
		if(rainDrops > 0.0 && isEyeInWater == 0) {
			vec3 rainTexColor = toLinear(clamp(rainSample.rgb / max(rainMask, 1e-4), 0.0, 1.0));
			vec3 rainAmbient = texelFetch(colortex4, ivec2(0, 37), 0).rgb / 1200.0;
			vec3 rainDirect = texelFetch(colortex4, ivec2(6, 37), 0).rgb / 2400.0;
			vec3 rainLight = rainAmbient * 2.5 + rainDirect * 0.4;
			vec3 rainColor = rainTexColor * rainLight;
			float rainAlpha = clamp(rainDrops * 1.1, 0.0, 0.75);
			color = mix(color, rainColor, rainAlpha);

			// Prevent distant volumetric/cloud bloomy fog from washing out closer rain streaks
			float rd5 = rainDrops * 5.0;
			bloomyFogMult = mix(bloomyFogMult, 1.0, clamp(rd5 * rd5, 0.0, 1.0));
		}
	#endif
  
////// --------------- lava / molten black latex (incandescent obsidian-crimson molten abyss immersion)
	if (isEyeInWater == 2){
		float moltenPulse = 0.90 + 0.10 * sin(frameTimeCounter * 2.2);
		vec3 moltenImmersion = vec3(0.24, 0.028, 0.052) * moltenPulse;
		color.rgb = mix(color.rgb, moltenImmersion, 1.0 - exp(-10.0 * clamp(linearDistance * 0.5, 0.0, 1.0)) * 0.5);
		bloomyFogMult = 0.0;
	}

///////// --------------- powdered snow
	if (isEyeInWater == 3){
		color.rgb = mix(color.rgb,vec3(0.5,0.75,1.0),clamp(linearDistance*0.5,0.,1.));
		bloomyFogMult = 0.0;
	}

////// --------------- blindness
	if (blindness > 1e-4) {
		float bd = linearDistance * (blindness * 0.2);
		color.rgb *= mix(1.0,clamp(exp((bd * bd) * -5.0),0.0,1.0), blindness);
	}

//////// --------------- darkness effect
	if (darknessFactor > 1e-4) {
		float darkDist = length(viewPos) * (darknessFactor * 0.07);
		color.rgb *= mix(1.0, (1.0 - darknessLightFactor * 2.0) * clamp(1.0 - darkDist * darkDist, 0.0, 1.0), darknessFactor);
	}
  
////// --------------- FINALIZE
	#ifdef display_LUT

	float zoomLevel = 1.0;
	vec3 thingy = texelFetch(colortex4,ivec2(gl_FragCoord.xy/zoomLevel),0).rgb /1200.0;

		if(luma(thingy) > 0.0){
			color.rgb =  thingy;
			bloomyFogMult = 1.0;
		}

		#ifdef OVERWORLD_SHADER
			if(hideGUI == 1) color.rgb = skyCloudsFromTex(playerPos_normalized, colortex4).rgb/1200.0;
		#else
			if(hideGUI == 1) color.rgb = volumetricsFromTex(playerPos_normalized, colortex4, 0.0).rgb/1200.0;
		#endif

	#endif
	// color.rgb = testThing.rgb;
	if (isnan(bloomyFogMult) || isinf(bloomyFogMult)) bloomyFogMult = 1.0;
	if (any(isnan(color.rgb)) || any(isinf(color.rgb))) color.rgb = vec3(0.0);
	gl_FragData[0].r = clamp(bloomyFogMult, 0.0, 1.0); // pass fog alpha so bloom can do bloomy fog
	gl_FragData[1].rgb = clamp(color.rgb, 0.0, 64000.0);

	// gl_FragData[1].rgb =  vec3(tangentNormals.xy,0.0) * 0.1  ;
	// gl_FragData[1].rgb =  vec3(1.0) * ld((data.a > 0.0 ? data.a : texture2D(depthtex0, texcoord).x))   ;
	// gl_FragData[1].rgb = gl_FragData[1].rgb * (1.0-TranslucentShader.a) + TranslucentShader.rgb*10.0;
	// gl_FragData[1].rgb = 1-(texcoord.x > 0.5 ? vec3(TranslucentShader.a) : vec3(data.a));
}