# NEXUS STRIKE — Mods

Drop-in mod packs live here. A mod pack is a self-contained folder that can add content without touching game code (no scripts or executables are loaded).

Current mod type: **character skin packs**

```
mods/
  my_pack/
    README.md              # optional
    skins/
      MyHero/
        skin.json          # cube-part character model
        icon.png           # optional preview icon
```

Install by copying/unzipping a pack folder into `./mods/`, then press **REFRESH SKINS** in **Settings → Character**. Characters from mods appear alongside `./skins/` characters with a `Mod: <pack name>` label. If a character name exists in both places, `./skins/` wins.

Included example: `example_ember_pack/skins/Ember/` (charcoal fighter with molten orange seams).

Full format, tokens, animations, icons and instructions: see [`../MODDING.md`](../MODDING.md).
