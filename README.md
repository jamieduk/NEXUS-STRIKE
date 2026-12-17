# NEXUS STRIKE

https://github.com/jamieduk/NEXUS-STRIKE

A full-screen 3D arena shooter built with **Python + ModernGL**, designed to run well on desktop GPUs **and** the Raspberry Pi 5's onboard Broadcom V3D GPU (OpenGL 3.1 / GLSL 140).

Made by **(c) J~Net 2026**.

<img width="1680" height="1050" alt="Screenshot From 2026-12-17 12-59-12" src="https://github.com/user-attachments/assets/2dbf5b56-a036-48fe-8620-7456aea49b1d" />

<img width="1680" height="1050" alt="Screenshot From 2026-12-17 13-00-27" src="https://github.com/user-attachments/assets/4e5dc680-e5d9-4094-815b-4a8f0c95b9ec" />

## Quick start

```bash
./start.sh
```

The launcher creates `.venv/` on first run, installs `requirements.txt`, and starts the game in fullscreen. On a desktop you can also run it in a window:

```bash
./start.sh --windowed
```

Manual install if you prefer your own environment:

```bash
pip install -r requirements.txt
python main.py
```

Requirements: Python 3.10+, a working OpenGL 3.1+ driver (Mesa V3D on Raspberry Pi 5, or a dedicated/integrated desktop GPU). Voice chat additionally uses PortAudio (the `sounddevice` package is installed by `requirements.txt`).

## Features

- **Four arenas** – Neon Foundry, Canyon Relay, Orbital Deck, Grid Zero.
- **Six game modes**
  - **Free for All** – every striker for themselves; first to the elimination target wins.
  - **Deathmatch (Team Deathmatch)** – Blue versus Red, friendly fire off. Every enemy elimination scores for your team; first team to the team-kill target wins.
  - **Juggernaut** – free-for-all with a crown: one striker becomes a super-powered Juggernaut (bonus health and damage). Killing the Juggernaut awards 3 points and passes the crown to the killer; kills while you are the Juggernaut award 2 points. First to the points target wins.
  - **Capture the Flag** – two teams; steal the enemy flag while your own flag is not being carried. The number of flag captures needed to win is configurable with **Flags to Capture** in Play/Host Setup and **CTF Flags to Capture** in Settings → Gameplay (1–20, default 3).
  - **Domination** – hold zones A, B and C to accumulate points.
  - **Onslaught** – co-op wave survival against escalating AI hostiles.
- **Team auto-balance & side switching** – in Blue vs Red modes (Deathmatch, Capture the Flag, Domination) teams of players and bots are automatically rebalanced on a timer (10 seconds by default, adjustable in settings; can be toggled off). Press **Switch Side** (default `M` / `L3`, rebindable) or use the pause menu/console `switch` command to change sides; any carried flag is dropped and you respawn at your new team's base.
- **Timed or untimed matches** with selectable duration (1–15 minutes), score/elimination/capture/wave targets.
- **Four AI difficulty levels** – Easy, Normal, Hard, Insane – plus an **AI Speed** slider (default 65%) that scales bot reaction time, turn speed and fire rate so you have time to react.
- **Single-player, local split-screen co-op/rivals, and online multiplayer**
  - Local 2-player split-screen: Player 1 uses keyboard + mouse, Player 2 uses a controller. In team modes local players start as allies; in Free for All/Juggernaut they are rivals.
  - Online: host or join games with bots filling out the teams; auto-balance and side switching work online too. Hosts can use IPv4, IPv6 (dual-stack automatically when available), or a public domain name, on a fixed configurable TCP port (default **8765**). Join accepts domains, IPv4, bare IPv6 or `[IPv6]:port` as well as invite links/QR/PIN discovery.
- **Invites** – QR code, shareable invite link/code (`nexus-strike://join/NX1...`), host:port + 6-character PIN, or PIN-only LAN discovery (UDP broadcast on port 37020).
- **Text chat and voice chat** – lobby chat, in-game chat, and voice chat (open in lobby when enabled, push-to-talk in game). Text chat is always available; voice is mixed through `sounddevice`/PortAudio and fails gracefully if no audio device is present.
- **In-game command console** – hidden by default; press `` ` `` to toggle it open/closed, or rebind the console key in **Settings → Controls**. Quick commands include `connect 192.168.1.20:8765 TEST12`, `join <invite-link-or-code>`, `host`, `start`, `switch`, `chat <message>`, etc.
- **Input** – keyboard and mouse (WASD **and** arrow keys by default), Xbox / PlayStation / generic controllers (SDL gamepad mapping), and full key/mouse/controller-button remapping in **Settings → Controls**.
- **Detailed graphics with tuning** – procedural sky with sun and optional clouds/stars, dynamic sun/ambient lighting, procedural floor grid, instanced cube world/characters, emissive trims/pickups/flags/zones, additive particle effects, tracers, first-person viewmodel with bob/recoil/reload, FBO rendering with optional FXAA, split-screen viewports, minimap, killfeed, scoreboard, banners and damage feedback.
- **Automatic graphics tuning** – detects the GPU/CPU/RAM and chooses a preset (Raspberry Pi 5 / Broadcom V3D → Medium; dedicated GPU → Ultra; software renderer → Low). Can be re-run or overridden in **Settings → Graphics**, where every quality value can also be adjusted manually.
- **Settings** – Graphics (preset, auto-tune, render scale, FXAA, particles, sky detail, view distance, vsync, FPS limit, fullscreen, FPS counter, FOV, mouse/controller sensitivity), Audio (master/SFX/music/voice volumes, voice toggle), Controls (remapping + reset), Gameplay (defaults, AI Speed slider, Auto Balance toggle, Auto Balance Time slider, CTF Flags to Capture, invert Y, bots, local players, reset all), Character (discovered skin cards, previews, palette, refresh, instructions), Online (IPv4/IPv6 protocol, IPv6 address selector, host TCP port, public domain). All settings are saved automatically and restored on the next launch.
- **Character skins & drop-in mods** – characters load from `./skins/<Name>/skin.json` and from mod packs in `./mods/<Mod>/skins/<Name>/`. Pick your character in **Settings → Character**; it is used in local, split-screen and online matches. Bots automatically wear skins matching their names, online players exchange their chosen character names, and a missing or broken skin safely falls back to the built-in striker so nothing breaks. Example skins included: **Striker**, **Ghost**, **Vex**, **Nova**, **Rook** and the mod-pack character **Ember**. Full guide with JSON schema, colour tokens, animations, icons and mod-pack layout: [`MODDING.md`](MODDING.md).
- **CC0 audio** – all sound effects and both music loops are procedurally synthesized by `tools/generate_audio.py`; no external samples are used.

## Controls (defaults)

| Action | Keyboard / Mouse | Controller |
|---|---|---|
| Move | `W A S D` or Arrow keys | Left stick / D-pad |
| Look | Mouse | Right stick |
| Fire | Left mouse button | `RB` / right trigger |
| Jump | `Space` | `A` / Cross |
| Sprint | `Left Shift` | `Y` / Triangle |
| Reload | `R` | `X` / Square |
| Next weapon / Weapon 1 / Weapon 2 | `Q` / `1` / `2` | `LB` / — / — |
| Scoreboard (hold) | `Tab` | `Back` / Share |
| Text chat | `T` | `R3` |
| Push-to-talk (online) | `V` | Guide button (rebindable) |
| Pause / menu | `Esc` | `Start` / Options |
| Command console (toggle) | `` ` `` (rebindable) | — |
| Switch side (team modes) | `M` | `L3` |

Menus: mouse or keyboard (`↑↓←→` / WASD, Enter/Space, Esc) or controller (D-pad / left stick, A confirm, B back).

## Character skins & mods

NEXUS STRIKE loads character skins from the `skins/` and `mods/` folders and always falls back to the built-in striker if a skin is missing or invalid:

```
skins/
  Striker/  Ghost/  Vex/  Nova/  Rook/     # example characters (skin.json + icon.png)
mods/
  example_ember_pack/skins/Ember/          # example drop-in mod pack
```

- Open **Settings → Character** to browse discovered characters, see previews and select **Your Character**. Press **REFRESH SKINS** after adding or editing folders.
- **Default** keeps the original built-in look (no files needed). Selecting a skin applies it to your player across local, split-screen and online games.
- Bots automatically use a skin whose name matches their bot name (try **Vex**, **Nova** or **Rook**). In online games each player sends their character name; others see that skin only if they have a folder with the same name installed, otherwise they see the built-in striker.
- Add your own character by creating `skins/<Name>/skin.json` (boxes with positions, sizes, colours/tokens, emissive glow and walk animations) plus an optional `icon.png`. Mod packs go in `mods/<Mod>/skins/<Name>/` and are completely data-driven — no code is loaded from them.
- Full instructions, schema, tokens and examples: **[MODDING.md](MODDING.md)**. The shipped icons can be regenerated with `tools/generate_skin_icons.py`.

## Online play

### Host from the game

1. **Settings → Online** to configure hosting (saved automatically):
   - **Network Protocol** – **Auto (dual-stack)** binds IPv6 `::` and also accepts IPv4 when the OS supports dual-stack, falling back to IPv4 only if IPv6 is unavailable. **IPv4 only** / **IPv6 only** force one family.
   - **Advertise IPv6 Address** – **Auto (detected)** picks a usable global/ULA IPv6 address if one exists; you can cycle to a specific detected address, or select **Off (IPv4 / domain)**. Detected addresses are listed right on the screen.
   - **Host Port (TCP)** – default **8765**. This is the port the server listens on and that joins/invites use. You can also edit it directly on the Host Game Setup screen.
   - **Public Domain / Host (optional)** – e.g. `play.example.com`; when set it overrides the advertised IP in invites and the lobby. Leave blank to advertise the selected IPv6 address, or your LAN IPv4 if no IPv6 is available.
2. **Multiplayer → Host Game**, or use Host Game Setup directly. Choose mode, arena, difficulty, timed/untimed, bots, max online players, optional public domain and host port, then press **Host Game**.
3. The lobby appears with a **QR code**, **invite link**, **PIN**, advertised host/port (IPv6 is shown in `[brackets]`) and game ID. Friends can:
   - scan the QR / paste the invite link or code on the Join screen,
   - enter host/domain/IPv4/IPv6 + port + PIN, or
   - on the same LAN, enter only the PIN (UDP broadcast discovery on port 37020 finds the host automatically).
4. Chat in the lobby (and voice if enabled), then the host presses **Start Match**.

The host game flow launches `server.py` as a local subprocess automatically and shuts it down when you leave. The host client connects to it over loopback (`127.0.0.1` or `::1`).

### Join a game

**Multiplayer → Join Game** accepts:

- an invite link/code (`nexus-strike://join/NX1...` or just `NX1...`),
- host/domain/IPv4/bare IPv6, or `[IPv6]:port` / `host:port` in the Host field, plus the port and PIN,
- or just a PIN for a game on your local network.

Or use the console from anywhere (press `` ` ``):

```
join nexus-strike://join/NX1...
connect 192.168.1.20:8765 TEST12
connect mygame.example.com:8765 TEST12
connect [2001:db8::1234]:8765 TEST12
connect 2001:db8::1234 TEST12
```

You can also launch directly from the terminal:

```bash
./start.sh --join "nexus-strike://join/NX1..."
```

### Dedicated server

`server.py` can be run standalone (for an always-on server or internet-facing host):

```bash
.venv/bin/python server.py --port 8765 --listen-family auto --mode ctf --level orbital \
  --difficulty normal --bots 7 --max-players 8 --timed --duration 5 \
  --pin ABCD12 --public-host play.example.com
```

Useful flags: `--listen-family auto|ipv4|ipv6` (default `auto`; `auto` tries IPv6 dual-stack `::` then falls back to `0.0.0.0`), `--host ADDR` (explicit bind address, overrides family), `--port PORT` (default 8765), `--no-timed`, `--duration N`, `--ctf-target N` (flag captures needed in CTF, default 3), `--public-host DOMAIN|IP` (advertised in invites), `--advertise-port PORT`, `--no-discovery`, `--label "Name"`, `--idle-exit SECONDS`, `--ai-speed 0.65`, `--auto-balance-time 10`, `--no-auto-balance`. Server modes include `deathmatch` (Free for All), `team_deathmatch` (Deathmatch), `juggernaut`, `ctf`, `domination`, `onslaught`.
The server prints an invite summary and a `SERVER_READY {...}` JSON line. Players on the LAN can still join by PIN via UDP discovery; internet players should be given the invite link (with `--public-host` set) or your public IP/domain + port + PIN.

### IPv6, ports and Cloudflare DNS routing

**What port to use:** TCP **8765** by default for the game/WebSocket server (change it in **Settings → Online → Host Port** or Host Game Setup; both host and join must use the same TCP port). UDP **37020** is only for LAN PIN discovery — you do **not** need to forward it for internet play. If you host with an IPv6 address, share the address in brackets: `[2001:db8::1234]:8765`.

**Quick IPv6 LAN/internet check:** the Online settings screen shows all detected non-loopback, non-link-local IPv6 addresses and the exact invite address/port that will be advertised. Pick **Auto (dual-stack)** for local LAN plus IPv6 clients; pick **IPv6 only** to force IPv6; or **Auto** / a specific IPv6 in **Advertise IPv6 Address**. Make sure each player has IPv6 connectivity (test e.g. `curl -6 -I https://cloudflare.com`) and that the host firewall allows inbound TCP 8765 on IPv6. IPv6 has no NAT: allow the port in the router/host firewall instead of port-forwarding, and use a globally routable address (not `fe80::` link-local, which the game filters out).

**Using a domain name with Cloudflare (recommended DNS-only setup):**

1. Find the host's public IPv4 (from your router/ISP) and/or a global IPv6 address (shown in the Online settings list; e.g. begins `2...`). If the host only has a private IPv4 such as `192.168.x.x` or CGNAT `100.64.x.x`, ask your ISP for a public IP or use a VPN mesh (Tailscale) instead.
2. In the **Cloudflare dashboard → your domain → DNS → Records**, add:
   - an **A** record: name `play` (giving `play.example.com`), IPv4 content = your public IPv4, **Proxy status = DNS only (grey cloud)**; and/or
   - an **AAAA** record: name `play`, IPv6 content = your global IPv6, **Proxy status = DNS only (grey cloud)**.
3. **Keep the Cloudflare proxy OFF (grey cloud)** for the game hostname. The game speaks plain WebSocket over TCP on port 8765, not HTTP(S) through Cloudflare's edge; the orange-cloud HTTP proxy only handles supported web ports/protocols and would break the connection. DNS-only records simply point the hostname at your IP while Cloudflare still manages DNS.
4. Router/firewall:
   - **IPv4:** create a TCP port-forward from external `8765` to the host's LAN IPv4 address on TCP `8765` (give the host a DHCP reservation so the LAN IP does not change).
   - **IPv6:** allow inbound TCP `8765` to the host's IPv6 address in the router firewall (and in the host OS firewall if enabled). Do not use NAT port-forwarding for IPv6.
5. In the game: **Settings → Online**, set **Host Port = 8765**, choose **Auto (dual-stack)** (or **IPv6 only**), set **Public Domain / Host = `play.example.com`**, then **Host Game** (or start `server.py --port 8765 --public-host play.example.com`). The lobby/QR/invite link will now advertise `play.example.com:8765`.
6. Test from outside your LAN (e.g. a phone on mobile data): **Join Game** with Host `play.example.com`, Port `8765`, and the lobby PIN. You can also check reachability from a terminal with `nc -vz play.example.com 8765` (or `nc -6 -vz play.example.com 8765` for IPv6).
7. Troubleshooting: if DNS resolves but the connection times out, check the router firewall/forward, host firewall, that the game server is still running, and whether your ISP uses CGNAT (no inbound IPv4) or blocks inbound IPv6. For IPv6, confirm the AAAA record matches the current global address (prefixes can change; use a stable address or DDNS). `dig +short A play.example.com` / `dig +short AAAA play.example.com` should show your IP(s).

### Notes on networking

- Transport is WebSocket (`websockets`) with JSON snapshots at 20 Hz; the server is authoritative (movement, weapons, objectives, bots).
- Voice frames are PCM 16 kHz mono blocks (40 ms) relayed by the server to other players.
- Internet play requires inbound TCP access to the host port (IPv4 port forwarding / IPv6 firewall allow / VPN such as Tailscale). LAN play works without router configuration.
- The connection is plain `ws://` (no TLS); chat/voice are not encrypted. Use on trusted networks or a VPN/private route; voice chat is optional and can be toggled off.

## Graphics tuning & Raspberry Pi 5

At startup the game inspects `GL_RENDERER` / `GL_VENDOR` and system CPU/RAM, then selects:

| Preset | Render scale | FXAA | Particles | Sky detail | View distance |
|---|---|---|---|---|---|
| Low | 60% | off | 40% | Off | 55 m |
| Medium | 80% | off | 80% | Low (clear sky + sun) | 75 m |
| High | 100% | on | 125% | Full (clouds) | 100 m |
| Ultra | 100% | on | 180% | Ultra (clouds + stars) | 140 m |

- **Raspberry Pi 5 / Broadcom V3D with ≤4 GB RAM → Medium by default.** The heavy cloud shader is only enabled at **Full/Ultra** sky detail, keeping the Medium default at roughly 60 FPS at 1280×720 / 80% internal render scale on a Pi 5.
- **Dedicated GPU (NVIDIA/AMD desktop) → Ultra**; integrated GPUs → High/Medium; software renderers → Low.
- You can change the preset, auto-tune for the current machine, or edit every value individually in **Settings → Graphics**. Editing a quality value switches the preset to **Custom**.
- For maximum speed on any system: lower **Render Scale** first, then **Sky Detail** to Low, **View Distance**, **Particles** and keep **FXAA** off. Turn FXAA on for extra edge smoothing on more powerful GPUs.
- **Fullscreen** and **VSync** changes are saved and take effect on the next launch. **FPS Limit** takes effect immediately.
- The renderer targets OpenGL 3.1 with GLSL 140 and uses instanced rendering, preallocated CPU-side instance writers, a scaled FBO and cached UI texture uploads (HUD redraws at ~10 Hz plus immediate event updates) to stay fast on the Pi's onboard GPU as well as dedicated GPUs.

## Audio

`assets/audio/` contains 26 WAV files generated by `tools/generate_audio.py` (sound effects, menu and battle music loops) plus a `LICENSE.txt` dedicating them to the public domain under **CC0 1.0**. Regenerate them any time:

```bash
.venv/bin/python tools/generate_audio.py
```

## Project layout

```
main.py                 Entry point / CLI
start.sh                  Launcher (creates .venv, installs deps, runs)
server.py               Dedicated/embedded multiplayer server
nexus/
  config.py             Settings, presets, bindings, hardware auto-tune
  game.py               Window/GL bootstrap, loop, actions, settings wiring
  renderer.py           ModernGL 3.1 renderer, shaders, effects, UI overlay
  world.py              Arenas, collision, raycasting
  session.py            Authoritative simulation (modes, weapons, pickups, bots hooks)
  entities.py           Player, weapons, flags, control points, pickups
  ai.py                 Bot perception, navigation, aiming and objective logic
  input.py              Keyboard/mouse/controller input + remapping tokens
  skins.py              Character skin/mod loader, validation and colour tokens
  audio.py              Sound/music playback
  voice.py              Optional sounddevice voice chat
  netcode.py            Invite tokens, LAN PIN discovery, WebSocket client
  online.py             Host/join/lobby/chat/voice/console mixin
  match.py              Local match lifecycle + events to effects
  ui.py/ui_core.py/ui_menus.py/ui_settings.py, hud.py   Pygame UI overlay with cached uploads
tools/generate_audio.py Procedural CC0 audio generator
tools/generate_skin_icons.py  Renders preview icons for example skins
skins/                  Example character skins (+ README)
mods/                   Example mod pack and mod instructions
MODDING.md              Guide: making character skins and drop-in mods
assets/audio/           Generated WAVs + CC0 licence
tests/test_core.py      Headless unit tests
```

## Tests and benchmarking

```bash
# Headless logic tests
SDL_VIDEODRIVER=dummy .venv/bin/python -m unittest tests.test_core -v

# Render N frames headlessly and print timing
SDL_VIDEODRIVER=x11 .venv/bin/python main.py --windowed --hidden --smoke-test 120

# Capture a screenshot of any screen (menus, settings, gameplay...)
SDL_VIDEODRIVER=x11 .venv/bin/python main.py --windowed --hidden --test-screen gameplay \
  --sim-frames 180 --smoke-test 30 --screenshot /tmp/nexus.png
```

Config/settings are stored in `~/.config/nexus-strike/config.json` (override with `--config-dir DIR` or `NEXUS_STRIKE_HOME`).

## Credits

- Game, code, design and procedural audio: **J~Net** — Made by **(c) J~Net 2026**.
- Built with Python, ModernGL, Pygame 2 (SDL2), NumPy, websockets, qrcode, Pillow and optional sounddevice/PortAudio.
- All audio is original CC0 1.0 synthesized content generated by `tools/generate_audio.py`.
