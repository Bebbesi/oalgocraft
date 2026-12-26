#!/usr/bin/env python3
"""Runtime test of the Mekanism -> TFMG/Chemica bridge recipes on the running test server (needs RCON).

Builds a Create mixer rig at 0 200 0 (basin, mixer two blocks above, cogwheel beside it, creative motor at 64 RPM:
the mixer needs at least ~30 RPM, the motor default of 16 RPM never starts it), fills the basin with 1000 mB of each
input fluid and prints what is left and what came out after 7 seconds.  python scripts/bridge_mixer_test.py
"""
import sys, time, json, glob, os
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from rcon import Rcon
r = Rcon()
for c in ('forceload add 0 0', 'fill -3 199 -3 3 206 3 minecraft:air', 'fill -3 199 -3 3 199 3 minecraft:stone',
          'setblock 0 202 0 create:mechanical_mixer', 'setblock 1 202 0 create:cogwheel[axis=y]',
          'setblock 1 203 0 create:creative_motor[facing=down]{ScrollValue:64}'):
    r.cmd(c)
for f in sorted(glob.glob(os.path.join(ROOT, 'kubejs', 'data', 'oalgocraft', 'recipe', 'bridge', 'mixing', '*.json'))):
    j = json.load(open(f, encoding='utf-8'))
    fin, amt = j['ingredients'][0]['fluid'], j['ingredients'][0]['amount']
    out = j['results'][0]
    r.cmd('setblock 0 200 0 minecraft:air'); r.cmd('setblock 0 200 0 create:basin')
    m = r.cmd('data merge block 0 200 0 {InputTanks:[{TankContent:{Fluid:{id:"%s",amount:1000}}},{TankContent:{}}]}' % fin)
    before = r.cmd('data get block 0 200 0 InputTanks[0].TankContent')
    r.cmd('summon item 0.5 201.5 0.5 {Item:{id:"minecraft:stick",count:1}}')
    time.sleep(7)
    it = r.cmd('data get block 0 200 0 InputTanks[0].TankContent').split('data: ')[-1]
    ot = r.cmd('data get block 0 200 0 OutputTanks').split('data: ')[-1]
    print(os.path.basename(f), '| need', fin, amt, '->', out['id'], out['amount'])
    print('   merge:', m, '| before:', before.split('data: ')[-1])
    print('   input left:', it, '| output:', ot[:200])
