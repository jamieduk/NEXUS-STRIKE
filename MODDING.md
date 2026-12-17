# NEXUS STRIKE — Modding & Character Skins Guide

NEXUS STRIKE supports drop-in **character skins** and **mod packs** without changing any game code. Skins are pure JSON data (no scripts or executables are loaded), so they are safe to download and share.

- Put a character in `./skins/<Character-Name>/`
- Put a mod pack in `./mods/<Mod-Name>/` (mods can ship one or more characters under `./mods/<Mod-Name>/skins/<Character-Name>/`)
- Pick your character in **Settings → Character**
- Press **REFRESH SKINS** after adding or editing files (or reopen the Settings tab)

If a skin folder is missing, misspelled or contains invalid JSON, the game simply uses the built-in striker model — nothing breaks.

---

## 1. Quick start: make a character skin

1. Create a folder in `./skins/` named after your character, e.g. `skins/MyHero/`.
2. Add `skin.json` inside it.
3. Optional: add a square `icon.png` (256×256 recommended) for the Settings preview. Without one, the game draws a palette placeholder automatically.
4. In game open **Settings → Character** and press **REFRESH SKINS**. Your character appears in the list; select it and play.

Minimal `skins/MyHero/skin.json`:

```json
{
  "author": "Your Name",
  "description": "A short description shown in Settings → Character.",
  "version": "1.0",
  "beacon": true,
  "parts": [
    { "pos": [-0.13, 0.39, 0], "size": [0.20, 0.73, 0.24], "color": "#2b3445", "anim": "leg_l" },
    { "pos": [ 0.13, 0.39, 0], "size": [0.20, 0.73, 0.24], "color": "#2b3445", "anim": "leg_r" },
    { "pos": [0, 1.10, 0],      "size": [0.50, 0.62, 0.31], "color": "#dfe4ee" },
    { "pos": [0, 1.34, -0.17],  "size": [0.22, 0.09, 0.045], "color": "@team", "emissive": 0.8 },
    { "pos": [0, 1.61, 0],      "size": [0.34, 0.35, 0.34], "color": "#1e2330" },
    { "pos": [0, 1.64, -0.18],  "size": [0.29, 0.10, 0.045], "color": "@team", "emissive": 1.0 }
  ]
}
```

### How skins are matched

The **folder name is the character name** (case-insensitive). It is what gets saved in your settings and sent to other players in online games.

- **Your character** is chosen in **Settings → Character**. It is used for your player in local, split-screen and online matches.
- **Bots** automatically try to use the skin matching their bot name. The example skins include `Vex`, `Nova` and `Rook`, so those bots wear them automatically. If no matching skin exists they use the built-in model.
- **Online players** send their chosen character name to the server. Everyone who has a skin folder with that same name installed renders that skin; anyone without it sees the built-in striker instead. The same applies to you when joining a game hosted by someone else.
- **Priority**: `./skins/<Name>/` wins over a mod with the same character name. Otherwise mod folders are loaded alphabetically. `Default` is reserved for the built-in model.

---

## 2. `skin.json` reference

Top-level fields:

| Field | Type | Default | Meaning |
|---|---|---|---|
| `author` | string | `"Unknown"` | Shown under the character name and in the preview. |
| `description` | string | `""` | Shown in Settings → Character (long descriptions are shortened in the preview). |
| `version` | string | `"1"` | Free-form version label. |
| `beacon` | boolean | `true` | Adds the small floating team-coloured marker above the character's head. Set `false` to hide it. |
| `parts` | array | required | One or more boxes making up the model. Up to 256 are loaded. |
| `name` | string | folder name | Optional informational field; the **folder name** is always the canonical character name. |

Each entry in `parts`:

| Field | Type | Meaning |
|---|---|---|
| `pos` | `[x, y, z]` | Centre of the box in model space (see coordinates below). |
| `size` | `[width, height, depth]` | Full extents of the box, not half-sizes. |
| `color` | string or array | See colours below. Default white. |
| `emissive` | number `0.0–1.6` | Optional glow strength (default `0`). Values near `1` make bright neon/visor parts. |
| `anim` | string | Optional animation: `leg_l`, `leg_r`, `arm_l`, `arm_r`, `bob` (or `none`). |

### Model space

NEXUS STRIKE characters are built from cubes rendered with instancing. The model is a little under 2 metres tall:

- **`y` is up**: `y = 0` is the ground (feet), head is around `y = 1.6`, shoulders around `y = 1.3`.
- **`x` is right**: left/right sides use negative/positive `x` (roughly ±0.15 for legs, ±0.35 for arms/shoulders).
- **`z` is depth**: **negative `z` is the front of the character** (chest plate, visor, gun barrel), positive `z` is the back (backpack, cloak).
- The example `Striker` skin is the built-in model written as a skin and is the best template: `skins/Striker/skin.json`.
- A gun/weapon held forward typically sits around `x = 0.20, y = 1.06, z = -0.38` (with the barrel at `z = -0.69`). Skins include their own weapon box; the game does not separate it.
- There is no per-part rotation. Keep boxes axis-aligned like the examples; you can tilt a character's whole facing with `anim` swings only. (If you need angled detail, stack a few offset boxes.)

### Animations

| `anim` | Effect |
|---|---|
| `leg_l` / `leg_r` | Swings the part forward/back while walking (use opposite legs). |
| `arm_l` / `arm_r` | Swings the part opposite the legs at reduced amplitude. |
| `bob` | Gentle up/down float — nice for antenna tips, drones or decorative pieces. |
| omitted / `none` | Static part. |

Example leg pair:

```json
{ "pos": [-0.13, 0.39, 0], "size": [0.20, 0.73, 0.24], "color": "#2b3445", "anim": "leg_l" },
{ "pos": [ 0.13, 0.39, 0], "size": [0.20, 0.73, 0.24], "color": "#2b3445", "anim": "leg_r" }
```

### Colours

`color` accepts any of:

- **Hex strings**: `"#rrggbb"`, `"#rgb"` or `"#rrggbbaa"`.
- **RGB/RGBA arrays**: `[0.2, 0.8, 1.0]` or `[80, 200, 255]` (values over 1 are treated as 0–255) or with alpha `[r, g, b, a]`.
- **Named colours**: `"white"`, `"black"`, `"dark"`, `"metal"`, `"light"`, `"gold"`, `"red"`, `"green"`, `"blue"`, `"amber"`, `"orange"`, `"cyan"`, `"magenta"`, `"skin"`, `"glass"`.
- **Team tokens** (strings starting with `@`): these resolve at render time so a single skin works for every team and for the Juggernaut.

| Token | Resolves to |
|---|---|
| `@team` / `@team_glow` | Player's team colour (Blue/Red in team modes, FFA slot colour in free-for-all, gold for the Juggernaut). |
| `@team_dark` | Darker shade of the team colour — good for armour plates. |
| `@gold` | Juggernaut gold `#ffb82e`-ish. |
| `@white`, `@black`, `@dark`, `@metal`, `@light` | Neutral palette used by the built-in model. |
| `@red`, `@green`, `@blue`, `@amber`, `@orange`, `@cyan`, `@magenta`, `@skin`, `@glass` | Handy fixed colours. |

Using at least one `@team`/`@team_glow` accent (visor, chest core, shoulder stripe) is recommended so teammates and enemies remain easy to tell apart, especially if two players pick the same skin.

### Limits & safety

- Max 256 parts per skin; extra parts are ignored.
- Positions are clamped to ±6 and sizes to `0.01–5.0`; emissive to `0.0–1.6`.
- Invalid parts are skipped; if no valid parts remain (or `skin.json` is missing/broken), the skin is ignored and players using it fall back to the built-in striker.
- Only `skin.json` and `icon.png` are read. No Python, JavaScript or other executable content is loaded from `skins/` or `mods/`.

---

## 3. Preview icons

Add `icon.png` (square, e.g. 256×256) to a character folder. Settings → Character shows it in the card grid and the preview panel. Without an icon the game draws a 2×2 palette preview from your skin's colours.

To regenerate the shipped example icons after editing an example skin (requires a working display/OpenGL):

```bash
SDL_VIDEODRIVER=x11 .venv/bin/python tools/generate_skin_icons.py
```

This developer tool renders every discovered skin in-game and writes its `icon.png`. You do not need it for normal play.

---

## 4. Making mods

Mods are drop-in folders under `./mods/`. The currently supported mod type is character packs:

```
mods/
  my_cool_pack/
    README.md            (optional, recommended)
    skins/
      MyHero/
        skin.json
        icon.png         (optional but nice)
      MyRival/
        skin.json
```

- Each mod lives in its own folder (`mods/<Mod-Name>/`); keep it self-contained so it can be zipped and shared.
- Characters inside `mods/<Mod-Name>/skins/<Character-Name>/` appear in Settings → Character exactly like skins in `./skins/`. The preview labels them with a `Mod: <Mod-Name>` chip and the skin path is `./mods/<Mod-Name>/skins/<Character-Name>/skin.json`.
- If a character name exists both in `./skins/` and a mod, the `./skins/` version wins. Name your characters uniquely to avoid confusion.
- Mods never run code; they only contribute data files (currently character skins). That means a mod cannot break the game — at worst its invalid parts are skipped.
- To install a mod: unzip/copy its folder into `./mods/`, then press **REFRESH SKINS** in Settings → Character.
- To share a skin without a full mod pack, just zip the single character folder and tell people to put it in `./skins/`.

### Ideas for future mod types

The game's arenas and modes are still defined in Python (`nexus/world.py`, `nexus/config.py`) in this release. Character skins are fully data-driven; future versions can extend the same `mods/<Mod>/...` convention to data-driven arenas, weapons and modes without changing the folder layout described here.

---

## 5. Included example content

| Location | Character | Notes |
|---|---|---|
| `skins/Striker/` | Striker | Built-in striker written as a skin; heavily uses `@team` tokens. Good starting template. |
| `skins/Ghost/` | Ghost | Hooded white stealth specialist with an ice-blue visor. |
| `skins/Vex/` | Vex | Purple/gold scout with an antenna; bot **Vex** wears it automatically. |
| `skins/Nova/` | Nova | White/blue star ranger with magenta armour; bot **Nova** wears it automatically. |
| `skins/Rook/` | Rook | Heavy armoured bruiser with hazard stripes and a rotary cannon; bot **Rook** wears it automatically. |
| `mods/example_ember_pack/skins/Ember/` | Ember | Example drop-in mod pack: charcoal fighter with molten orange seams. Demonstrates the `mods/` layout. |

Set **Settings → Character → Default** to use the original built-in striker with no skin files required.

---

## 6. Troubleshooting

- **My skin doesn't appear** — check the folder is `./skins/<Name>/skin.json`, the JSON is valid (no trailing commas/comments), and press **REFRESH SKINS** (or change tabs and come back).
- **The game shows the built-in striker instead** — the selected character name has no matching valid skin on this machine. The setting is saved by name; on another PC (or after deleting a folder) it safely falls back to Default/built-in. Re-select or install the matching folder.
- **My character is invisible / partly missing** — make sure `parts` is non-empty, `pos`/`size` are arrays of three numbers, and sizes are not zero/negative. Compare against `skins/Striker/skin.json`.
- **Wrong facing** — the front of the model is **negative Z**. Visors and chest plates belong at negative `z`.
- **Online friends see the wrong look** — skins are matched by name from each player's own `./skins` / `./mods` folders. Send them the skin folder and make sure it has the same character name; otherwise they see the built-in striker.
- **Reset to the default look** — Settings → Character → Default, or run `python main.py --config-dir <dir>` with a fresh config.

Have fun creating characters!
