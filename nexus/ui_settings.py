"""Lobby and settings screens (mixin for MenuUI)."""
from __future__ import annotations

import time

import pygame

from .config import (ACTION_LABELS, DIFFICULTIES, LEVELS, MODES, token_label)
from .netcode import (format_hostport, get_ipv6_addresses, get_lan_ip,
                      ipv6_select_label, resolve_advertise_host)
from .skins import get_skin, list_skins, refresh_skins
from .ui_core import COL, UI_H, UI_W, _rgba

TEAM_UI = {0: COL["blue"], 1: COL["red"]}


class SettingsMixin:
    # ---------------------------------------------------------------- lobby
    def _draw_lobby(self, surf, app):
        self.header(surf, "GAME LOBBY", "Waiting for host" if not app.is_host else "You are the host")
        left = pygame.Rect(40, 104, 800, 566)
        right = pygame.Rect(862, 104, 378, 566)
        self.panel(surf, left, accent=COL["accent"])
        self.panel(surf, right, accent=COL["accent2"])
        lx, lw = left.x + 24, left.w - 48
        ly = left.y + 22
        if getattr(app, "invite_link", ""):
            self.text(surf, "INVITE PLAYERS", (lx, ly), 12, COL["accent"], True)
            self.text(surf, "PIN CODE", (lx, ly + 36), 11, COL["muted"], True)
            self.text(surf, app.invite_pin or "------", (lx, ly + 52), 34, COL["accent3"], True, mono=True)
            self.text(surf, "INVITE LINK", (lx + 250, ly + 30), 11, COL["muted"], True)
            link = app.invite_link
            link_x = lx + 250
            link_w = (left.right - 24 - 118 - 14) - link_x
            link_font_size = 13
            # wrap the full link across up to three lines so it stays readable
            parts = []
            rest = link
            while rest and len(parts) < 3:
                cut = len(rest)
                while cut > 4 and self.size_text(rest[:cut], link_font_size, mono=True)[0] > link_w:
                    cut -= 1
                parts.append(rest[:cut])
                rest = rest[cut:]
            for j, part in enumerate(parts):
                self.text(surf, part, (link_x, ly + 46 + j * 15), link_font_size, COL["text"], False, mono=True)
            host_line = f"{format_hostport(getattr(app, 'invite_host', ''), getattr(app, 'invite_port', 0))}  ·  Game {getattr(app, 'invite_game_id', '')}"
            self.text(surf, host_line, (link_x, ly + 88), 12, COL["dim"], False, mono=True)
            self.button(surf, "lobby_copy", (link_x, ly + 104, 106, 26), "COPY LINK", ("copy_invite",), small=True)
            if time.time() < getattr(app, "copy_notice_until", 0.0):
                self.text(surf, "Copied to clipboard!", (link_x + 116, ly + 110), 12, COL["good"], True)
            self._draw_qr(surf, app.invite_link, left.right - 24 - 118, ly, 118)
            ly += 138
        else:
            self.text(surf, getattr(app, "net_message", "Connecting..."), (lx, ly), 18, COL["accent3"], True)
            self.para(surf, "The lobby will appear as soon as the connection completes.", lx, ly + 30, lw, 14, COL["muted"])
            ly += 80
        rc = getattr(app, "remote_config", {}) or {}
        mode = next((m for m in MODES if m["id"] == rc.get("mode", app.settings.get("mode"))), MODES[0])
        level = next((l for l in LEVELS if l["id"] == rc.get("level", app.settings.get("level"))), LEVELS[0])
        diff = DIFFICULTIES.get(rc.get("difficulty", "normal"), DIFFICULTIES["normal"])
        self.panel(surf, (lx, ly, lw, 52), fill=(8, 14, 27), alpha=235, radius=10)
        self.text(surf, mode["name"], (lx + 16, ly + 15), 16, COL["accent"], True)
        self.text(surf, f"{level['name']}  ·  {diff['label']}  ·  {'Timed' if rc.get('timed', True) else 'Untimed'}  ·  {rc.get('bots', 7)} bots",
                  (lx + 218, ly + 17), 13, COL["muted"])
        ly += 68
        self.text(surf, "STRIKERS IN LOBBY", (lx, ly), 12, COL["accent"], True)
        ly += 24
        remote = getattr(app, "remote", None)
        players = [p for p in remote.players.values() if not p.is_bot] if remote is not None else []
        host_id = getattr(app, "host_pid", None)
        col_w = lw // 2
        for i, p in enumerate(players[:8]):
            cx = lx + (i % 2) * col_w
            cy = ly + (i // 2) * 29
            tcol = TEAM_UI.get(p.team, COL["accent3"])
            pygame.draw.circle(surf, _rgba(tcol, 255), (cx + 8, cy + 11), 5)
            name = p.name + ("  (YOU)" if p.is_local else "")
            self.text(surf, name, (cx + 22, cy + 2), 15, COL["text"], True)
            if p.voice:
                self.text(surf, "◉", (cx + 22 + self.size_text(name, 15, True)[0] + 8, cy + 2), 13, COL["good"], True)
            tag = "HOST" if p.pid == host_id else ("BLUE" if p.team == 0 else "RED")
            self.chip(surf, (cx + col_w - 86, cy + 2, 64, 20), tag, tcol, size=10)
        ly += max(2, (len(players) + 1) // 2) * 29 + 6
        # chat
        self.text(surf, "CHAT", (lx, ly), 12, COL["accent"], True)
        ly += 22
        log_rect = pygame.Rect(lx, ly, lw, left.bottom - ly - 58)
        pygame.draw.rect(surf, _rgba((7, 12, 24), 235), log_rect, border_radius=10)
        pygame.draw.rect(surf, _rgba(COL["border"], 180), log_rect, width=1, border_radius=10)
        ty = log_rect.y + 10
        for m in getattr(app, "chat_log", [])[-8:]:
            name = m.get("name", "?")
            prefix = f"{name}: "
            pw = self.size_text(prefix, 13, True)[0]
            avail = log_rect.w - 24 - pw
            line = m.get("text", "")
            while self.size_text(line, 13)[0] > avail and len(line) > 4:
                line = line[:-4] + "…"
            ncol = COL["accent"] if m.get("pid") == "system" else (TEAM_UI.get(m.get("team"), COL["accent"]))
            self.text(surf, prefix, (log_rect.x + 12, ty), 13, ncol, True)
            self.text(surf, line, (log_rect.x + 12 + pw, ty), 13, COL["text"])
            ty += 22
        fy = left.bottom - 46
        self.field_widget(surf, "chat_lobby", (lx, fy, lw - 122, 38), "Type a message...",
                          max_len=200, focusable=False, size=15)
        self.button(surf, "lobby_send", (lx + lw - 112, fy, 112, 38), "SEND", ("send_chat", "lobby"), small=True)
        # right panel
        rx, rw = right.x + 24, right.w - 48
        ry = right.y + 24
        self.text(surf, "MATCH CONTROL", (rx, ry), 12, COL["accent2"], True)
        if app.is_host:
            self.text(surf, "You own this lobby", (rx, ry + 22), 20, COL["text"], True)
            self.para(surf, "Start when everyone has joined. Bots fill teams automatically from your host settings and difficulty.",
                      rx, ry + 54, rw, 13, COL["muted"])
            self.button(surf, "lobby_start", (rx, ry + 142, rw, 58), "START MATCH", ("start_match",), accent=COL["accent2"])
        else:
            self.text(surf, "Ready when you are", (rx, ry + 22), 20, COL["text"], True)
            self.para(surf, "Waiting for the host to start the match. You can chat and manage voice while you wait.",
                      rx, ry + 54, rw, 13, COL["muted"])
            self.panel(surf, (rx, ry + 142, rw, 58), fill=(14, 24, 42), alpha=235, radius=10)
            self.text(surf, "WAITING FOR HOST", (rx + rw // 2, ry + 161), 15, COL["muted"], True, align="center")
        vy = ry + 224
        self.text(surf, "VOICE CHAT", (rx, vy), 12, COL["accent"], True)
        self.toggle_row(surf, rx, vy + 20, rw, "lobby_voice", "Voice Chat", bool(app.settings.get("voice_enabled", True)),
                        ("toggle", "voice_enabled"))
        voice_ok = getattr(app, "voice_available", False)
        v_active = getattr(app, "voice_active", False)
        if not app.settings.get("voice_enabled", True):
            status = "Voice disabled"
        else:
            status = "Mic transmitting" if (voice_ok and v_active) else ("Voice ready" if voice_ok else "Voice unavailable")
        self.text(surf, status, (rx, vy + 68), 13, COL["good"] if (voice_ok and v_active) else COL["muted"])
        if getattr(app, "voice_error", "") and not voice_ok:
            self.para(surf, app.voice_error, rx, vy + 88, rw, 12, COL["bad"])
        self.para(surf, "Text chat works for everyone. Voice uses the default microphone and speakers. In game hold the Voice key (V) for push-to-talk.",
                  rx, vy + 116, rw, 12, COL["dim"])
        self.button(surf, "lobby_leave", (rx, right.bottom - 96, rw, 44), "LEAVE", ("leave_online",), danger=True, small=True)
        if getattr(app, "net_error", ""):
            self.para(surf, app.net_error, rx, right.bottom - 48, rw, 12, COL["bad"])
        self.footer_hint(surf, "Host: START MATCH launches the battle   ·   Click chat field and type   ·   ESC  Leave")

    # ------------------------------------------------------------- settings
    def _draw_settings(self, surf, app):
        tab = int(getattr(app, "settings_tab", 0))
        if tab not in (0, 1, 2, 3, 4, 5):
            tab = 0
        self.header(surf, "SETTINGS", "Graphics · Audio · Controls · Gameplay · Character · Online")
        self.tab_bar(surf, 48, 101, UI_W - 96,
                    ["GRAPHICS", "AUDIO", "CONTROLS", "GAMEPLAY", "CHARACTER", "ONLINE"], tab)
        panel = pygame.Rect(48, 156, UI_W - 96, 510)
        self.panel(surf, panel, alpha=228, accent=COL["accent"])
        x, w = panel.x + 28, panel.w - 56
        y = panel.y + 22
        if tab == 0:
            self._settings_graphics(surf, app, x, y, w, panel)
        elif tab == 1:
            self._settings_audio(surf, app, x, y, w)
        elif tab == 2:
            self._settings_controls(surf, app, x, y, w)
        elif tab == 3:
            self._settings_gameplay(surf, app, x, y, w)
        elif tab == 4:
            self._draw_settings_character(surf, app, x, y, w)
        else:
            self._settings_online(surf, app, x, y, w)
        self.button(surf, "settings_back", (48, 676, 200, 38), "BACK", ("back",), small=True)
        self.footer_hint(surf, "", "↑↓  Navigate   ←→  Change   ENTER  Select   ESC  Back")

    def _settings_graphics(self, surf, app, x, y, w, panel=None):
        s = app.settings
        col_w = (w - 40) // 2
        lx = x
        self.text(surf, "QUALITY PRESET", (lx, y), 12, COL["accent"], True)
        preset_label = str(s.get("graphics_preset", "auto")).capitalize()
        self.choice_row(surf, lx, y + 22, col_w, "gfx_preset", "Graphics Quality", preset_label, "graphics_preset")
        self.button(surf, "gfx_autotune", (lx, y + 68, col_w, 38), "AUTO-TUNE FOR THIS MACHINE", ("auto_tune",),
                    accent=COL["accent3"], small=True)
        self.text(surf, getattr(app, "auto_reason", "Hardware auto-tune ready"), (lx, y + 114), 12, COL["muted"])
        self.text(surf, f"GPU: {getattr(app, 'gpu_renderer', 'unknown')}", (lx, y + 134), 12, COL["dim"])
        self.text(surf, f"Vendor: {getattr(app, 'gpu_vendor', 'unknown')}  ·  OpenGL {getattr(app, 'gl_version', '?')}",
                  (lx, y + 152), 12, COL["dim"])
        yy = y + 184
        scale = float(s.get("render_scale", 0.8))
        self.slider_row(surf, lx, yy, col_w, "gfx_scale", "Render Scale", f"{int(round(scale * 100))}%",
                        (scale - 0.4) / 0.6, "render_scale", scale, 0.4, 1.0, 0.05)
        yy += 42
        self.toggle_row(surf, lx, yy, col_w, "gfx_fxaa", "FXAA Antialiasing", bool(s.get("fxaa")), ("toggle", "fxaa"))
        yy += 42
        parts = float(s.get("particles", 0.8))
        self.slider_row(surf, lx, yy, col_w, "gfx_particles", "Particles", f"{int(round(parts * 100))}%",
                        (parts - 0.2) / 1.6, "particles", parts, 0.2, 1.8, 0.1)
        yy += 42
        sky = int(s.get("sky_detail", 1))
        self.choice_row(surf, lx, yy, col_w, "gfx_sky", "Sky Detail", ("Off", "Low", "Full", "Ultra")[max(0, min(3, sky))],
                        "sky_detail")
        yy += 42
        vd = float(s.get("view_distance", 75.0))
        self.slider_row(surf, lx, yy, col_w, "gfx_view", "View Distance", f"{int(vd)} m",
                        (vd - 45.0) / 95.0, "view_distance", vd, 45.0, 140.0, 5.0)
        rx = x + col_w + 40
        self.text(surf, "DISPLAY & FEEL", (rx, y), 12, COL["accent"], True)
        yy = y + 22
        self.toggle_row(surf, rx, yy, col_w, "gfx_vsync", "VSync", bool(s.get("vsync")), ("toggle", "vsync"))
        yy += 42
        fps = int(s.get("fps_limit", 60))
        self.choice_row(surf, rx, yy, col_w, "gfx_fps", "FPS Limit", "Unlimited" if fps == 0 else f"{fps} FPS", "fps_limit")
        yy += 42
        self.toggle_row(surf, rx, yy, col_w, "gfx_fullscreen", "Fullscreen", bool(s.get("fullscreen")), ("toggle", "fullscreen"))
        yy += 42
        self.toggle_row(surf, rx, yy, col_w, "gfx_showfps", "Show FPS Counter", bool(s.get("show_fps")), ("toggle", "show_fps"))
        yy += 42
        fov = float(s.get("fov", 82.0))
        self.slider_row(surf, rx, yy, col_w, "gfx_fov", "Field of View", f"{int(round(fov))}°",
                        (fov - 65.0) / 45.0, "fov", fov, 65.0, 110.0, 1.0)
        yy += 42
        sens = float(s.get("sensitivity", 1.0))
        self.slider_row(surf, rx, yy, col_w, "gfx_sens", "Mouse Sensitivity", f"{sens:.1f}",
                        (sens - 0.2) / 2.8, "sensitivity", sens, 0.2, 3.0, 0.1)
        yy += 42
        csens = float(s.get("controller_sensitivity", 1.0))
        self.slider_row(surf, rx, yy, col_w, "gfx_csens", "Controller Sensitivity", f"{csens:.1f}",
                        (csens - 0.2) / 2.8, "controller_sensitivity", csens, 0.2, 3.0, 0.1)
        yy += 44
        self.text(surf, "Editing a quality value switches the preset to Custom.  Fullscreen / VSync apply on next launch.",
                  (lx, panel.bottom - 36 if panel else 628), 12, COL["dim"])
        if getattr(app, "fps", 0) > 0:
            r = app.renderer
            self.text(surf, f"Live: {app.fps:.0f} FPS  ·  internal {r.fw}x{r.fh}  ·  output {app.window_size[0]}x{app.window_size[1]}",
                      (rx, panel.bottom - 36 if panel else 628), 12, COL["muted"])

    def _settings_audio(self, surf, app, x, y, w):
        s = app.settings
        col_w = (w - 40) // 2
        self.text(surf, "MIXER", (x, y), 12, COL["accent"], True)
        yy = y + 24
        for key, label in (("master_volume", "Master Volume"), ("sfx_volume", "Sound Effects"),
                           ("music_volume", "Music"), ("voice_volume", "Voice Chat Volume")):
            val = float(s.get(key, 0.8))
            self.slider_row(surf, x, yy, col_w, f"aud_{key}", label, f"{int(round(val * 100))}%",
                            val, key, val, 0.0, 1.0, 0.05)
            yy += 44
        yy += 8
        self.toggle_row(surf, x, yy, col_w, "aud_voice", "Voice Chat Enabled", bool(s.get("voice_enabled")),
                        ("toggle", "voice_enabled"))
        yy += 54
        self.text(surf, "VOICE STATUS", (x, yy), 12, COL["accent2"], True)
        avail = getattr(app, "voice_available", False)
        self.text(surf, "Available — microphone and speakers detected" if avail else "Unavailable on this system",
                  (x, yy + 20), 14, COL["good"] if avail else COL["bad"], True)
        if getattr(app, "voice_error", ""):
            self.para(surf, app.voice_error, x, yy + 44, col_w, 12, COL["muted"])
        rx = x + col_w + 40
        self.text(surf, "AUDIO ENGINE", (rx, y), 12, COL["accent"], True)
        self.para(surf, "All sound effects and music loops are procedurally synthesized CC0 audio generated locally by tools/generate_audio.py. No external samples are required. Text chat is always available; voice chat uses sounddevice / PortAudio when installed.",
                  rx, y + 24, col_w, 14, COL["muted"])
        audio = getattr(app, "audio", None)
        self.text(surf, f"{len(audio.sounds) if audio else 0} effects loaded  ·  {len(audio.music) if audio else 0} music loops",
                  (rx, y + 130), 14, COL["text"], True)
        self.text(surf, "PUSH-TO-TALK", (rx, y + 176), 12, COL["accent3"], True)
        self.para(surf, "In game hold the bound Voice key (default V) to transmit. In the lobby voice transmits while enabled. Incoming voice is mixed through your default output device.",
                  rx, y + 196, col_w, 14, COL["muted"])
        self.button(surf, "aud_test", (rx, y + 286, 240, 40), "PLAY TEST SOUND", ("test_sound",), small=True)
        self.text(surf, "Tip: use Lower Master/Music volume if you stream or use voice chat.", (rx, y + 346), 12, COL["dim"])

    def _settings_controls(self, surf, app, x, y, w):
        s = app.settings
        bindings = s.get("bindings", {})
        self.text(surf, "KEYBOARD / MOUSE / CONTROLLER BINDINGS", (x, y), 12, COL["accent"], True)
        self.text(surf, "Click a row then press any key, mouse button or controller button. ESC cancels capture.",
                  (x, y + 20), 12, COL["dim"])
        col_w = (w - 32) // 2
        row_h = 31
        start_y = y + 46
        half = (len(ACTION_LABELS) + 1) // 2
        for i, (action, label) in enumerate(ACTION_LABELS):
            c = 0 if i < half else 1
            r = i if c == 0 else i - half
            rx = x + c * (col_w + 32)
            ry = start_y + r * row_h
            wid = f"bindrow_{action}"
            bind = bindings.get(action, {"kb": [], "pad": None})
            rect = pygame.Rect(rx, ry, col_w, row_h - 4)
            focus = wid in (self.focus_id, self.hover_id)
            if focus:
                pygame.draw.rect(surf, (20, 38, 58, 160), rect, border_radius=8)
                pygame.draw.rect(surf, _rgba(COL["border"], 190), rect, width=1, border_radius=8)
            self.text(surf, label, (rect.x + 10, rect.y + 4), 13, COL["text"], True)
            kb = (bind.get("kb") or [None])[0]
            pad = bind.get("pad")
            chip_w = 136
            self.chip(surf, (rect.right - chip_w * 2 - 8, rect.y + 3, chip_w, 21),
                      token_label(kb) if kb else "—", COL["accent"], size=10)
            self.chip(surf, (rect.right - chip_w - 4, rect.y + 3, chip_w, 21),
                      token_label(pad) if pad else "—", COL["accent2"], size=10)
            self._widget(wid, rect, "btn", confirm=("rebind", action), focusable=True)
        by = start_y + half * row_h + 8
        self.button(surf, "ctrl_reset", (x, by, 220, 36), "RESET CONTROLS", ("reset_controls",), small=True, danger=True)
        self.text(surf, f"Controllers detected: {app.input.controller_count()}  ·  Left stick moves, right stick aims, triggers fire",
                  (x + 240, by + 10), 12, COL["muted"])

    def _settings_gameplay(self, surf, app, x, y, w):
        s = app.settings
        col_w = (w - 40) // 2
        self.text(surf, "PROFILE & MATCH DEFAULTS", (x, y), 12, COL["accent"], True)
        yy = y + 22
        self.field_widget(surf, "player_name", (x, yy + 22, col_w, 40), "Striker", max_len=18,
                          label="CALLSIGN", size=16)
        yy += 76
        mode = next((m for m in MODES if m["id"] == s.get("mode")), MODES[0])
        level = next((l for l in LEVELS if l["id"] == s.get("level")), LEVELS[0])
        diff = DIFFICULTIES.get(s.get("difficulty", "normal"), DIFFICULTIES["normal"])
        self.choice_row(surf, x, yy, col_w, "gp_mode", "Default Mode", mode["name"], "mode")
        yy += 42
        self.choice_row(surf, x, yy, col_w, "gp_level", "Default Arena", level["name"], "level")
        yy += 42
        self.choice_row(surf, x, yy, col_w, "gp_diff", "Default Difficulty", diff["label"], "difficulty")
        yy += 42
        ais = float(s.get("ai_speed", 0.65))
        self.slider_row(surf, x, yy, col_w, "gp_aispeed", "AI Speed", f"{int(round(ais * 100))}%",
                        (ais - 0.25) / 1.25, "ai_speed", ais, 0.25, 1.5, 0.05)
        yy += 44
        self.toggle_row(surf, x, yy, col_w, "gp_timed", "Timed Matches by Default", bool(s.get("timed")), ("toggle", "timed"))
        yy += 44
        self.choice_row(surf, x, yy, col_w, "gp_duration", "Default Time Limit",
                        f"{int(s.get('duration', 5))} min", "duration")
        yy += 46
        self.para(surf, "AI Speed scales bot reaction time, turn speed and fire rate. Lower gives you more time to react; higher makes bots more aggressive. Applies to local matches immediately and is saved automatically.",
                  x, yy, col_w, 12, COL["dim"])
        self.button(surf, "gp_reset", (x, 610, 240, 38), "RESET ALL SETTINGS", ("reset_settings",), danger=True, small=True)
        self.text(surf, "Restores graphics, audio, controls and gameplay to defaults.", (x + 254, 620), 12, COL["dim"])
        rx = x + col_w + 40
        self.text(surf, "TEAMS & CONTROL FEEL", (rx, y), 12, COL["accent"], True)
        yy = y + 22
        self.toggle_row(surf, rx, yy, col_w, "gp_autobal", "Auto Balance Teams", bool(s.get("auto_balance", True)),
                        ("toggle", "auto_balance"))
        yy += 42
        abt = int(s.get("auto_balance_time", 10))
        self.slider_row(surf, rx, yy, col_w, "gp_abtime", "Auto Balance Time", f"{abt} s",
                        (abt - 3) / 57.0, "auto_balance_time", abt, 3, 60, 1)
        yy += 42
        self.toggle_row(surf, rx, yy, col_w, "gp_invert", "Invert Y Axis", bool(s.get("invert_y")), ("toggle", "invert_y"))
        yy += 42
        self.choice_row(surf, rx, yy, col_w, "gp_bots", "Default Bots", str(int(s.get("bots", 7))), "bots")
        yy += 42
        self.choice_row(surf, rx, yy, col_w, "gp_local", "Default Local Players",
                        "1" if int(s.get("local_players", 1)) == 1 else "2  (split-screen)", "local_players")
        yy += 42
        self.choice_row(surf, rx, yy, col_w, "gp_maxp", "Default Max Online Players",
                        str(int(s.get("max_players", 8))), "max_players")
        yy += 42
        self.choice_row(surf, rx, yy, col_w, "gp_ctf_target", "CTF Flags to Capture",
                        str(int(s.get("ctf_target", 3))), "ctf_target", accent=COL["accent3"])
        yy += 44
        self.para(surf, "Auto balance rebalances players and bots in Blue vs Red modes (Deathmatch, Capture the Flag, Domination) every set interval. Switch sides in-game with the Switch Side binding (default M / L3). Applies to local matches immediately. Local split-screen needs a controller for Player 2.",
                  rx, yy, col_w, 12, COL["muted"])

    # ------------------------------------------------------------ online
    def _settings_online(self, surf, app, x, y, w):
        s = app.settings
        col_w = (w - 40) // 2
        family_labels = {
            "auto": "Auto (dual-stack)",
            "ipv4": "IPv4 only",
            "ipv6": "IPv6 only",
        }
        family = str(s.get("online_family", "auto") or "auto")
        if family not in family_labels:
            family = "auto"
        self.text(surf, "NETWORK PROTOCOL & IPV6", (x, y), 12, COL["accent"], True)
        yy = y + 22
        self.choice_row(surf, x, yy, col_w, "on_family", "Network Protocol",
                        family_labels[family], "online_family")
        yy += 46
        ipv6_sel = str(s.get("online_ipv6", "auto") or "auto")
        self.choice_row(surf, x, yy, col_w, "on_ipv6", "Advertise IPv6 Address",
                        ipv6_select_label(ipv6_sel), "online_ipv6", value_size=11)
        yy += 48
        addresses = get_ipv6_addresses()
        self.text(surf, "DETECTED IPV6 ADDRESSES", (x, yy), 11, COL["accent2"], True)
        yy += 18
        if addresses:
            active_v6 = ipv6_sel if ipv6_sel.lower() not in ("auto", "off", "") else (
                addresses[0] if ipv6_sel.lower() in ("auto", "") else "")
            for addr in addresses[:4]:
                chosen = (addr == active_v6)
                self.text(surf, ("● " if chosen else "○ ") + addr, (x + 4, yy), 11,
                          COL["good"] if chosen else COL["muted"], chosen, mono=True)
                yy += 16
            if len(addresses) > 4:
                self.text(surf, f"+{len(addresses) - 4} more address(es) detected", (x + 4, yy), 10, COL["dim"])
                yy += 16
        else:
            self.text(surf, "No usable global/ULA IPv6 address detected on this machine.", (x + 4, yy), 11, COL["dim"])
            yy += 18
        port = int(s.get("online_host_port", 8765))
        adv = resolve_advertise_host(s)
        self.panel(surf, (x, yy + 8, col_w, 72), fill=(8, 14, 27), alpha=235, radius=10)
        self.text(surf, "INVITE ADDRESS / KNOW THE PORT", (x + 14, yy + 18), 11, COL["accent"], True)
        self.text(surf, format_hostport(adv or get_lan_ip(), port), (x + 14, yy + 37), 19,
                  COL["accent3"], True, mono=True)
        self.text(surf, f"Host listens on TCP {port}  ·  LAN PIN discovery uses UDP 37020",
                  (x + 14, yy + 60), 11, COL["muted"])
        yy += 92
        self.para(surf, "Players join with Host / IP / Domain + this Port + the lobby PIN, or paste the invite link/QR. LAN players can type just the PIN. IPv6 addresses are stored and shown in [brackets].",
                  x, yy, col_w, 12, COL["muted"])
        rx = x + col_w + 40
        yy = y + 22
        self.text(surf, "PORT, DOMAIN & CLOUDFLARE", (rx, y), 12, COL["accent"], True)
        self.field_widget(surf, "online_port", (rx, yy + 22, 220, 40), "8765", max_len=5,
                          label="HOST PORT (TCP)", size=16, mono=True)
        self.field_widget(surf, "public_host", (rx, yy + 96, col_w, 40),
                          "play.example.com or blank = auto", max_len=80,
                          label="PUBLIC DOMAIN / HOST (OPTIONAL)", size=15)
        yy += 156
        self.para(surf, "Domain: create a DNS-only (grey cloud) A and/or AAAA record for your game hostname, point it at this machine's public IPv4/IPv6, forward TCP " + str(port) + " (and choose this protocol above) to the host. Then enter the domain here and press Host Game; invites will advertise the domain instead of an IP.",
                  rx, yy, col_w, 12, COL["muted"])
        yy += 80
        self.para(surf, "Cloudflare: keep the orange proxy OFF for the game hostname — the game uses plain WebSocket TCP on port " + str(port) + ", which Cloudflare's HTTP proxy does not carry. Enable the grey-cloud DNS record only. UDP 37020 is LAN-only. For ISPs blocking inbound ports, use a VPN mesh such as Tailscale.",
                  rx, yy, col_w, 12, COL["dim"])
        self.text(surf, "Local LAN IPv4: " + get_lan_ip(), (rx, 606), 11, COL["dim"], mono=True)

    # ------------------------------------------------------- character skins
    def _char_icon(self, path, size):
        if path is None:
            return None
        try:
            cache = getattr(self, "_char_icon_cache", None)
            if cache is None:
                cache = {}
                self._char_icon_cache = cache
            st = path.stat()
            key = (str(path), st.st_mtime_ns, int(size))
            if key in cache:
                return cache[key]
            img = pygame.image.load(str(path))
            try:
                img = img.convert_alpha()
            except Exception:
                pass
            img = pygame.transform.smoothscale(img, (int(size), int(size)))
            if len(cache) > 80:
                for k in list(cache.keys())[:20]:
                    cache.pop(k, None)
            cache[key] = img
            return img
        except Exception:
            return None

    def _draw_swatches(self, surf, x, y, colors, size=13, gap=4, cols=6):
        if not colors:
            return 0
        for i, c in enumerate(colors[:cols]):
            r = pygame.Rect(x + i * (size + gap), y, size, size)
            pygame.draw.rect(surf, _rgba(c, 255), r, border_radius=3)
            pygame.draw.rect(surf, (8, 12, 22), r, width=1, border_radius=3)
        return len(colors[:cols]) * (size + gap) - gap

    def _draw_skin_placeholder(self, surf, rect, skin):
        rect = pygame.Rect(rect)
        pygame.draw.rect(surf, (8, 13, 24), rect, border_radius=8)
        pygame.draw.rect(surf, _rgba(COL["border"], 190), rect, width=1, border_radius=8)
        pal = skin.palette(4) or [(84, 96, 118)]
        if len(pal) == 1:
            pygame.draw.rect(surf, _rgba(pal[0], 255), rect.inflate(-12, -12), border_radius=5)
            return
        inner = rect.inflate(-10, -10)
        gap = 3
        cw = (inner.w - gap) // 2
        ch = (inner.h - gap) // 2
        for i in range(4):
            c = pal[i % len(pal)]
            rx = inner.x + (i % 2) * (cw + gap)
            ry = inner.y + (i // 2) * (ch + gap)
            pygame.draw.rect(surf, _rgba(c, 255), (rx, ry, cw, ch), border_radius=3)

    def _draw_builtin_icon(self, surf, rect, large=False):
        rect = pygame.Rect(rect)
        pygame.draw.rect(surf, (8, 13, 24), rect, border_radius=8)
        pygame.draw.rect(surf, _rgba(COL["accent"], 130), rect, width=1, border_radius=8)
        w, h = rect.w, rect.h
        s = w / 46.0
        cx = rect.centerx
        # head / torso / legs / visor / accent stripe
        suit = (28, 34, 48)
        dark = (15, 19, 29)
        plate = (42, 56, 78)
        def rr(col, rx, ry, rw, rh):
            pygame.draw.rect(surf, col, (rect.x + rx * s, rect.y + ry * s, rw * s, rh * s), border_radius=max(1, int(2 * s)))
        rr(dark, 16, 32, 6, 11)
        rr(dark, 24, 32, 6, 11)
        rr(suit, 13, 15, 20, 18)
        rr(plate, 16, 17, 14, 8)
        rr(COL["accent"], 17, 20, 12, 2.2)
        rr(dark, 16, 4, 14, 11)
        rr(COL["accent"], 18, 8, 10, 3)
        rr(plate, 16, 15, 14, 2.5)
    def _draw_settings_character(self, surf, app, x, y, w):
        refresh_skins()
        skins = list_skins()
        s = app.settings
        names = [sk.name for sk in skins]
        cur = str(s.get("character", "Default") or "Default")
        if cur != "Default" and cur not in names:
            cur = "Default"
        left_w = 672
        gap = 40
        rx = x + left_w + gap
        rw = w - left_w - gap
        # left header
        self.text(surf, "YOUR CHARACTER", (x, y), 12, COL["accent"], True)
        self.text(surf, f"{len(skins) + 1} available", (x + left_w, y), 11, COL["dim"], align="right")
        self.para(surf, "Pick the character you play as in every mode. Skins load from ./skins/<Name>/skin.json (or ./mods/<Mod>/skins/<Name>/skin.json); missing skins use the built-in striker.",
                  x, y + 19, left_w, 12, COL["muted"])
        options = [("Default", "Built-in striker", None)] + [(sk.name, f"by {sk.author}", sk) for sk in skins]
        per_page = 15
        pages = max(1, (len(options) + per_page - 1) // per_page)
        page = max(0, min(int(getattr(app, "character_page", 0)), pages - 1))
        app.character_page = page
        start = page * per_page
        page_opts = options[start:start + per_page]
        grid_y = y + 62
        card_w = (left_w - 20) // 3
        card_h = 68
        for i, (name, subtitle, skin) in enumerate(page_opts):
            col_i = i % 3
            row_i = i // 3
            rect = pygame.Rect(x + col_i * (card_w + 10), grid_y + row_i * (card_h + 10), card_w, card_h)
            wid = f"char_card_{name}"
            selected = (name == cur)
            focused = wid in (self.focus_id, self.hover_id)
            if selected:
                fill = _rgba((17, 52, 71), 242); border = COL["accent"]; bw = 2
            elif focused:
                fill = _rgba((18, 36, 58), 235); border = COL["border_hi"]; bw = 1
            else:
                fill = _rgba((13, 22, 38), 225); border = _rgba(COL["border"], 230); bw = 1
            pygame.draw.rect(surf, fill, rect, border_radius=10)
            pygame.draw.rect(surf, border, rect, width=bw, border_radius=10)
            icon = self._char_icon(skin.icon_path, 46) if skin is not None else None
            if icon is not None:
                surf.blit(icon, (rect.x + 10, rect.y + 11))
            elif skin is not None:
                self._draw_skin_placeholder(surf, (rect.x + 10, rect.y + 11, 46, 46), skin)
            else:
                self._draw_builtin_icon(surf, (rect.x + 10, rect.y + 11, 46, 46))
            name_col = COL["white"] if selected else COL["text"]
            self.text(surf, self.fit_text(name, 14, card_w - 76, True), (rect.x + 64, rect.y + 12),
                      14, name_col, True)
            self.text(surf, self.fit_text(subtitle, 10, card_w - 76), (rect.x + 64, rect.y + 34),
                      10, COL["accent"] if selected else COL["muted"])
            if selected:
                pygame.draw.circle(surf, COL["accent"], (rect.right - 12, rect.y + 14), 4)
            elif skin is not None:
                self.text(surf, f"{len(skin.parts)}p", (rect.right - 10, rect.bottom - 19), 10,
                          COL["dim"], align="right")
            self._widget(wid, rect, "btn", confirm=("set", "character", name), focusable=True)
        # bottom controls
        btn_y = y + 62 + 5 * (card_h + 10) - 8
        self.button(surf, "char_refresh", (x, btn_y, 150, 30), "REFRESH SKINS", ("refresh_characters",), small=True)
        if pages > 1:
            self.button(surf, "char_prev", (x + left_w - 266, btn_y, 86, 30), "PREV", ("char_page", -1), small=True)
            self.text(surf, f"{page + 1} / {pages}", (x + left_w - 170, btn_y + 7), 11, COL["muted"], True, align="center")
            self.button(surf, "char_next", (x + left_w - 84, btn_y, 86, 30), "NEXT", ("char_page", 1), small=True)
        # right detail column
        sel_skin = get_skin(cur) if cur != "Default" else None
        self.text(surf, "SELECTED CHARACTER", (rx, y), 12, COL["accent2"], True)
        prev = pygame.Rect(rx, y + 22, rw, 156)
        self.panel(surf, prev, fill=(8, 14, 27), alpha=240, radius=12, border=_rgba(COL["border"], 200))
        icon_size = 128
        icon = self._char_icon(sel_skin.icon_path, icon_size) if sel_skin is not None else None
        if icon is not None:
            surf.blit(icon, (prev.x + 14, prev.y + 14))
        elif sel_skin is not None:
            self._draw_skin_placeholder(surf, (prev.x + 14, prev.y + 14, icon_size, icon_size), sel_skin)
        else:
            self._draw_builtin_icon(surf, (prev.x + 14, prev.y + 14, icon_size, icon_size))
        tx = prev.x + icon_size + 30
        tw = prev.right - tx - 14
        self.text(surf, self.fit_text(cur, 21, tw, True), (tx, prev.y + 20), 21, COL["text"], True)
        if sel_skin is not None:
            self.text(surf, self.fit_text(f"by {sel_skin.author}", 12, tw), (tx, prev.y + 52), 12, COL["muted"])
            self.text(surf, f"{len(sel_skin.parts)} parts  ·  v{sel_skin.version}", (tx, prev.y + 74), 12, COL["muted"])
            src_tag = "Skins folder" if sel_skin.source == "skins" else f"Mod: {sel_skin.source}"
            self.chip(surf, (tx, prev.y + 100, min(tw, 150), 24), src_tag, COL["accent"], size=10)
        else:
            self.text(surf, "Built-in striker", (tx, prev.y + 52), 13, COL["muted"])
            self.text(surf, "No skin files required", (tx, prev.y + 74), 12, COL["muted"])
            self.chip(surf, (tx, prev.y + 100, 116, 24), "FALLBACK READY", COL["good"], size=10)
        yy = prev.bottom + 12
        if sel_skin is not None:
            desc = sel_skin.description or "No description provided."
            if len(desc) > 150:
                desc = desc[:147].rstrip() + "…"
            yy = self.para(surf, desc, rx, yy, rw, 12, COL["muted"])
            yy += 8
            src_path = (f"./skins/{sel_skin.name}/skin.json" if sel_skin.source == "skins"
                        else f"./mods/{sel_skin.source}/skins/{sel_skin.name}/skin.json")
            self.text(surf, "SKIN FILE", (rx, yy), 10, COL["accent"], True)
            self.text(surf, self.fit_text(src_path, 11, rw, mono=True), (rx, yy + 15), 11, COL["text"], mono=True)
            yy += 36
            anims = sorted({p.anim for p in sel_skin.parts if p.anim})
            anim_txt = ", ".join(anims) if anims else "none"
            self.text(surf, f"ANIMATIONS  {anim_txt}", (rx, yy), 10, COL["dim"], True)
            yy += 20
            pal = sel_skin.palette(8)
            if pal:
                self.text(surf, "PALETTE", (rx, yy + 1), 10, COL["dim"], True)
                self._draw_swatches(surf, rx + 62, yy - 2, pal, size=14, gap=4, cols=8)
                yy += 22
        else:
            yy = self.para(surf, "The original blocky striker. Used automatically whenever a chosen skin folder is missing or invalid, so the game always works.",
                           rx, yy, rw, 12, COL["muted"])
            yy += 8
            self.text(surf, "SKIN FILE", (rx, yy), 10, COL["accent"], True)
            self.text(surf, "Built-in model (no files required)", (rx, yy + 15), 11, COL["text"])
            yy += 42
        yy += 4
        note = ("Your selection is saved for local and online matches. Players and bots use a skin only when the same skin name is installed on this machine; otherwise the built-in striker is shown.")
        yy = self.para(surf, note, rx, yy, rw, 11, COL["dim"])
        yy += 8
        self.text(surf, "HOW TO MAKE SKINS & MODS", (rx, yy), 11, COL["accent2"], True)
        yy += 16
        self.para(surf, "Add ./skins/<Name>/skin.json plus an optional icon.png, or drop a mod into ./mods/<Mod>/skins/<Name>/. Press Refresh Skins to rescan. Full format, tokens and animation guide: see MODDING.md in the game folder.",
                  rx, yy, rw, 11, COL["muted"])
