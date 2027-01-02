##V1.4.3_

execute on origin if entity @s[tag=!Origin] run tag @s add Origin
execute if entity @p[tag=Origin] run scoreboard players operation @s ID = @p[tag=Origin] ID

execute as @s[tag=!Tagged_Arrow] run function crimson_curse:arrows_tagging

##Mobs
execute as @s[tag=Bloodlink_Sentry] run function crimson_curse:bloodlink_sentry_projectile
execute as @s[tag=Decayed_Skeleton] run function crimson_curse:decayed_skeleton_arrow
execute as @s[tag=Crimsonified_Skeleton] run function crimson_curse:crimsonified_skeleton_arrow

##Purified Bow
execute as @s[tag=Purified_Bow] run function crimson_curse:purified_bow_arrow
execute as @s[tag=Purified_Bow_Ground] run function crimson_curse:purified_bow_arrow_ground

##Purified Crossbow
execute as @s[tag=Purified_Crossbow] run function crimson_curse:purified_crossbow_arrow

##Metallic Bow
execute as @s[tag=Metallic_Bow] run function crimson_curse:metallic_bow_arrow
execute if entity @s[tag=Metallic_Arrow_Shard,nbt={inGround:true}] run kill @s

##Acceleration... nothing here anymore

##Singularity
execute as @s[scores={Singularity=1..2147483647}] run function crimson_curse:singularity_arrow

##Snaring
execute as @s[scores={Pod=1..2147483647}] run function crimson_curse:snaring_arrow

##Conductivity
execute as @s[scores={Transform_Timer=1..2147483647}] run function crimson_curse:conductivity_arrow

execute on origin if entity @s[tag=Origin] run tag @s remove Origin
