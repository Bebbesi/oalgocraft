# [oalgocraft] zero-exception toggle (replaces terminal execute if that threw 'Test failed' every 2t)
execute if score $toggle in.constants matches 1 run scoreboard players set $toggle in.constants 2
execute if score $toggle in.constants matches 0 run scoreboard players set $toggle in.constants 1
execute unless score $toggle in.constants matches 1 run scoreboard players set $toggle in.constants 0

# pipeline sentry "lives" particles
scoreboard players add $sentry_lives in.dummy 1
execute if score $sentry_lives in.dummy matches 89.. run scoreboard players set $sentry_lives in.dummy -90
