#include "/lib/settings.glsl"
#include "/lib/res_params.glsl"

/*
!! DO NOT REMOVE !!
This code is from Chocapic13' shaders
Read the terms of modification and sharing before changing something below please !
!! DO NOT REMOVE !!
*/

out vec4 color;
out vec2 texcoord;
#if defined(SPIDER_EYES) || defined(GLOWING)
out float oalgoViewDist;
uniform float far;
#endif
// flat out float exposure;

uniform sampler2D colortex4;

uniform vec2 texelSize;
uniform int framemod8;
#include "/lib/TAA_jitter.glsl"

#include "/lib/projections.glsl"
					
//////////////////////////////VOID MAIN//////////////////////////////
//////////////////////////////VOID MAIN//////////////////////////////
//////////////////////////////VOID MAIN//////////////////////////////
//////////////////////////////VOID MAIN//////////////////////////////
//////////////////////////////VOID MAIN//////////////////////////////

void main() {
	color = gl_Color;

	texcoord = (gl_TextureMatrix[0] * gl_MultiTexCoord0).st;

	#if defined ENCHANT_GLINT || defined SPIDER_EYES || defined BEACON_BEAM || defined GLOWING
		// exposure = texelFetch(colortex4,ivec2(10,37),0).r;

		vec3 position = mat3(gl_ModelViewMatrix) * vec3(gl_Vertex) + gl_ModelViewMatrix[3].xyz;
		#if defined(SPIDER_EYES) || defined(GLOWING)
			oalgoViewDist = length(position);
		#endif
		#ifdef PLANET_CURVATURE
			#if defined(SPIDER_EYES) || defined(GLOWING)
			if (oalgoViewDist <= max(95.0, far * 2.25))
			#endif
			{
				vec3 worldpos = mat3(gbufferModelViewInverse) * position + gbufferModelViewInverse[3].xyz;
				float curvature = length(worldpos) / (16.0 * 8.0);
				worldpos.y -= curvature * curvature * CURVATURE_AMOUNT;
				position = mat3(gbufferModelView) * worldpos + gbufferModelView[3].xyz;
			}
		#endif
		#if defined SPIDER_EYES || defined ENCHANT_GLINT || defined GLOWING
			// Prevent Vulkan Reverse-Z coplanar z-fighting against solid mob/item meshes without shifting screen-space XY
			// Skip pulling distant sky-dome quads (e.g. CelesTech sky at >= max(99.5, 3.38 * far)) closer to camera
			#if defined(SPIDER_EYES) || defined(GLOWING)
				if (oalgoViewDist <= max(95.0, far * 2.25)) position *= 0.999;
			#else
				position *= 0.999;
			#endif
		#endif
		gl_Position = toClipSpace4alt(position);
	#else
		gl_Position = ftransform();
	#endif

	#ifdef BEACON_BEAM
		if(gl_Color.a < 1.0) gl_Position = vec4(10,10,10,0);
	#endif

	#ifdef TAA_UPSCALING
		gl_Position.xy = (gl_Position.xy + gl_Position.w) * RENDER_SCALE-gl_Position.w;
	#endif
	#ifdef TAA
	    gl_Position.xy += offsets[framemod8] * gl_Position.w * texelSize;
	#endif
}
