- **port-26:** new `port/tools/patch_create_addon_render_state_26_4.py` stops the client crash on seeing certain blocks of Create
  addons (Electro Energetics, More Propulsion, Creating Space, Bits 'n' Bobs, Create Atomic, Simulated Thrusters): two
  render caches were never registered. It also gives every moving part of these blocks its own position and light, so
  they are no longer black or missing.
