"""Menu screens: main, play/host setup, multiplayer, join, about, pause, results."""
from __future__ import annotations

import pygame

from .config import (ABOUT_AUTHOR, ABOUT_TEXT, ABOUT_YEAR, APP_TITLE, APP_VERSION,
                     DIFFICULTIES, FFA_MODES, LEVELS, MODES, score_target, token_label)
from .netcode import format_hostport
from .ui_core import COL, UI_H, UI_W, _fmt_time, _rgba

TEAM_UI = {0: COL["blue"], 1: COL["red"]}


class MenusMixin:
    def console_key_label(self, app):
        try:
            bind = app.settings.get("bindings", {}).get("console", {})
            kb = bind.get("kb") or []
            if kb:
                return token_label(kb[0])
        except Exception:
            pass
        return "`"

    # ----------------------------------------------------------- main menu
    def _draw_main_menu(self, surf, app):
        self.backdrop_tint(surf, dark_left=True)
        self.text(surf, "NEXUS", (72, 84), 78, COL["text"], True)
        self.text(surf, "STRIKE", (72, 156), 78, COL["accent"], True)
        pygame.draw.rect(surf, COL["accent2"], (76, 246, 110, 5), border_radius=2)
        self.text(surf, "TACTICAL ARENA SHOOTER", (76, 266), 18, COL["muted"], True)
        self.para(surf, "Four arenas. Six modes. Squad up locally or online, or take on adaptive AI in split-screen co-op.",
                  76, 298, 500, 15, COL["muted"])
        items = [
            ("menu_play", "PLAY", "Solo or local split-screen", ("goto", "play_setup")),
            ("menu_multi", "MULTIPLAYER", "Host, join or LAN PIN discovery", ("goto", "multiplayer")),
            ("menu_settings", "SETTINGS", "Graphics, audio, controls, gameplay", ("goto", "settings")),
            ("menu_about", "ABOUT", "Credits and information", ("goto", "about")),
            ("menu_quit", "QUIT", "Exit to desktop", ("quit",)),
        ]
        y = 388
        for wid, label, sub, action in items:
            rect = pygame.Rect(72, y, 505, 52)
            self.button(surf, wid, rect, label, action)
            self.text(surf, sub, (rect.x + 208, rect.y + 19), 12, COL["dim"])
            y += 58
        card = pygame.Rect(760, 404, 448, 236)
        self.panel(surf, card, fill=(10, 17, 32), alpha=220, accent=COL["accent"])
        self.text(surf, "CURRENT LOADOUT", (card.x + 24, card.y + 22), 13, COL["accent"], True)
        cfg = app.settings
        mode = next((m for m in MODES if m["id"] == cfg.get("mode")), MODES[0])
        level = next((l for l in LEVELS if l["id"] == cfg.get("level")), LEVELS[0])
        self.text(surf, mode["name"], (card.x + 24, card.y + 48), 26, COL["text"], True)
        self.text(surf, f"{level['name']}  ·  {DIFFICULTIES[cfg.get('difficulty', 'normal')]['label']}",
                  (card.x + 24, card.y + 84), 15, COL["muted"])
        self.text(surf, f"{'Timed ' + str(cfg.get('duration', 5)) + ' min' if cfg.get('timed') else 'Untimed'}  ·  "
                        f"{cfg.get('bots', 7)} bots  ·  {cfg.get('local_players', 1)} local player(s)",
                  (card.x + 24, card.y + 108), 14, COL["dim"])
        line_y = card.y + 144
        pygame.draw.line(surf, _rgba(COL["border"], 150), (card.x + 24, line_y), (card.right - 24, line_y), 1)
        self.text(surf, "COMMAND CONSOLE", (card.x + 24, line_y + 14), 12, COL["accent2"], True)
        ckey = self.console_key_label(app)
        self.text(surf, f"Press  {ckey}  anywhere to toggle commands, e.g.", (card.x + 24, line_y + 34), 13, COL["muted"])
        self.text(surf, "connect 192.168.1.20:8765 TEST12", (card.x + 24, line_y + 54), 14,
                  COL["text"], True, mono=True)
        self.text(surf, f"v{APP_VERSION}  ·  {ABOUT_TEXT}", (UI_W - 42, UI_H - 34), 12, COL["dim"], align="right")

    # ----------------------------------------------------------- play setup
    def _draw_play_setup(self, surf, app, hosting=False):
        s = app.settings
        self.header(surf, "HOST GAME SETUP" if hosting else "PLAY SETUP",
                    "Configure match" if hosting else "Local match / co-op")
        left = pygame.Rect(48, 108, 760, 558)
        right = pygame.Rect(832, 108, 400, 558)
        self.panel(surf, left, alpha=225, accent=COL["accent"])
        self.panel(surf, right, alpha=225, accent=COL["accent2"])
        x, w = left.x + 24, left.w - 48
        y = left.y + 24
        self.field_widget(surf, "player_name", (x, y + 22, w, 40), "Your callsign",
                          max_len=18, label="CALLSIGN", size=17)
        y += 78
        mode = next((m for m in MODES if m["id"] == s.get("mode")), MODES[0])
        level = next((l for l in LEVELS if l["id"] == s.get("level")), LEVELS[0])
        diff = DIFFICULTIES.get(s.get("difficulty", "normal"), DIFFICULTIES["normal"])
        self.choice_row(surf, x, y, w, "set_mode", "Game Mode", mode["name"], "mode")
        y += 44
        self.choice_row(surf, x, y, w, "set_level", "Arena", level["name"], "level")
        y += 44
        self.choice_row(surf, x, y, w, "set_difficulty", "AI Difficulty", diff["label"], "difficulty",
                        accent=COL["accent3"])
        y += 44
        self.toggle_row(surf, x, y, w, "set_timed", "Timed Match", bool(s.get("timed")), ("toggle", "timed"))
        y += 44
        dur = int(s.get("duration", 5))
        self.choice_row(surf, x, y, w, "set_duration", "Time Limit",
                        f"{dur} min" if s.get("timed") else "—", "duration", disabled=not s.get("timed"))
        y += 44
        self.choice_row(surf, x, y, w, "set_bots", "Bots", str(int(s.get("bots", 7))), "bots")
        y += 44
        if hosting:
            self.choice_row(surf, x, y, w, "set_max_players", "Max Online Players",
                            str(int(s.get("max_players", 8))), "max_players")
            y += 44
            port_w = 156
            host_w = w - port_w - 14
            self.field_widget(surf, "public_host", (x, y + 22, host_w, 38),
                              "blank = auto IPv6/LAN IP (optional domain for internet)",
                              max_len=80, label="PUBLIC HOST / DOMAIN (OPTIONAL)", size=15)
            self.field_widget(surf, "online_port", (x + host_w + 14, y + 22, port_w, 38),
                              "8765", max_len=5, label="HOST PORT (TCP)", size=16, mono=True)
            self.button(surf, "setup_start", (x, left.bottom - 70, w, 50), "HOST GAME", ("host_game",),
                        accent=COL["accent2"])
        else:
            lp = int(s.get("local_players", 1))
            self.choice_row(surf, x, y, w, "set_local_players", "Local Players",
                            "1  (solo / online)" if lp == 1 else "2  (split-screen co-op)", "local_players")
            y += 52
            self.button(surf, "setup_start", (x, y, 356, 54), "DEPLOY", ("start_local",))
            self.button(surf, "setup_back", (x + 370, y, 180, 54), "BACK", ("back",), small=True)
            if lp == 2 and app.input.controller_count() < 1:
                self.para(surf, "Player 2 needs a controller. Connect an Xbox, PlayStation or generic controller; P1 uses keyboard and mouse.",
                          x, y + 66, w, 14, COL["bad"])
        rx, rw = right.x + 24, right.w - 48
        ry = right.y + 24
        self.text(surf, "MODE BRIEF", (rx, ry), 12, COL["accent"], True)
        self.text(surf, mode["name"], (rx, ry + 20), 26, COL["text"], True)
        self.chip(surf, (rx, ry + 58, 118, 24), mode["tag"], COL["accent"], size=11, filled=True)
        ry = self.para(surf, mode["desc"], rx, ry + 96, rw, 14, COL["muted"])
        ry += 14
        pygame.draw.line(surf, _rgba(COL["border"], 150), (rx, ry), (rx + rw, ry), 1)
        ry += 14
        self.text(surf, "ARENA", (rx, ry), 12, COL["accent2"], True)
        self.text(surf, level["name"], (rx, ry + 18), 20, COL["text"], True)
        ry = self.para(surf, level["desc"], rx, ry + 48, rw, 14, COL["muted"])
        ry += 14
        if mode["id"] == "ctf":
            try:
                target = max(1, min(20, int(s.get("ctf_target", 3))))
            except (TypeError, ValueError):
                target = 3
        else:
            target = score_target(mode["id"], s.get("difficulty", "normal"))
        target_txt = {
            "deathmatch": f"{target} eliminations",
            "team_deathmatch": f"{target} team eliminations",
            "juggernaut": f"{target} points",
            "ctf": f"{target} flag captures",
            "domination": f"{target} points",
            "onslaught": f"clear {target} waves",
        }[mode["id"]]
        self.text(surf, "WIN CONDITION", (rx, ry), 12, COL["accent3"], True)
        self.text(surf, f"First to {target_txt}", (rx, ry + 18), 16, COL["text"], True)
        if mode["id"] == "ctf":
            self.choice_row(surf, rx, ry + 46, rw, "set_ctf_target", "Flags to Capture",
                            f"{target}", "ctf_target", accent=COL["accent3"])
            self.text(surf, f"Time limit: {dur} min" if s.get("timed") else "No time limit",
                      (rx, ry + 94), 14, COL["muted"])
            ry += 128
        else:
            self.text(surf, f"Time limit: {dur} min" if s.get("timed") else "No time limit",
                      (rx, ry + 42), 14, COL["muted"])
            ry += 76
        pygame.draw.line(surf, _rgba(COL["border"], 150), (rx, ry), (rx + rw, ry), 1)
        ry += 14
        if mode["id"] == "onslaught":
            tip = "Co-op wave defense: human players and ally bots hold off escalating waves of AI hostiles."
        elif mode["id"] == "deathmatch":
            tip = "Free-for-all. Split-screen local players are rivals; online every striker is out for themselves."
        elif mode["id"] == "team_deathmatch":
            tip = "Team deathmatch: Blue versus Red, friendly fire off. Every elimination scores for your team. Teams auto-balance on a timer; press Switch Side (default M) to change sides."
        elif mode["id"] == "juggernaut":
            tip = "Free-for-all with a crown: the Juggernaut gets bonus health and damage. Kill them to take the crown (+3 points); kills as the Juggernaut score +2."
        else:
            tip = "Team mode. Split-screen local players fight together against bots or online opponents. Teams auto-balance and you can switch sides in-game."
        self.para(surf, tip, rx, ry, rw, 14, COL["muted"])
        self.text(surf, f"GPU: {getattr(app, 'gpu_renderer', 'detecting')[:34]}", (rx, right.bottom - 54), 11, COL["dim"])
        self.text(surf, f"Graphics: {str(s.get('graphics_preset', 'auto')).upper()}  ·  {int(float(s.get('render_scale', 0.8)) * 100)}% scale",
                  (rx, right.bottom - 34), 11, COL["dim"])
        self.footer_hint(surf, "↑↓  Navigate    ←→  Change    ENTER  Select    Click a field to type    ESC  Back")

    # ---------------------------------------------------------- multiplayer
    def _draw_multiplayer(self, surf, app):
        self.header(surf, "MULTIPLAYER", "Online / LAN")
        card_w = 570
        left = pygame.Rect(70, 126, card_w, 470)
        right = pygame.Rect(640, 126, card_w, 470)
        self.panel(surf, left, accent=COL["accent"])
        self.panel(surf, right, accent=COL["accent2"])
        self.text(surf, "HOST A GAME", (left.x + 30, left.y + 28), 24, COL["text"], True)
        self.para(surf, "Launch a private server on this machine with your chosen mode, arena and bots. Share the QR code, invite link or PIN with friends on your LAN. Internet play requires forwarding the host port on your router.",
                  left.x + 30, left.y + 74, card_w - 60, 15, COL["muted"])
        self.button(surf, "mp_host", (left.x + 30, left.y + 186, card_w - 60, 56), "HOST GAME",
                    ("goto", "host_setup"), accent=COL["accent"])
        self.button(surf, "mp_join", (left.x + 30, left.y + 252, card_w - 60, 56), "JOIN GAME",
                    ("goto", "join"))
        fy = left.y + 334
        for line in ("QR code + shareable invite link", "6-character PIN with LAN auto-discovery",
                     "Text and push-to-talk voice chat", "Host bots + online allies and rivals"):
            self.text(surf, "›", (left.x + 32, fy), 16, COL["accent"], True)
            self.text(surf, line, (left.x + 52, fy), 14, COL["muted"])
            fy += 26
        self.text(surf, "DIRECT CONNECT", (right.x + 30, right.y + 28), 24, COL["text"], True)
        self.para(surf, f"Configure IPv6, host port and public domain in Settings → Online. Use the console (press {self.console_key_label(app)}) to jump straight into a game:",
                  right.x + 30, right.y + 74, card_w - 60, 14, COL["muted"])
        self.panel(surf, (right.x + 30, right.y + 114, card_w - 60, 112), fill=(8, 14, 27), alpha=240,
                   accent=COL["accent2"])
        self.text(surf, "connect <host[:port]> <PIN>", (right.x + 48, right.y + 132), 18, COL["accent"], True, mono=True)
        self.text(surf, "join <invite-link-or-code>", (right.x + 48, right.y + 164), 18, COL["accent"], True, mono=True)
        self.text(surf, "host  /  start  /  chat <message>", (right.x + 48, right.y + 196), 15, COL["muted"], mono=True)
        self.text(surf, "YOUR LAN ADDRESS", (right.x + 30, right.y + 254), 12, COL["accent"], True)
        host_port = int(app.settings.get("online_host_port", 8765))
        self.text(surf, format_hostport(getattr(app, "lan_ip", "127.0.0.1"), host_port),
                  (right.x + 30, right.y + 276), 22, COL["text"], True, mono=True)
        self.para(surf, "Players on your network use this LAN address; internet players use your public IP/domain and forwarded TCP port.",
                  right.x + 30, right.y + 310, card_w - 60, 13, COL["dim"])
        if getattr(app, "net_message", ""):
            self.text(surf, app.net_message[:80], (right.x + 30, right.y + 362), 15, COL["accent3"], True)
        if getattr(app, "net_error", ""):
            self.para(surf, app.net_error, right.x + 30, right.y + 388, card_w - 60, 14, COL["bad"])
        self.button(surf, "mp_back", (70, 624, 220, 48), "BACK", ("back",), small=True)
        self.footer_hint(surf, "↑↓  Navigate    ENTER  Select    ESC  Back")

    # ----------------------------------------------------------------- join
    def _draw_join(self, surf, app):
        self.header(surf, "JOIN GAME", "Invite code, link, host or PIN")
        panel = pygame.Rect(240, 112, 800, 560)
        self.panel(surf, panel, accent=COL["accent"])
        x, w = panel.x + 36, panel.w - 72
        y = panel.y + 32
        self.text(surf, "CONNECT TO A MATCH", (x, y), 22, COL["text"], True)
        self.para(surf, "Paste an invite link or code, or enter a host address with its PIN. Type only a PIN and leave the host blank to discover games on your local network.",
                  x, y + 36, w, 14, COL["muted"])
        y += 98
        self.field_widget(surf, "join_invite", (x, y + 22, w, 42),
                          "nexus-strike://join/NX1...   or   NX1...", max_len=400,
                          label="INVITE LINK OR CODE (OPTIONAL)", size=15, mono=True)
        y += 82
        self.field_widget(surf, "join_host", (x, y + 22, w - 190, 42), "IP, 2001:db8::1, [IPv6]:port or play.example.com",
                          max_len=120, label="HOST / IP / DOMAIN / IPV6", size=16)
        self.field_widget(surf, "join_port", (x + w - 174, y + 22, 174, 42),
                          str(int(app.settings.get("online_host_port", 8765))), max_len=5,
                          label="PORT (TCP)", size=16, mono=True)
        y += 82
        self.field_widget(surf, "join_pin", (x, y + 22, 260, 42), "ABC123", max_len=8,
                          label="PIN CODE", size=18, mono=True)
        self.field_widget(surf, "join_name", (x + 286, y + 22, w - 286, 42), "Striker", max_len=18,
                          label="YOUR CALLSIGN", size=16)
        y += 86
        msg = getattr(app, "net_error", "") or getattr(app, "net_message", "")
        if msg:
            self.para(surf, msg, x, y, w, 14, COL["bad"] if getattr(app, "net_error", "") else COL["accent3"], bold=True)
        self.button(surf, "join_connect", (x, panel.bottom - 92, 360, 54), "CONNECT", ("join_game",), accent=COL["accent"])
        self.button(surf, "join_cancel", (x + 374, panel.bottom - 92, 200, 54), "BACK", ("back",), small=True)
        self.footer_hint(surf, "Click a field to type   ·   ENTER on a field   ·   ESC  Back")

    # ---------------------------------------------------------------- about
    def _draw_about(self, surf, app):
        self.header(surf, "ABOUT", f"Version {APP_VERSION}")
        left = pygame.Rect(70, 112, 560, 548)
        right = pygame.Rect(650, 112, 560, 548)
        self.panel(surf, left, accent=COL["accent"])
        self.panel(surf, right, accent=COL["accent2"])
        self.text(surf, "NEXUS", (left.x + 36, left.y + 32), 54, COL["text"], True)
        self.text(surf, "STRIKE", (left.x + 36, left.y + 88), 54, COL["accent"], True)
        self.text(surf, "TACTICAL ARENA SHOOTER", (left.x + 38, left.y + 158), 15, COL["muted"], True)
        self.panel(surf, (left.x + 36, left.y + 200, left.w - 72, 118), fill=(16, 28, 48), alpha=245,
                   accent=COL["accent2"])
        self.text(surf, "MADE BY", (left.x + 60, left.y + 222), 13, COL["accent2"], True)
        self.text(surf, f"(c) {ABOUT_AUTHOR} {ABOUT_YEAR}", (left.x + 60, left.y + 246), 34, COL["text"], True)
        self.text(surf, "Built in Python with ModernGL, Pygame and NumPy.", (left.x + 60, left.y + 290), 13, COL["muted"])
        yy = left.y + 340
        yy = self.para(surf, "A fast, full-screen 3D arena shooter designed to run well on both desktop GPUs and the Raspberry Pi 5's onboard Broadcom V3D graphics.",
                       left.x + 38, yy, left.w - 76, 15, COL["muted"])
        yy += 12
        yy = self.para(surf, "Features: 4 arenas; Free for All, Deathmatch (team), Juggernaut, Capture the Flag, Domination and Onslaught; timed/untimed matches; 4 AI difficulties; split-screen co-op; online play with QR/link/PIN invites; text and voice chat; remappable keyboard, mouse and controller support; command console; character skins and drop-in mod packs; automatic and manual graphics tuning.",
                       left.x + 38, yy, left.w - 76, 14, COL["muted"])
        self.text(surf, "CREDITS & LICENCES", (right.x + 32, right.y + 26), 13, COL["accent2"], True)
        credits = [
            ("Game engine & rendering", "Custom Python + ModernGL (OpenGL 3.1 / GLSL 140)"),
            ("Windowing, UI & mixer", "Pygame 2 (SDL2)"),
            ("Math", "NumPy"),
            ("Audio", "Original CC0 SFX and music synthesized with NumPy"),
            ("Networking", "websockets (WebSocket), UDP LAN discovery"),
            ("Voice chat", "sounddevice / PortAudio (optional)"),
            ("QR invites", "qrcode + Pillow"),
        ]
        cy = right.y + 54
        for k, v in credits:
            self.text(surf, k, (right.x + 32, cy), 11, COL["accent"], True)
            self.text(surf, v, (right.x + 32, cy + 16), 13, COL["text"])
            cy += 42
        pygame.draw.line(surf, _rgba(COL["border"], 150), (right.x + 32, cy + 2), (right.right - 32, cy + 2), 1)
        cy += 16
        self.text(surf, "AUDIO LICENCE", (right.x + 32, cy), 11, COL["accent3"], True)
        cy = self.para(surf, "All sound effects and music in assets/audio were generated procedurally for this game by tools/generate_audio.py and dedicated to the public domain under CC0 1.0. No third-party samples are included.",
                       right.x + 32, cy + 20, right.w - 64, 12, COL["muted"])
        cy += 8
        self.text(surf, f"System: {getattr(app, 'gpu_renderer', 'unknown')}  ·  {getattr(app, 'gpu_vendor', '')}",
                  (right.x + 32, cy), 11, COL["dim"])
        self.text(surf, f"OpenGL {getattr(app, 'gl_version', '?')}  ·  {app.window_size[0]}x{app.window_size[1]}",
                  (right.x + 32, cy + 17), 11, COL["dim"])
        self.button(surf, "about_back", (70, 676, 220, 38), "BACK", ("back",), small=True)
        self.footer_hint(surf, "", "ESC  Back")

    # ---------------------------------------------------------------- pause
    def _draw_pause(self, surf, app):
        surf.fill((4, 8, 16, 170))
        online = bool(getattr(app, "online", False))
        can_switch = bool(getattr(app, "can_switch_side", lambda: False)())
        panel = pygame.Rect(390, 84, 500, 556)
        self.panel(surf, panel, fill=(10, 17, 32), alpha=242, accent=COL["accent"])
        self.text(surf, "PAUSED", (panel.centerx, panel.y + 24), 36, COL["text"], True, align="center")
        self.text(surf, "Match suspended", (panel.centerx, panel.y + 68), 13, COL["muted"], align="center")
        if can_switch:
            bind = app.settings.get("bindings", {}).get("switch_team", {})
            kb = token_label((bind.get("kb") or ["k:109"])[0])
            pad = token_label(bind.get("pad")) if bind.get("pad") else None
            hint = f"Switch Side: {kb}" + (f"  /  {pad}" if pad else "")
            self.text(surf, hint, (panel.centerx, panel.y + 94), 12, COL["accent3"], True, align="center")
            sess = getattr(app, "session", None)
            if sess is not None and getattr(sess, "auto_balance", True):
                bal = f"Teams auto-balance every {int(getattr(sess, 'auto_balance_time', 10))}s"
            else:
                bal = "Team auto-balance is off"
            self.text(surf, bal, (panel.centerx, panel.y + 110), 11, COL["dim"], align="center")
        y = panel.y + (140 if can_switch else 108)
        btn_h = 46
        gap = 10

        def add(wid, label, action, accent=None, danger=False, small=False):
            nonlocal y
            self.button(surf, wid, (panel.x + 50, y, panel.w - 100, btn_h), label, action,
                        accent=accent, danger=danger, small=small)
            y += btn_h + gap

        add("pause_resume", "RESUME", ("resume",))
        if can_switch:
            add("pause_switch", "SWITCH SIDE", ("switch_side",), accent=COL["accent3"], small=True)
        if not online:
            add("pause_restart", "RESTART MATCH", ("restart",), small=True)
        add("pause_settings", "SETTINGS", ("pause_settings",), small=True)
        add("pause_leave", "LEAVE MATCH" if not online else "DISCONNECT & LEAVE",
            ("leave_match",), danger=True, small=True)
        add("pause_quit", "QUIT TO DESKTOP", ("quit",), danger=True, small=True)
        self.footer_hint(surf, "ESC  Resume    ↑↓  Navigate    ENTER  Select")

    # -------------------------------------------------------------- results
    def _draw_results(self, surf, app):
        surf.fill((4, 8, 16, 160))
        res = getattr(app, "results", None) or {}
        winner = res.get("winner", {}) or {}
        local = app.local_humans()
        mode = res.get("mode", "deathmatch")
        local_team = local[0].team if local else 0
        pid = local[0].pid if local else None
        if winner.get("kind") == "draw":
            title, tcol = "DRAW", COL["accent3"]
        elif winner.get("kind") == "player":
            if winner.get("pid") == pid:
                title, tcol = "VICTORY", COL["good"]
            else:
                title, tcol = "DEFEAT", COL["bad"]
        else:
            wt = winner.get("team")
            if mode == "onslaught":
                title, tcol = ("VICTORY" if wt == 0 else "DEFEAT"), (COL["good"] if wt == 0 else COL["bad"])
            elif wt == local_team:
                title, tcol = "VICTORY", COL["good"]
            else:
                title, tcol = "DEFEAT", COL["bad"]
        panel = pygame.Rect(220, 64, 840, 604)
        self.panel(surf, panel, fill=(9, 15, 29), alpha=242, accent=tcol)
        self.text(surf, title, (panel.centerx, panel.y + 26), 54, tcol, True, align="center")
        wname = winner.get("name", "Draw")
        self.text(surf, f"Winner: {wname}", (panel.centerx, panel.y + 94), 20, COL["text"], True, align="center")
        # scores line
        ts = res.get("team_scores", {})
        if mode in ("ctf", "domination", "team_deathmatch"):
            blue, red = int(ts.get("0", ts.get(0, 0))), int(ts.get("1", ts.get(1, 0)))
            self.text(surf, f"BLUE  {blue}", (panel.centerx - 150, panel.y + 128), 26, COL["blue"], True, align="center")
            self.text(surf, "—", (panel.centerx, panel.y + 130), 22, COL["dim"], True, align="center")
            self.text(surf, f"{red}  RED", (panel.centerx + 150, panel.y + 128), 26, COL["red"], True, align="center")
        elif mode == "onslaught":
            self.text(surf, f"Waves cleared: {res.get('waves', 0)} / {res.get('target', 0)}",
                      (panel.centerx, panel.y + 132), 18, COL["accent3"], True, align="center")
        elif mode == "juggernaut":
            self.text(surf, f"Target: {res.get('target', 0)} points  ·  Time {_fmt_time(res.get('elapsed', 0))}",
                      (panel.centerx, panel.y + 132), 15, COL["muted"], align="center")
        elif mode == "team_deathmatch":
            self.text(surf, f"Target: {res.get('target', 0)} team eliminations  ·  Time {_fmt_time(res.get('elapsed', 0))}",
                      (panel.centerx, panel.y + 132), 15, COL["muted"], align="center")
        else:
            self.text(surf, f"Target: {res.get('target', 0)} eliminations  ·  Time {_fmt_time(res.get('elapsed', 0))}",
                      (panel.centerx, panel.y + 132), 15, COL["muted"], align="center")
        # table
        ty = panel.y + 178
        headers = [("STRIKER", 0), ("TEAM", 340), ("K", 440), ("D", 500), ("SCORE", 570), ("CAPS", 650)]
        for label, ox in headers:
            self.text(surf, label, (panel.x + 60 + ox, ty), 12, COL["accent"], True)
        ty += 24
        pygame.draw.line(surf, _rgba(COL["border"], 150), (panel.x + 50, ty), (panel.right - 50, ty), 1)
        ty += 8
        stats = res.get("stats", [])
        row_h = min(34, max(24, (panel.bottom - 150 - ty) // max(1, min(10, len(stats)))))
        for i, st in enumerate(stats[:10]):
            if ty + row_h > panel.bottom - 112:
                break
            is_local = st.get("pid") == pid
            if is_local:
                pygame.draw.rect(surf, _rgba(COL["accent"], 34), (panel.x + 42, ty - 2, panel.w - 84, row_h), border_radius=6)
            col = st.get("color", COL["text"])
            pygame.draw.circle(surf, _rgba(col, 255), (panel.x + 66, ty + row_h // 2), 6)
            self.text(surf, st.get("name", "?") + ("  (YOU)" if is_local else ""), (panel.x + 82, ty + 3), 15, COL["text"], True)
            ffa = mode in FFA_MODES
            team = "FFA" if ffa else ("BLUE" if st.get("team") == 0 else "RED")
            tcol = COL["muted"] if ffa else TEAM_UI.get(st.get("team"), COL["muted"])
            self.text(surf, team, (panel.x + 60 + 340, ty + 4), 13, tcol, True)
            self.text(surf, str(st.get("kills", 0)), (panel.x + 60 + 440, ty + 4), 14, COL["text"], True)
            self.text(surf, str(st.get("deaths", 0)), (panel.x + 60 + 500, ty + 4), 14, COL["muted"], True)
            self.text(surf, str(st.get("score", 0)), (panel.x + 60 + 570, ty + 4), 14, COL["accent3"], True)
            self.text(surf, str(st.get("captures", 0)), (panel.x + 60 + 650, ty + 4), 14, COL["muted"], True)
            ty += row_h
        if len(stats) > 10:
            self.text(surf, f"+ {len(stats) - 10} more strikers", (panel.centerx, ty + 2), 12, COL["dim"], align="center")
        # buttons
        by = panel.bottom - 82
        bw = 190
        if getattr(app, "online", False):
            host = getattr(app, "is_host", False)
            if host:
                self.button(surf, "res_rematch", (panel.x + 40, by, bw, 50), "REMATCH", ("rematch",), accent=COL["accent"])
                self.button(surf, "res_lobby", (panel.x + 40 + bw + 14, by, bw + 20, 50), "RETURN TO LOBBY", ("return_lobby",), small=True)
            self.button(surf, "res_leave", (panel.right - 40 - bw, by, bw, 50), "LEAVE", ("leave_online",), danger=True, small=True)
        else:
            self.button(surf, "res_rematch", (panel.centerx - bw - 10, by, bw, 50), "PLAY AGAIN", ("rematch",), accent=COL["accent"])
            self.button(surf, "res_leave", (panel.centerx + 10, by, bw, 50), "MAIN MENU", ("leave_match",), small=True)
        self.footer_hint(surf, "ENTER  Select    ↑↓  Navigate")
