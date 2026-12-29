#version 430 compatibility
#include "/lib/settings.glsl"
#ifdef IS_LPV_ENABLED
#endif

#define RENDER_SHADOW

/*
!! DO NOT REMOVE !!
This code is from Chocapic13' shaders
Read the terms of modification and sharing before changing something below please !
!! DO NOT REMOVE !!
*/

#ifdef IS_LPV_ENABLED
	attribute vec4 mc_Entity;
	#ifdef IRIS_FEATURE_BLOCK_EMISSION_ATTRIBUTE
		attribute vec4 at_midBlock;
	#else
		attribute vec3 at_midBlock;
	#endif
	attribute vec3 vaPosition;

	#ifdef LPV_ENTITY_LIGHTS
		uniform usampler1D texBlockData;
	#endif
	
	uniform int renderStage;
	uniform vec3 chunkOffset;
    uniform int currentRenderedItemId;
	uniform int blockEntityId;
	uniform int entityId;

	#include "/lib/projections.glsl"
	#include "/lib/blocks.glsl"
	#include "/lib/entities.glsl"
	#include "/lib/voxel_common.glsl"
	#include "/lib/voxel_write.glsl"
#endif

void main() {
	#if defined IS_LPV_ENABLED && (defined MC_GL_EXT_shader_image_load_store || defined IRIS_FEATURE_CUSTOM_IMAGES)
		#ifdef LPV_NOSHADOW_HACK
			vec3 playerpos = gl_Vertex.xyz;
			vec3 voxelWorldNormal = gl_Normal;
		#else
			vec3 position = mat3(gl_ModelViewMatrix) * vec3(gl_Vertex) + gl_ModelViewMatrix[3].xyz;
			vec3 playerpos = toShadowSpace(position);
			vec3 voxelWorldNormal = mat3(shadowModelViewInverse) * (gl_NormalMatrix * gl_Normal);
		#endif

		PopulateShadowVoxel(playerpos, voxelWorldNormal);
	#endif

	gl_Position = vec4(10.0, 10.0, 10.0, 1.0);
}