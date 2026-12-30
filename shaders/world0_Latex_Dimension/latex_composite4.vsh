// OalgoCraft-Bliss-Vulkan — Latex Dimension Composite4 Vertex Shader
// Guarded variant of /dimensions/composite3.vsh preventing zero-sunPosition NaN propagation.

#include "/lib/settings.glsl"

out vec2 texcoord;
flat out vec3 zMults;

#if defined(OVERWORLD_SHADER) && defined(BorderFog)
	uniform sampler2D colortex4;
	flat out vec3 skyGroundColor;
#endif

flat out vec3 WsunVec;
flat out vec2 TAA_Offset;

uniform float far;
uniform float near;
uniform float dhFarPlane;
uniform float dhNearPlane;

uniform mat4 gbufferModelViewInverse;
uniform vec3 sunPosition;
uniform float sunElevation;

uniform int framemod8;
#include "/lib/TAA_jitter.glsl"

void main() {
	WsunVec = vec3(0.0, 1.0, 0.0);

	#ifdef OVERWORLD_SHADER
		#ifdef BorderFog
			vec3 fetchedGround = texelFetch(colortex4, ivec2(1, 37), 0).rgb / 1200.0 * Sky_Brightness;
			if (any(isnan(fetchedGround)) || any(isinf(fetchedGround))) fetchedGround = vec3(0.15, 0.08, 0.12);
			skyGroundColor = max(fetchedGround, vec3(0.0));
		#endif
		vec3 rawSun = mat3(gbufferModelViewInverse) * sunPosition;
		float rawSunLen2 = dot(rawSun, rawSun);
		WsunVec = rawSunLen2 > 1e-10 ? rawSun * inversesqrt(max(rawSunLen2, 1e-10)) : vec3(0.0, 1.0, 0.0);
	#endif

	#ifdef TAA
		TAA_Offset = offsets[framemod8];
	#else
		TAA_Offset = vec2(0.0);
	#endif
	zMults = vec3(1.0 / max(far * near, 1e-6), far + near, far - near);

	gl_Position = ftransform();
	texcoord = gl_MultiTexCoord0.xy;
}
