#version 430 compatibility

#include "/lib/settings.glsl"

#ifdef TRANSLUCENT_COLORED_SHADOWS
	in vec4 color;
#else
	const vec4 color = vec4(1.0);
#endif

in vec2 texcoord;
uniform sampler2D tex;
uniform sampler2D noisetex;

//////////////////////////////VOID MAIN//////////////////////////////
//////////////////////////////VOID MAIN//////////////////////////////
//////////////////////////////VOID MAIN//////////////////////////////
//////////////////////////////VOID MAIN//////////////////////////////
//////////////////////////////VOID MAIN//////////////////////////////

float blueNoise(){
	return fract(texelFetch(noisetex, ivec2(gl_FragCoord.xy)%512, 0).a + 1.0/1.6180339887);
}


void main() {
	vec4 texSample = texture2D(tex, texcoord.xy);
	float alpha = texSample.a < 0.999 ? textureLod(tex, texcoord.xy, 0.0).a : texSample.a;
	vec4 shadowColor = vec4(texSample.rgb * color.rgb, alpha);

	#ifdef TRANSLUCENT_COLORED_SHADOWS
		if(shadowColor.a > 0.9999) shadowColor.rgb = vec3(0.0);
	#endif

	gl_FragData[0] = shadowColor;

	// gl_FragData[0] = vec4(texture2D(tex,texcoord.xy).rgb * color.rgb,  textureLod(tex, texcoord.xy, 0.0).a);

  	#ifdef Stochastic_Transparent_Shadows
		if(shadowColor.a < 0.999 && (shadowColor.a <= 0.001 || shadowColor.a < blueNoise())){
			discard;
			return;
		}
  	#endif
}
