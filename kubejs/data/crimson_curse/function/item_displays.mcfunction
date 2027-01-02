##V1.4.3_

execute if entity @s[tag=Pummeler,predicate=!crimson_curse:vehicle] run kill @s
execute if score Second Mass matches 14 as @s[tag=Bloodlink_Sentry] unless entity @e[type=wither_skeleton,tag=Bloodlink_Sentry,distance=..0.5] run kill @s
execute as @s[tag=Raid_Bomber_Bomb] run function crimson_curse:raid_bomber_bomb
execute if entity @s[tag=Raid_Bomber,predicate=!crimson_curse:vehicle] run kill @s
execute as @s[tag=Purified_Shovel] run function crimson_curse:purified_shovel_dome_passive
execute if entity @s[tag=Napalmer,predicate=!crimson_curse:vehicle] run kill @s
execute as @s[tag=Crimson_Repeller] run function crimson_curse:crimson_repeller_passive
execute as @s[tag=Flare_Cannon,predicate=!crimson_curse:vehicle] run function crimson_curse:flare_cannon_destroy
execute as @s[tag=Dash_Shadow] run function crimson_curse:dash_shadow_passive
execute as @s[tag=Purified_Katana] run function crimson_curse:purified_katana_slash_anim
