// OalgoCraft-Bliss-Vulkan — Latex Dimension Solid Terrain Fragment Shader
// Preserves 1:1 RENDERTARGETS & LabPBR 1.3 parity with /dimensions/all_solid.fsh while adding:
//  - Molten Black Latex Lava (BLOCK_MOLTEN_LATEX = 268): triplanar flowing obsidian-magma ripples,
//    high-gloss cooled black obsidian crust (smoothness >= 0.94, f0 >= 0.085), and organic pulsing
//    incandescent lava veins (honoring LabPBR _s.a with warm/magenta chroma fallback).
//  - Bioluminescent Flora (269), Emissive Spire Tips (270), and Bioluminescent Crystals (271):
//    selective per-pixel emissive extraction so dark obsidian stems stay glossy black while glowing
//    veins, spire tips, crystals, and aquatic flora radiate rich bloom without blowout.

#include "/lib/settings.glsl"
#include "/lib/blocks.glsl"
#include "/lib/entities.glsl"
#include "/lib/items.glsl"
#include "/lib/util.glsl"
#include "/lib/projections.glsl"
#include "/lib/dither.glsl"

#define BLOCK_MOLTEN_LATEX 268
#define BLOCK_BIOLUM_FLORA 269
#define BLOCK_EMISSIVE_SPIRE 270
#define BLOCK_BIOLUM_CRYSTAL 271

in vec4 lmtexcoord;
#include "/lib/ripples.glsl"

flat in int NameTags;

#if defined HAND || !defined MC_NORMAL_MAP
	#undef POM
#endif

#ifdef POM
	#define MC_NORMAL_MAP
#endif

in float VanillaAO;

const float mincoord = 1.0 / 4096.0;
const float maxcoord = 1.0 - mincoord;

const float MAX_OCCLUSION_DISTANCE = MAX_DIST;
const float MIX_OCCLUSION_DISTANCE = MAX_DIST * 0.9;
const int MAX_OCCLUSION_POINTS = MAX_ITERATIONS;

uniform vec2 texelSize;
uniform int framemod8;
uniform float rainStrength;
uniform float isRaining;

float lightmap;

in vec4 vtexcoordam;
in vec4 vtexcoord;

vec2 dcdx;
vec2 dcdy;

#include "/lib/res_params.glsl"

in vec4 color;

uniform float wetness;
in vec4 normalMat;

in vec3 FlatNormals;

#ifdef MC_NORMAL_MAP
	uniform sampler2D normals;
	in vec4 tangent;
#endif

uniform sampler2D specular;
uniform sampler2D texture;
uniform sampler2D colortex1;
uniform sampler2D depthtex0;
uniform float alphaTestRef;
uniform float frameTimeCounter;

#ifdef VIVECRAFT
	uniform bool vivecraftIsVR;
	uniform vec3 vivecraftRelativeMainHandPos;
	uniform vec3 vivecraftRelativeOffHandPos;
	uniform mat4 vivecraftRelativeMainHandRot;
	uniform mat4 vivecraftRelativeOffHandRot;
#endif

uniform vec4 entityColor;

flat in float blockID;
flat in int PORTAL;
flat in int SIGN;
flat in float SSSAMOUNT;
flat in float EMISSIVE;
flat in int LIGHTNING;

flat in float HELD_ITEM_BRIGHTNESS;

mat3 inverseMatrix(mat3 m) {
	float a00 = m[0][0], a01 = m[0][1], a02 = m[0][2];
	float a10 = m[1][0], a11 = m[1][1], a12 = m[1][2];
	float a20 = m[2][0], a21 = m[2][1], a22 = m[2][2];

	float b01 = a22 * a11 - a12 * a21;
	float b11 = -a22 * a10 + a12 * a20;
	float b21 = a21 * a10 - a11 * a20;

	float det = a00 * b01 + a01 * b11 + a02 * b21;
	float invDet = abs(det) > 1e-8 ? 1.0 / det : 0.0;

	return mat3(b01, (-a22 * a01 + a02 * a21), (a12 * a01 - a02 * a11),
				b11, (a22 * a00 - a02 * a20), (-a12 * a00 + a02 * a10),
				b21, (-a21 * a00 + a01 * a20), (a11 * a00 - a01 * a10)) * invDet;
}

#ifdef MC_NORMAL_MAP
	vec3 applyBump(mat3 tbnMatrix, vec3 bump, float puddle_values) {
		float bumpmult = clamp(puddle_values, 0.0, 1.0);
		bump = bump * vec3(bumpmult, bumpmult, bumpmult) + vec3(0.0f, 0.0f, 1.0f - bumpmult);
		vec3 bumped = bump * tbnMatrix;
		float bLen2 = dot(bumped, bumped);
		return bLen2 > 1e-8 ? bumped * inversesqrt(bLen2) : vec3(0.0, 1.0, 0.0);
	}
#endif

#ifdef POM
	vec4 readNormal(in vec2 coord) {
		return textureGrad(normals, fract(coord) * vtexcoordam.pq + vtexcoordam.st, dcdx, dcdy);
	}
	vec4 readTexture(in vec2 coord) {
		return textureGrad(texture, fract(coord) * vtexcoordam.pq + vtexcoordam.st, dcdx, dcdy);
	}
#endif

const vec2[8] offsets = vec2[8](vec2(1., -3.) / 8.,
								vec2(-1., 3.) / 8.,
								vec2(5.0, 1.) / 8.,
								vec2(-3., -5.) / 8.,
								vec2(-5., 5.) / 8.,
								vec2(-7., -1.) / 8.,
								vec2(3., 7.) / 8.,
								vec2(7., -7.) / 8.);

uniform float far;
uniform float near;

float ld(float dist) {
	return (2.0 * near) / (far + near - dist * (far - near));
}

float bias() {
	return Texture_MipMap_Bias - (1.0 - RENDER_SCALE.x) * 2.0;
}

vec4 texture2D_POMSwitch(
	sampler2D texSampler,
	vec2 lightmapCoord,
	vec4 dcdxdcdy,
	bool ifPOM,
	float LOD
) {
	if (ifPOM) {
		return textureGrad(texSampler, lightmapCoord, dcdxdcdy.xy, dcdxdcdy.zw);
	} else {
		return texture2D(texSampler, lightmapCoord, LOD);
	}
}

uniform vec3 eyePosition;
void convertHandDepth(inout float depth) {
	float ndcDepth = depth * 2.0 - 1.0;
	ndcDepth /= MC_HAND_DEPTH;
	depth = ndcDepth * 0.5 + 0.5;
}

//////////////////////////////VOID MAIN//////////////////////////////
//////////////////////////////VOID MAIN//////////////////////////////
//////////////////////////////VOID MAIN//////////////////////////////
//////////////////////////////VOID MAIN//////////////////////////////
//////////////////////////////VOID MAIN//////////////////////////////

#if defined HAND || defined ENTITIES || defined BLOCKENTITIES
	/* RENDERTARGETS:1,8,15,2 */
#else
	/* RENDERTARGETS:1,8,15 */
#endif

void main() {
	lightmap = clamp((lmtexcoord.w - 0.9) * 10.0, 0.0, 1.0);
	#ifdef POM
		dcdx = dFdx(vtexcoord.st * vtexcoordam.pq) * exp2(Texture_MipMap_Bias);
		dcdy = dFdy(vtexcoord.st * vtexcoordam.pq) * exp2(Texture_MipMap_Bias);
	#else
		dcdx = vec2(0.0);
		dcdy = vec2(0.0);
	#endif

	vec3 FragCoord = gl_FragCoord.xyz;
	#ifdef HAND
		convertHandDepth(FragCoord.z);
	#endif

	bool ifPOM = false;
	#ifdef POM
		ifPOM = true;
	#endif

	if (SIGN > 0) ifPOM = false;

	bool isMoltenLatex = (blockID == BLOCK_MOLTEN_LATEX);
	bool isBiolumFlora = (blockID == BLOCK_BIOLUM_FLORA);
	bool isEmissiveSpire = (blockID == BLOCK_EMISSIVE_SPIRE);
	bool isBiolumCrystal = (blockID == BLOCK_BIOLUM_CRYSTAL);

	if (isMoltenLatex) ifPOM = false;

	vec3 normal = normalMat.xyz;

	#ifdef MC_NORMAL_MAP
		vec3 rawBinormal = cross(tangent.rgb, normal) * tangent.w;
		float rawBinLen = length(rawBinormal);
		bool validTbn = rawBinLen > 1e-5 && length(tangent.rgb) > 1e-5;
		vec3 binormal = validTbn ? rawBinormal / rawBinLen : vec3(1.0, 0.0, 0.0);
		mat3 tbnMatrix = mat3(tangent.x, binormal.x, normal.x,
							  tangent.y, binormal.y, normal.y,
							  tangent.z, binormal.z, normal.z);
	#endif

	vec2 tempOffset = offsets[framemod8];

	vec3 fragpos = vec3(0.0);
	vec3 playerPos = vec3(0.0);
	vec3 worldPos = vec3(0.0);
	bool needWorldPos = isMoltenLatex;
	#if defined POM && defined WORLD && !defined ENTITIES && !defined HAND
		needWorldPos = true;
	#endif
	#if defined Hand_Held_lights && !defined LPV_ENABLED
		needWorldPos = true;
	#endif
	#if defined Puddles && defined WORLD && !defined ENTITIES && !defined HAND
		if (isRaining > 1e-4) needWorldPos = true;
	#endif
	#if defined FANCY_END_PORTAL && defined MC_NORMAL_MAP && defined WORLD && !defined ENTITIES && !defined HAND
		if (PORTAL > 0) needWorldPos = true;
	#endif
	if (needWorldPos) {
		fragpos = toScreenSpace(FragCoord * vec3(texelSize / RENDER_SCALE, 1.0) - vec3(vec2(tempOffset) * texelSize * 0.5, 0.0));
		playerPos = toWorldSpace(fragpos);
		worldPos = playerPos + cameraPosition;
	}

	float torchlightmap = lmtexcoord.z;

	#if defined Hand_Held_lights && !defined LPV_ENABLED
		#ifdef IS_IRIS
			vec3 playerCamPos = eyePosition;
		#else
			vec3 playerCamPos = cameraPosition;
		#endif

		#ifdef VIVECRAFT
			if (vivecraftIsVR) {
				playerCamPos = cameraPosition - vivecraftRelativeMainHandPos;
			}
		#endif

		if (HELD_ITEM_BRIGHTNESS > 0.0) {
			float pointLight = clamp(1.0 - (length(worldPos - playerCamPos) - 1.0) / HANDHELD_LIGHT_RANGE, 0.0, 1.0);
			torchlightmap = mix(torchlightmap, HELD_ITEM_BRIGHTNESS, pointLight * pointLight);
		}

		#ifdef HAND
			torchlightmap *= 0.9;
		#endif
	#endif

	float Puddle_shape = 0.0;

	#if defined Puddles && defined WORLD && !defined ENTITIES && !defined HAND
		if (isRaining > 1e-4 && !isMoltenLatex) {
			float nVal = clamp(texture2D(noisetex, worldPos.xz * (0.020 * Puddle_Size)).b, 0.0, 1.0);
			float n2 = nVal * nVal;
			float n5 = n2 * n2 * nVal;
			Puddle_shape = clamp(lightmap - exp(-15.0 * n5), 0.0, 1.0);
			Puddle_shape *= clamp(viewToWorld(normal).y * 0.5 + 0.5, 0.0, 1.0) * isRaining;
		}
	#endif

	vec2 adjustedTexCoord = lmtexcoord.xy;

	#if defined POM && defined WORLD && !defined ENTITIES && !defined HAND
		if (ifPOM) {
			adjustedTexCoord = fract(vtexcoord.st) * vtexcoordam.pq + vtexcoordam.st;
			vec3 viewVector = safeNormalize(tbnMatrix * fragpos);
			float dist = length(playerPos);

			float falloff = min(max(1.0 - dist / MAX_OCCLUSION_DISTANCE, 0.0) * 2.0, 1.0);
			falloff = falloff * falloff;

			gl_FragDepth = gl_FragCoord.z;
			if (falloff > 0.0) {
				float depthmap = readNormal(vtexcoord.st).a;
				float used_POM_DEPTH = 1.0;
				float pomdepth = POM_DEPTH * falloff;

				if (viewVector.z < 0.0 && depthmap < 0.9999 && depthmap > 0.00001) {
					float noise = blueNoise();
					#ifdef Adaptive_Step_length
						vec3 interval = (viewVector.xyz / -viewVector.z / MAX_OCCLUSION_POINTS * pomdepth) * clamp(1.0 - depthmap * depthmap, 0.1, 1.0);
					#else
						vec3 interval = viewVector.xyz / -viewVector.z / MAX_OCCLUSION_POINTS * pomdepth;
					#endif
					vec3 coord = vec3(vtexcoord.st, 1.0);
					coord += interval * noise * used_POM_DEPTH;

					float sumVec = noise;
					for (int loopCount = 0; (loopCount < MAX_OCCLUSION_POINTS) && (1.0 - pomdepth + pomdepth * readNormal(coord.st).a) < coord.p && coord.p >= 0.0; ++loopCount) {
						coord = coord + interval * used_POM_DEPTH;
						sumVec += used_POM_DEPTH;
					}

					if (coord.t < mincoord) {
						if (readTexture(vec2(coord.s, mincoord)).a == 0.0) {
							coord.t = mincoord;
							discard;
						}
					}

					adjustedTexCoord = mix(fract(coord.st) * vtexcoordam.pq + vtexcoordam.st, adjustedTexCoord, max(dist - MIX_OCCLUSION_DISTANCE, 0.0) / max(MAX_OCCLUSION_DISTANCE - MIX_OCCLUSION_DISTANCE, 1e-4));
					vec3 truePos = fragpos + sumVec * inverseMatrix(tbnMatrix) * interval;
					gl_FragDepth = toClipSpace3(truePos).z;
				}
			}
		}
	#endif
	if (!ifPOM) adjustedTexCoord = lmtexcoord.xy;

	//////////////////////////////// 				////////////////////////////////
	////////////////////////////////	ALBEDO		////////////////////////////////
	//////////////////////////////// 				////////////////////////////////

	float textureLOD = bias();
	vec4 Albedo = texture2D_POMSwitch(texture, adjustedTexCoord.xy, vec4(dcdx, dcdy), ifPOM, textureLOD) * color;
	#ifdef HAND
		if (Albedo.a < 0.1) discard;
	#endif

	if (LIGHTNING > 0) Albedo = vec4(1.0);

	#if defined FANCY_END_PORTAL && defined MC_NORMAL_MAP
		#if defined WORLD && !defined ENTITIES && !defined HAND
		float endPortalEmission = 0.0;
		if (PORTAL > 0) {
			float steps = 20.0;
			vec3 portalColor = vec3(0.0);
			float absorbance = 1.0;
			vec3 worldSpaceNormal = viewToWorld(normal);
			vec3 viewVec = safeNormalize(tbnMatrix * fragpos);
			vec3 correctedViewVec = viewVec;
			correctedViewVec.xy = mix(correctedViewVec.xy, vec2(viewVec.y, -viewVec.x), clamp(worldSpaceNormal.y, 0.0, 1.0));
			correctedViewVec.xy = mix(correctedViewVec.xy, vec2(-viewVec.y, viewVec.x), clamp(-worldSpaceNormal.x, 0.0, 1.0));
			correctedViewVec.xy = mix(correctedViewVec.xy, vec2(-viewVec.y, viewVec.x), clamp(-worldSpaceNormal.z, 0.0, 1.0));
			correctedViewVec.z = mix(correctedViewVec.z, -correctedViewVec.z, clamp(length(vec3(worldSpaceNormal.xz, clamp(-worldSpaceNormal.y, 0.0, 1.0))), 0.0, 1.0));

			vec2 correctedWorldPos = worldPos.xz;
			correctedWorldPos = mix(correctedWorldPos, vec2(-playerPos.x, playerPos.z) + vec2(-cameraPosition.x, cameraPosition.z), clamp(-worldSpaceNormal.y, 0.0, 1.0));
			correctedWorldPos = mix(correctedWorldPos, vec2(playerPos.z, playerPos.y) + vec2(cameraPosition.z, cameraPosition.y), clamp(worldSpaceNormal.x, 0.0, 1.0));
			correctedWorldPos = mix(correctedWorldPos, vec2(-playerPos.z, playerPos.y) + vec2(-cameraPosition.z, cameraPosition.y), clamp(-worldSpaceNormal.x, 0.0, 1.0));
			correctedWorldPos = mix(correctedWorldPos, vec2(playerPos.x, playerPos.y) + vec2(cameraPosition.x, cameraPosition.y), clamp(-worldSpaceNormal.z, 0.0, 1.0));
			correctedWorldPos = mix(correctedWorldPos, vec2(-playerPos.x, playerPos.y) + vec2(-cameraPosition.x, cameraPosition.y), clamp(worldSpaceNormal.z, 0.0, 1.0));
			vec2 rayDir = ((correctedViewVec.xy) / max(-correctedViewVec.z, 1e-4)) / steps * 5.0;

			vec2 uv = correctedWorldPos + rayDir * blueNoise();
			uv += rayDir * 10.0;
			vec2 animation = vec2(frameTimeCounter, -frameTimeCounter) * 0.01;

			for (int i = 0; i < int(steps); i++) {
				float verticalGradient = (float(i) + blueNoise()) / steps;
				float verticalGradient2 = exp(-7.0 * (1.0 - verticalGradient * verticalGradient));

				float density = max(max(verticalGradient - texture2D(noisetex, uv / 256.0 + animation.xy).b * 0.5, 0.0) - (1.0 - texture2D(noisetex, uv / 32.0 + animation.xx).r) * (0.4 + 0.1 * (texture2D(noisetex, uv / 10.0 - animation.yy).b)), 0.0);

				float volumeCoeff = exp(-density * (float(i) + 1.0));

				vec3 lighting = vec3(0.5, 0.75, 1.0) * 0.1 * exp(-10.0 * density) + vec3(END_FOG_R, END_FOG_G, END_FOG_B) * verticalGradient2 * 2.0;
				portalColor += (lighting - lighting * volumeCoeff) * absorbance;
				absorbance *= volumeCoeff;
				endPortalEmission += verticalGradient * verticalGradient;
				uv += rayDir;
			}
			Albedo.rgb = clamp(portalColor, 0.0, 1.0);
			endPortalEmission = clamp(endPortalEmission / steps, 0.0, 254.0 / 255.0);
		}
		#endif
	#endif

	#ifdef WhiteWorld
		Albedo.rgb = vec3(0.5);
	#endif

	#ifdef AEROCHROME_MODE
		float gray = dot(Albedo.rgb, vec3(0.2, 1.0, 0.07));
		if (
			blockID == BLOCK_AMETHYST_BUD_MEDIUM || blockID == BLOCK_AMETHYST_BUD_LARGE || blockID == BLOCK_AMETHYST_CLUSTER
			|| blockID == BLOCK_SSS_STRONG || blockID == BLOCK_SSS_WEAK
			|| blockID == BLOCK_GLOW_LICHEN || blockID == BLOCK_SNOW_LAYERS
			|| (blockID >= 10 && blockID < 80)
		) {
			Albedo.rgb = mix(vec3(gray), aerochrome_color, 0.7);
		} else if (blockID == BLOCK_GRASS) {
			float strength = 1.0 - color.b;
			Albedo.rgb = mix(Albedo.rgb, aerochrome_color, strength);
		}
		#ifdef AEROCHROME_WOOL_ENABLED
			else if (blockID == BLOCK_SSS_WEAK_2 || blockID == BLOCK_CARPET) {
				Albedo.rgb = mix(Albedo.rgb, aerochrome_color, 0.3);
			}
		#endif
		else if (blockID == BLOCK_WATER || (blockID >= 300 && blockID < 400)) {
			Albedo.rgb = mix(Albedo.rgb, vec3(0.01, 0.08, 0.15), 0.5);
		}
	#endif

	#ifdef WORLD
		if (Albedo.a > 0.1) Albedo.a = normalMat.a;
		else Albedo.a = 0.0;
	#endif

	#ifdef HAND
		if (Albedo.a > 0.1) {
			Albedo.a = 0.75;
			gl_FragData[3] = vec4(0.0);
		} else {
			Albedo.a = 1.0;
		}
	#endif

	#if defined PARTICLE_RENDERING_FIX && (defined ENTITIES || defined BLOCKENTITIES)
		gl_FragData[3] = vec4(0.0);
	#endif

	//////////////////////////////// 				////////////////////////////////
	////////////////////////////////	NORMAL		////////////////////////////////
	//////////////////////////////// 				////////////////////////////////

	#if defined WORLD && defined MC_NORMAL_MAP
		vec4 NormalTex = texture2D_POMSwitch(normals, adjustedTexCoord.xy, vec4(dcdx, dcdy), ifPOM, textureLOD).xyzw;

		#ifdef MATERIAL_AO
			if (!isMoltenLatex) {
				Albedo.rgb *= NormalTex.b * 0.25 + 0.75;
			}
		#endif

		NormalTex.xy = NormalTex.xy * 2.0 - 1.0;
		NormalTex.z = sqrt(max(1.0 - dot(NormalTex.xy, NormalTex.xy), 0.0));
		NormalTex.xyz = mix(vec3(0.0, 0.0, 1.0), NormalTex.xyz, MATERIAL_NORMAL_STRENGTH);

		if (isMoltenLatex && validTbn) {
			// Triplanar flowing obsidian-magma surface undulation (works on both flat lakes and vertical cascades)
			float distSq = dot(playerPos, playerPos);
			if (distSq < 9216.0) {
				float distFade = clamp(1.0 - sqrt(max(distSq, 0.0)) * (1.0 / 96.0), 0.0, 1.0);
				vec3 wFlatN = abs(viewToWorld(FlatNormals));
				vec2 flowUV = (wFlatN.y > 0.5)
					? worldPos.xz
					: ((wFlatN.x > wFlatN.z) ? vec2(worldPos.z, worldPos.y * 1.35) : vec2(worldPos.x, worldPos.y * 1.35));
				float t = frameTimeCounter * 0.34;
				vec2 p1 = flowUV * 1.15 + vec2(t * 0.35, -t * 0.52);
				vec2 p2 = flowUV * 2.35 + vec2(-t * 0.44, -t * 0.29);
				float n1 = texture2D(noisetex, p1 * 0.055).b - 0.5;
				float n2 = texture2D(noisetex, p2 * 0.090).g - 0.5;
				vec2 magmaGrad = vec2(
					cos(p1.x + n1 * 3.0) * 0.46 + sin(p2.x - p2.y + n2 * 2.2) * 0.30,
					sin(p1.y - n1 * 3.0) * 0.46 + cos(p2.y + p2.x - n2 * 2.2) * 0.30
				);
				vec3 combined = vec3(NormalTex.xy + magmaGrad * (0.20 * distFade), max(NormalTex.z, 0.40));
				float cLen2 = dot(combined, combined);
				NormalTex.xyz = cLen2 > 1e-8 ? combined * inversesqrt(cLen2) : vec3(0.0, 0.0, 1.0);
			}
		}

		if (validTbn) {
			normal = applyBump(tbnMatrix, NormalTex.xyz, 1.0 - Puddle_shape);
		}
	#endif

	//////////////////////////////// 				////////////////////////////////
	////////////////////////////////	SPECULAR	////////////////////////////////
	//////////////////////////////// 				////////////////////////////////

	#ifdef WORLD
		vec4 SpecularTex = texture2D_POMSwitch(specular, adjustedTexCoord.xy, vec4(dcdx, dcdy), ifPOM, textureLOD);

		SpecularTex.r = max(SpecularTex.r, isRaining * lightmap);
		SpecularTex.g = max(SpecularTex.g, max(Puddle_shape * 0.02, 0.02));

		#define EXCEPTIONAL_BLOCK(id) (id == 266 || id == BLOCK_REDSTONE_ORE_LIT || id == BLOCK_DEEPSLATE_REDSTONE_ORE_LIT)

		if (EXCEPTIONAL_BLOCK(blockID) && alphaTestRef < 0.05) {
			float maxAlbedoC = max(max(Albedo.r, Albedo.g), Albedo.b);
			float s = maxAlbedoC > 1e-5 ? 1.0 - min(min(Albedo.r, Albedo.g), Albedo.b) / maxAlbedoC : 0.0;
			SpecularTex.a = s > 0.1 ? pow(max(s, 0.0), 1.5) * 0.9999 : 1.0;
		}

		// Dedicated Latex Dimension V3 material calibration for Molten Black Latex, Biolum Flora, Spires & Crystals
		float latexOverrideEmission = -1.0;
		if (isMoltenLatex) {
			float maxC = max(Albedo.r, max(Albedo.g, Albedo.b));
			float minC = min(Albedo.r, min(Albedo.g, Albedo.b));
			float chroma = max(maxC - minC, 0.0);
			float warmSignal = max(Albedo.r - Albedo.g * 0.35, Albedo.r * 0.65 + Albedo.b * 0.35 - Albedo.g * 0.45);
			float albedoVein = clamp(smoothstep(0.14, 0.56, warmSignal) * 0.85 + smoothstep(0.18, 0.62, chroma) * smoothstep(0.20, 0.68, maxC) * 0.55, 0.0, 1.0);
			bool hasLabEmissive = (SpecularTex.a > 0.01 && SpecularTex.a < 254.5 / 255.0);
			float veinMask = hasLabEmissive ? max(SpecularTex.a, albedoVein * 0.70) : albedoVein;

			// Organic slow thermal pulse across molten veins
			float veinNoise = texture2D(noisetex, worldPos.xz * 0.06 + vec2(frameTimeCounter * 0.015, -frameTimeCounter * 0.012)).r;
			float thermalPulse = 0.86 + 0.14 * sin(frameTimeCounter * 1.65 + worldPos.x * 0.55 - worldPos.z * 0.45 + worldPos.y * 0.35 + veinNoise * 4.5);

			// High-gloss mirror black obsidian crust contrasting sharply against molten emissive cracks.
			// Darken cooled obsidian crust albedo cleanly so LPV/SSGI bounce never lifts it to pale dusty rose-brown,
			// while keeping specular smoothness calibrated so sky reflection doesn't wash out straight-on faces.
			float crustMask = 1.0 - smoothstep(0.14, 0.58, veinMask);
			Albedo.rgb = mix(Albedo.rgb, Albedo.rgb * vec3(0.32, 0.28, 0.34), crustMask);
			SpecularTex.r = mix(max(SpecularTex.r, 0.56), clamp(SpecularTex.r, 0.80, 0.86), crustMask);
			SpecularTex.g = mix(max(SpecularTex.g, 0.045), max(SpecularTex.g, 0.075), crustMask);

			latexOverrideEmission = (veinMask > 0.06) ? clamp(veinMask * thermalPulse, 0.0, 253.0 / 255.0) : 0.0;
		} else if (isBiolumFlora || isEmissiveSpire || isBiolumCrystal) {
			float maxC = max(Albedo.r, max(Albedo.g, Albedo.b));
			float minC = min(Albedo.r, min(Albedo.g, Albedo.b));
			float chroma = max(maxC - minC, 0.0);
			bool hasLabEmissive = (SpecularTex.a > 0.01 && SpecularTex.a < 254.5 / 255.0);

			if (isEmissiveSpire) {
				// Glossy obsidian pinnacle body with selective crisp glowing tips/veins
				SpecularTex.r = max(SpecularTex.r, 0.84);
				SpecularTex.g = max(SpecularTex.g, 0.052);
			} else if (isBiolumCrystal) {
				// High-gloss resonant crystal facets
				SpecularTex.r = max(SpecularTex.r, 0.90);
				SpecularTex.g = max(SpecularTex.g, 0.068);
			}

			float selectiveMask = clamp(
				smoothstep(0.12, 0.46, chroma) * smoothstep(0.16, 0.58, maxC)
				+ smoothstep(0.62, 0.90, maxC) * 0.55,
				0.0,
				1.0
			);
			float baseEmissive = hasLabEmissive ? SpecularTex.a : (selectiveMask * EMISSIVE);
			latexOverrideEmission = (baseEmissive > 0.02) ? clamp(baseEmissive, 0.0, 253.0 / 255.0) : 0.0;
		}

		gl_FragData[1].rg = SpecularTex.rg;

		#if EMISSIVE_TYPE == 0
			gl_FragData[1].a = 0.0;

		#elif EMISSIVE_TYPE == 1
			if (latexOverrideEmission >= 0.0) {
				gl_FragData[1].a = latexOverrideEmission;
			} else {
				gl_FragData[1].a = EMISSIVE;
				if (EXCEPTIONAL_BLOCK(blockID))
					gl_FragData[1].a = SpecularTex.a;
			}

		#elif EMISSIVE_TYPE == 2
			if (latexOverrideEmission >= 0.0) {
				gl_FragData[1].a = latexOverrideEmission;
			} else {
				gl_FragData[1].a = SpecularTex.a;
				if (!EXCEPTIONAL_BLOCK(blockID) && SpecularTex.a <= 0.0)
					gl_FragData[1].a = EMISSIVE;
			}

		#elif EMISSIVE_TYPE == 3
			gl_FragData[1].a = SpecularTex.a;
		#endif

		#if defined FANCY_END_PORTAL && defined MC_NORMAL_MAP
			#if defined WORLD && !defined ENTITIES && !defined HAND
				if (PORTAL > 0) gl_FragData[1].a = endPortalEmission;
			#endif
		#endif

		#if SSS_TYPE == 0
			gl_FragData[1].b = 0.0;
		#elif SSS_TYPE == 1
			gl_FragData[1].b = SSSAMOUNT;
		#elif SSS_TYPE == 2
			gl_FragData[1].b = SpecularTex.b;
			if (SpecularTex.b < 65.0 / 255.0) gl_FragData[1].b = SSSAMOUNT;
		#elif SSS_TYPE == 3
			gl_FragData[1].b = SpecularTex.b;
		#endif
	#endif

	#ifdef ENTITIES
		Albedo.rgb = mix(Albedo.rgb, entityColor.rgb, clamp(entityColor.a * 1.5, 0.0, 1.0));
	#endif

	//////////////////////////////// 				////////////////////////////////
	////////////////////////////////	FINALIZE	////////////////////////////////
	//////////////////////////////// 				////////////////////////////////

	#ifdef WORLD
		#ifdef Puddles
			float porosity = 0.4;

			#ifdef Porosity
				porosity = SpecularTex.z >= 64.5 / 255.0 ? 0.0 : (SpecularTex.z * 255.0 / 64.0) * 0.65;
			#endif

			if (SpecularTex.g < 229.5 / 255.0 && !isMoltenLatex) Albedo.rgb = mix(Albedo.rgb, vec3(0.0), Puddle_shape * porosity);
		#endif

		vec2 PackLightmaps = vec2(torchlightmap, lmtexcoord.w);
		vec4 data1 = clamp(encode(viewToWorld(normal), PackLightmaps), 0.0, 1.0);

		gl_FragData[0] = vec4(encodeVec2(Albedo.x, data1.x), encodeVec2(Albedo.y, data1.y), encodeVec2(Albedo.z, data1.z), encodeVec2(data1.w, Albedo.w));

		gl_FragData[2] = vec4(viewToWorld(FlatNormals) * 0.5 + 0.5, VanillaAO);
	#endif
}
