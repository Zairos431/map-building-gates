# Review: "10 free GitHub repos for AAA-style games" (2026-12-30)

Doug shared a YouTube Short with this title and asked whether anything in it is useful to us.
The list is the one that's going around online: JoltPhysics, Terrain3D, Effekseer, godot_voxel,
recastnavigation, material-maker, ozz-animation, meshoptimizer, FastNoise2, The-Forge.

## Short answer

One is worth doing now (**Material Maker**), one might matter later (**Terrain3D**), and the rest we
can skip. None of them plug into map-building-gates directly. This repo writes room numbers,
colors and a `look` name into `world.json`, and the Godot game decides what each look draws. So
any visual upgrade starts in the game and only then gets a gate here.

The video's title oversells it. These aren't Claude Code add-ons. Most are C++ building blocks
for people writing their own engine, and having them doesn't make Claude better at games.

## Verdict per repo

| Repo | What it is | Verdict | Why |
| --- | --- | --- | --- |
| material-maker | Free app for making textures (walls, floors, metal) | **Use** | MIT license, has a command-line export, writes Godot 4 materials. Details below. |
| Terrain3D | Godot plugin for big outdoor terrain | **Later** | Only matters if outdoor maps happen (garden is out of scope). Needs Godot 4.4+. |
| Effekseer | Particle effects (muzzle flash, sparks) | Skip for now | Nothing to do with maps. Users report it breaking on Godot 4.3/4.4, and Godot's built-in particles cover the basics. |
| JoltPhysics | Physics engine | Skip | Already built into recent Godot. One project setting turns it on. |
| recastnavigation | Enemy pathfinding | Skip | Godot's navigation is already built on it. |
| FastNoise2 | Noise for random terrain or textures | Skip | Godot has FastNoiseLite built in. |
| meshoptimizer | Makes 3D models lighter | Skip | Godot already uses it when it imports models. |
| godot_voxel | Minecraft-style editable worlds | Skip | Big change of game style, and needs a special Godot build or extension. |
| ozz-animation | Character animation library (C++) | Skip | For people writing their own engine. Godot has its own animation system. |
| The-Forge | A whole rendering engine (C++) | Skip | Same: it would replace Godot, not add to it. |

## Material Maker: how it would work

Checked by reading Material Maker's own code and docs (version 1.8, latest commit 2026-12-24).
**Not verified by running it.** This cloud session couldn't download the app, and it needs a real
graphics card.

1. **Install** Material Maker 1.8 on Doug's PC. It's free under the MIT license, so it's fine for
   commercial use too.
2. **It ships with ready materials** that suit a bunker: `rusted_metal`, `metal_pattern` (3 kinds),
   `tiles`, `floor1`, `floor2`, `stone_wall`, `bricks`, `stylized_wall` and others (43 in total).
3. **One command exports a material** without opening the app:

   ```
   material_maker --export-material --target "Godot/Godot 4 Standard" --size 1024 -o <out_dir> rusted_metal.ptex
   ```

   Wildcards work (`*.ptex`), and `--size` defaults to 2048.
4. **What you get** for each material: `<name>_albedo.png` (color), `<name>_orm.png` (roughness and
   metal), `<name>_normal.png` (surface bumps), plus emission/height images when the material has
   them, and `<name>.tres`, a Godot 4 material file that links them all.
5. **Game side (on Doug's PC, not in this repo):** the Home FPS room builder gives each room's walls
   and floor the material for its `look` (`hall`, `fight`, `bunker`). The palette color can still
   tint it, so the existing colors keep meaning something.
6. **This repo, after step 5 works:** add a flavor gate, `G-TEX-01` (which material each look uses,
   flag `suggested`), and a hard check that any material a map names really exists. That's the
   same idea as `D-PAL-01`, which already checks that each room's color is in the palette.

## Risks

- **Needs a graphics card.** Material Maker makes textures on the GPU (compute shaders). Fine on a
  gaming PC, not on a plain server.
- **The command line has been flaky.** It was missing in some releases and came back in 1.5. One
  user reported it closing instantly on 1.4/1.5. Test it once by hand before building on it.
- **Godot version.** Material Maker 1.8 is built on Godot 4.8. Its `.tres` files should load in
  recent Godot 4 versions, but check against the version Home FPS uses.

## A simpler option

If the goal is only "walls look better", free CC0 texture sites (ambientCG, Poly Haven) are faster:
download a concrete and a metal set, no tool needed. Material Maker is better when we want the AI to
make new variations by itself (change the rust amount, tile size or color, then export), which fits
the gates idea: the AI fills a flavor gate and a script produces the result.

## First test (about 15 minutes on Doug's PC)

1. Install Material Maker 1.8.
2. Run the export command above on `rusted_metal.ptex` (it's in the app's `examples` folder).
3. Check that the PNGs and the `.tres` file appear, then drag the `.tres` onto a wall in Godot.

If that works, the next step is the game-side change in step 5.

## Decided (2026-12-30)

Doug went with these recommendations:

- **Try Material Maker first** (the first test above), with CC0 textures as the fallback if its
  command line won't run. Terrain3D waits until outdoor maps are in scope.
- **Starting material for each look:**

  | Look | Material | Why |
  | --- | --- | --- |
  | `hall` | `tiles` | Clean and easy to read, so the start room feels calm |
  | `bunker` | `stone_wall` | Heavy, solid walls |
  | `fight` | `rusted_metal` | Rough and darker, so it feels like danger |

  These are starting picks, not final. Swap any of them once they're seen in the game.
