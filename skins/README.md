# NEXUS STRIKE — Character Skins

Drop a folder here for each character skin:

```
skins/
  MyHero/
    skin.json      # required: cube-part character model
    icon.png       # optional: Settings preview icon
```

The folder name is the character's name (matched case-insensitively). Pick your character in **Settings → Character** and press **REFRESH SKINS** after adding files.

Included examples:

- `Striker` — built-in striker written as a skin (uses `@team` colour tokens; great template)
- `Ghost` — white hooded stealth specialist
- `Vex`, `Nova`, `Rook` — examples that bots with those names wear automatically
- See `../mods/example_ember_pack/skins/Ember` for an example mod-pack skin

If a skin is missing or invalid, the game falls back to the built-in striker — nothing breaks.

Full instructions, `skin.json` reference, colour tokens, animations, icons and mod-pack guide: see [`../MODDING.md`](../MODDING.md). One-line version: `{"parts":[{"pos":[0,1,0],"size":[0.5,2,0.3],"color":"@team"}]}`.
