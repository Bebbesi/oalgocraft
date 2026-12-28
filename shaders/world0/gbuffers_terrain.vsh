#version 430 compatibility

#define OVERWORLD_SHADER
#define WORLD
#ifdef IRIS_FEATURE_TESSELLATION_SHADERS
	#define NEURAL_TESSELLATION_STAGE
#endif

#include "/dimensions/all_solid.vsh"
