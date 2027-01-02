# clock: 7s

schedule function incendium:clocks/7s 7s replace
# [oalgocraft] idle short-circuit after reschedule
execute unless entity @a run return 0


# spawn caps
scoreboard players set %count in.spirit_count 0
execute as @e[type=vex,tag=in.spirit,predicate=incendium:dimension/nether] run scoreboard players add %count in.spirit_count 1

scoreboard players set %count in.toxic_count 0
execute as @e[type=slime,tag=in.toxic_slime,predicate=incendium:dimension/nether] run scoreboard players add %count in.toxic_count 1

# other
execute as @e[type=arrow,tag=in.temp_arrow,nbt={inGround:1b}] run kill @s

execute store result score %mob.griefing in.constants run gamerule mob_griefing

execute as @e[tag=laser] run tag @s remove laser
execute as @e[tag=in.laser] run tag @s remove in.laser
execute as @e[tag=in.shot] run tag @s remove in.shot

execute as @e[type=falling_block,tag=in.kill_fire] run kill @s

function incendium:technical/summon_helper
