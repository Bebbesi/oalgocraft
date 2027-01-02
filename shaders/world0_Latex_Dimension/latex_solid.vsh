// OalgoCraft-Bliss-Vulkan — Latex Dimension Solid Terrain Vertex Shader
// Extends /dimensions/all_solid.vsh with dedicated V3 Latex Dimension block material masks:
//  - BLOCK_MOLTEN_LATEX (268): opaqueMasks = 0.65 (high-gloss obsidian lava + emissive veins + heat shimmer)
//  - BLOCK_BIOLUM_FLORA (269): opaqueMasks = 0.70 (silky underwater/land bioluminescent flora + gentle sway)
//  - BLOCK_EMISSIVE_SPIRE (270): opaqueMasks = 0.70 (rigid obsidian pinnacles with glowing emissive tips/veins)
//  - BLOCK_BIOLUM_CRYSTAL (271): opaqueMasks = 0.70 (rigid resonant bioluminescent gem/crystal clusters)
// Preserves PR #1355 waving discipline (rigid spires/crystals/stacked props never wave).

#include "/lib/settings.glsl"
#include "/lib/res_params.glsl"
#include "/lib/bokeh.glsl"
#include "/lib/blocks.glsl"
#include "/lib/entities.glsl"
#include "/lib/items.glsl"

#define BLOCK_MOLTEN_LATEX 268
#define BLOCK_BIOLUM_FLORA 269
#define BLOCK_EMISSIVE_SPIRE 270
#define BLOCK_BIOLUM_CRYSTAL 271

/*
!! DO NOT REMOVE !!
This code is from Chocapic13' shaders
Read the terms of modification and sharing before changing something below please !
!! DO NOT REMOVE !!
*/

#if defined HAND || !defined MC_NORMAL_MAP
	#undef POM
#endif

#ifdef POM
	#define MC_NORMAL_MAP
#endif

out vec4 color;
out float VanillaAO;

out vec4 lmtexcoord;
out vec4 normalMat;

out vec4 vtexcoordam; // .st for add, .pq for mul
out vec4 vtexcoord;

out vec3 FlatNormals;

#ifdef MC_NORMAL_MAP
	out vec4 tangent;
	attribute vec4 at_tangent;
#endif

uniform float frameTimeCounter;
const float PI48 = 150.796447372*WAVY_SPEED;
#define pi2wt (PI48 * frameTimeCounter)

attribute vec4 mc_Entity;
attribute vec4 mc_midTexCoord;

uniform int blockEntityId;
uniform int entityId;
flat out float blockID;

uniform int heldItemId;
uniform int heldItemId2;
flat out float HELD_ITEM_BRIGHTNESS;

flat out int NameTags;

uniform int frameCounter;
uniform float far;
uniform float aspectRatio;
uniform float viewHeight;
uniform float viewWidth;
uniform int hideGUI;
uniform float screenBrightness;
uniform int isEyeInWater;

flat out float SSSAMOUNT;
flat out float EMISSIVE;
flat out int LIGHTNING;
flat out int PORTAL;
flat out int SIGN;

uniform vec2 texelSize;

uniform int framemod8;
#include "/lib/TAA_jitter.glsl"

#include "/lib/projections.glsl"

vec2 calcWave(in vec3 pos) {
	float magnitude = abs(sin(dot(vec4(frameTimeCounter, pos), vec4(1.0, 0.005, 0.005, 0.005))) * 0.5 + 0.72) * 0.013;
	vec2 ret = (sin(pi2wt * vec2(0.0063, 0.0015) * 4.0 - pos.xz + pos.y * 0.05) + 0.1) * magnitude;
	return ret;
}

vec3 calcMovePlants(in vec3 pos) {
	vec2 move1 = calcWave(pos);
	float move1y = -length(move1);
	return vec3(move1.x, move1y, move1.y) * 5.0 * WAVY_STRENGTH;
}

vec3 calcWaveLeaves(in vec3 pos, in float fm, in float mm, in float ma, in float f0, in float f1, in float f2, in float f3, in float f4, in float f5) {
	float magnitude = abs(sin(dot(vec4(frameTimeCounter, pos), vec4(1.0, 0.005, 0.005, 0.005))) * 0.5 + 0.72) * 0.013;
	vec3 ret = (sin(pi2wt * vec3(0.0063, 0.0224, 0.0015) * 1.5 - pos)) * magnitude;
	return ret;
}

vec3 calcMoveLeaves(in vec3 pos, in float f0, in float f1, in float f2, in float f3, in float f4, in float f5, in vec3 amp1, in vec3 amp2) {
	vec3 move1 = calcWaveLeaves(pos, 0.0054, 0.0400, 0.0400, 0.0127, 0.0089, 0.0114, 0.0063, 0.0224, 0.0015) * amp1;
	return move1 * 5.0 * WAVY_STRENGTH;
}

#define SEASONS_VSH
#include "/lib/climate_settings.glsl"

uniform sampler2D noisetex;
float densityAtPos(in vec3 pos) {
	pos /= 18.0;
	pos.xz *= 0.5;
	vec3 p = floor(pos);
	vec3 f = fract(pos);
	vec2 uv = p.xz + f.xz + p.y * vec2(0.0, 193.0);
	vec2 coord = uv / 512.0;

	vec2 xy = texture2D(noisetex, coord).yx;
	return mix(xy.r, xy.g, f.y);
}

//////////////////////////////VOID MAIN//////////////////////////////
//////////////////////////////VOID MAIN//////////////////////////////
//////////////////////////////VOID MAIN//////////////////////////////
//////////////////////////////VOID MAIN//////////////////////////////
//////////////////////////////VOID MAIN//////////////////////////////

void main() {

	gl_Position = ftransform();

	#if defined ENTITIES && defined IS_IRIS
		if (entityId == 1599) gl_Position.z -= 10000;
	#endif

	vec3 position = mat3(gl_ModelViewMatrix) * vec3(gl_Vertex) + gl_ModelViewMatrix[3].xyz;

	/////// ----- COLOR STUFF ----- ///////
	color = gl_Color;

	VanillaAO = 1.0 - clamp(color.a, 0.0, 1.0);
	if (color.a < 0.3) color.a = 1.0;

	/////// ----- RANDOM STUFF ----- ///////
	lmtexcoord.xy = (gl_TextureMatrix[0] * gl_MultiTexCoord0).xy;

	vec2 midcoord = (gl_TextureMatrix[0] * mc_midTexCoord).st;
	vec2 texcoordminusmid = lmtexcoord.xy - midcoord;
	vtexcoordam.pq  = abs(texcoordminusmid) * 2.0;
	vtexcoordam.st  = min(lmtexcoord.xy, midcoord - texcoordminusmid);
	vtexcoord.xy    = sign(texcoordminusmid) * 0.5 + 0.5;

	vec2 lmcoord = gl_MultiTexCoord1.xy / 240.0;
	lmtexcoord.zw = lmcoord;

	#ifdef MC_NORMAL_MAP
		vec3 alterTangent = gl_NormalMatrix * at_tangent.rgb;
		float altTanLen = length(alterTangent);
		tangent = vec4(altTanLen > 1e-6 ? alterTangent / altTanLen : vec3(1.0, 0.0, 0.0), at_tangent.w);
	#endif

	vec3 rawNormal = gl_NormalMatrix * gl_Normal;
	float rawNormalLen = length(rawNormal);
	normalMat = vec4(rawNormalLen > 1e-6 ? rawNormal / rawNormalLen : vec3(0.0, 1.0, 0.0), 1.0);

	FlatNormals = normalMat.xyz;

	blockID = mc_Entity.x;

	if (blockID == BLOCK_GROUND_WAVING_VERTICAL || blockID == BLOCK_GRASS_SHORT || blockID == BLOCK_GRASS_TALL_LOWER || blockID == BLOCK_GRASS_TALL_UPPER) normalMat.a = 0.60;

	PORTAL = 0;
	SIGN = 0;

	#if defined WORLD && !defined HAND
		if (blockEntityId == BLOCK_SIGN) SIGN = 1;
		if (blockEntityId == BLOCK_END_PORTAL || blockEntityId == 187) PORTAL = 1;
	#endif

	NameTags = 0;

	#ifdef ENTITIES
		if (entityId == ENTITY_ITEM_FRAME) SIGN = 1;
		if (entityId == ENTITY_SSS_MEDIUM || entityId == ENTITY_SSS_WEAK || entityId == ENTITY_PLAYER || entityId == 2468) normalMat.a = 0.45;
	#endif

	if (mc_Entity.x == BLOCK_AIR_WAVING) normalMat.a = 0.55;

	// Latex Dimension V3 custom material masks (distinct from 0.45/0.50/0.55/0.60/0.75/1.0)
	if (blockID == BLOCK_MOLTEN_LATEX) {
		normalMat.a = 0.65;
	} else if (blockID == BLOCK_BIOLUM_FLORA || blockID == BLOCK_EMISSIVE_SPIRE || blockID == BLOCK_BIOLUM_CRYSTAL) {
		normalMat.a = 0.70;
	}

	/////// ----- EMISSIVE STUFF ----- ///////
	EMISSIVE = 0.0;
	LIGHTNING = 0;

	HELD_ITEM_BRIGHTNESS = 0.0;
	#ifdef Hand_Held_lights
		if (heldItemId > 999 || heldItemId2 > 999) HELD_ITEM_BRIGHTNESS = 0.9;
	#endif

	// normal block lightsources
	if (mc_Entity.x >= 100 && mc_Entity.x < 300) EMISSIVE = 0.5;
	if (blockID == BLOCK_MOLTEN_LATEX) EMISSIVE = 0.85;
	if (blockID == BLOCK_BIOLUM_FLORA) EMISSIVE = 0.72;
	if (blockID == BLOCK_EMISSIVE_SPIRE) EMISSIVE = 0.78;
	if (blockID == BLOCK_BIOLUM_CRYSTAL) EMISSIVE = 0.74;

	#ifdef ENTITIES
		if (entityId == ENTITY_LIGHTNING) {
			LIGHTNING = 1;
			normalMat.a = 0.50;
		}
	#endif

	/////// ----- SSS STUFF ----- ///////
	SSSAMOUNT = 0.0;

	#ifdef WORLD
		// strong
		if (
			mc_Entity.x == BLOCK_GROUND_WAVING || mc_Entity.x == BLOCK_GROUND_WAVING_VERTICAL ||
			mc_Entity.x == BLOCK_GRASS_SHORT || mc_Entity.x == BLOCK_GRASS_TALL_UPPER || mc_Entity.x == BLOCK_GRASS_TALL_LOWER ||
			mc_Entity.x == BLOCK_SSS_STRONG || mc_Entity.x == BLOCK_SAPLING
		) {
			SSSAMOUNT = 1.0;
		}

		// medium
		if (
			mc_Entity.x == BLOCK_SSS_WEAK || mc_Entity.x == BLOCK_SSS_WEAK_2 || mc_Entity.x == BLOCK_AIR_WAVING ||
			mc_Entity.x == BLOCK_GLOW_LICHEN || mc_Entity.x == BLOCK_SNOW_LAYERS || mc_Entity.x == BLOCK_CARPET ||
			mc_Entity.x == BLOCK_AMETHYST_BUD_MEDIUM || mc_Entity.x == BLOCK_AMETHYST_BUD_LARGE || mc_Entity.x == BLOCK_AMETHYST_CLUSTER ||
			mc_Entity.x == BLOCK_BAMBOO || mc_Entity.x == BLOCK_SAPLING || mc_Entity.x == BLOCK_VINE || mc_Entity.x == BLOCK_CAVE_VINE_BERRIES
		) {
			SSSAMOUNT = 0.5;
		}

		if (blockID == BLOCK_BIOLUM_FLORA) SSSAMOUNT = 0.75;
		if (blockID == BLOCK_BIOLUM_CRYSTAL) SSSAMOUNT = 0.60;

		// low
		#ifdef MISC_BLOCK_SSS
			if (mc_Entity.x == BLOCK_SSS_WEIRD || mc_Entity.x == BLOCK_GRASS) SSSAMOUNT = 0.25;
		#endif

		#ifdef ENTITIES
			#ifdef MOB_SSS
				if (entityId == ENTITY_SSS_MEDIUM) SSSAMOUNT = 0.75;
				if (entityId == ENTITY_SSS_WEAK || entityId == ENTITY_PLAYER) SSSAMOUNT = 0.4;
			#endif
		#endif

		#ifdef BLOCKENTITIES
			if (blockEntityId == BLOCK_SSS_WEAK_3) SSSAMOUNT = 0.4;
		#endif

		vec3 worldpos = mat3(gbufferModelViewInverse) * position + gbufferModelViewInverse[3].xyz;

		#ifdef WAVY_PLANTS
			if (mc_Entity.x > 0.0 && dot(position, position) < 4096.0) {
				bool InterpolateFromBase = gl_MultiTexCoord0.t < max(mc_midTexCoord.t, abs(viewToWorld(FlatNormals).y));
				if (
					(InterpolateFromBase && (mc_Entity.x == BLOCK_GRASS_TALL_LOWER || mc_Entity.x == BLOCK_GRASS_SHORT || mc_Entity.x == BLOCK_SAPLING || mc_Entity.x == BLOCK_GROUND_WAVING_VERTICAL))
					|| (!InterpolateFromBase && (mc_Entity.x == BLOCK_VINE))
					|| (mc_Entity.x == BLOCK_GRASS_TALL_UPPER || mc_Entity.x == BLOCK_AIR_WAVING)
					#ifndef RP_MODEL_FIX
						|| (InterpolateFromBase && (mc_Entity.x == BLOCK_GROUND_WAVING)) || (mc_Entity.x == BLOCK_CAVE_VINE_BERRIES)
					#endif
				) {
					if (mc_Entity.x == BLOCK_AIR_WAVING || mc_Entity.x == BLOCK_CAVE_VINE_BERRIES) {
						worldpos += calcMoveLeaves(worldpos + cameraPosition, 0.0040, 0.0064, 0.0043, 0.0035, 0.0037, 0.0041, vec3(1.0, 0.2, 1.0), vec3(0.5, 0.1, 0.5)) * lmtexcoord.w;
					} else {
						worldpos += calcMovePlants(worldpos + cameraPosition) * max(lmtexcoord.w, 0.5);
					}
				} else if (InterpolateFromBase && blockID == BLOCK_BIOLUM_FLORA) {
					// Gentle silky sway for flexible bioluminescent aquatic & land flora (works both underwater and on land)
					worldpos += calcMovePlants((worldpos + cameraPosition) * 0.72) * 0.48;
				}
			}
		#endif

		#ifdef PLANET_CURVATURE
			float curvature = length(worldpos) / (16 * 8);
			worldpos.y -= curvature * curvature * CURVATURE_AMOUNT;
		#endif

		position = mat3(gbufferModelView) * worldpos + gbufferModelView[3].xyz;

		gl_Position = toClipSpace4alt(position);
	#endif

	#if defined Seasons && defined WORLD && !defined ENTITIES && !defined BLOCKENTITIES && !defined HAND
		YearCycleColor(color.rgb, gl_Color.rgb, mc_Entity.x == BLOCK_AIR_WAVING, true);
	#endif

	#ifdef TAA_UPSCALING
		gl_Position.xy = gl_Position.xy * RENDER_SCALE + RENDER_SCALE * gl_Position.w - gl_Position.w;
	#endif

	#ifdef TAA
		gl_Position.xy += offsets[framemod8] * gl_Position.w * texelSize;
	#endif

	#if DOF_QUALITY == 5
		vec2 jitter = clamp(jitter_offsets[frameCounter % 64], -1.0, 1.0);
		jitter = rotate(radians(float(frameCounter))) * jitter;
		jitter.y *= aspectRatio;
		jitter.x *= DOF_ANAMORPHIC_RATIO;

		#if MANUAL_FOCUS == -2
			float focusMul = 0;
		#elif MANUAL_FOCUS == -1
			float focusMul = gl_Position.z - mix(pow(512.0, clamp(screenBrightness, 0.0, 1.0)), 512.0 * screenBrightness, 0.25);
		#else
			float focusMul = gl_Position.z - MANUAL_FOCUS;
		#endif

		vec2 totalOffset = (jitter * JITTER_STRENGTH) * focusMul * 1e-2;
		gl_Position.xy += hideGUI >= 1 ? totalOffset : vec2(0);
	#endif
}
