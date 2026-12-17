"""In-match HUD drawn with pygame: crosshair, vitals, minimap, objectives, scoreboard."""
from __future__ import annotations

import math
import time

import pygame

from .config import DIFFICULTY_IDS, FFA_MODES, MODES, score_target
from .entities import WEAPONS, weapon_idx_for
from .ui_core import COL, UI_H, UI_W, _fmt_time, _rgba

TEAM_UI = {0: COL["blue"], 1: COL["red"]}


def _scale_font(size, s):
    return max(9, int(round(size * s)))


def draw_hud(surf, app, ui):
    session = app.session
    if session is None:
        return
    locals_ = app.local_humans()
    if not locals_:
        return
    split = len(locals_) > 1
    if split:
        rects = [pygame.Rect(0, 0, UI_W // 2, UI_H), pygame.Rect(UI_W // 2, 0, UI_W // 2, UI_H)]
    else:
        rects = [pygame.Rect(0, 0, UI_W, UI_H)]
    for i, p in enumerate(locals_[:len(rects)]):
        cur = session.players.get(p.pid, p)
        _draw_player_hud(surf, app, ui, cur, rects[i], split, i)
    _draw_banner(surf, app, ui)
    if app.show_scoreboard:
        _draw_scoreboard(surf, app, ui, locals_)
    if app.chat_open:
        x = UI_W // 2 - 300
        y = UI_H - 66
        ui.panel(surf, (x - 16, y - 36, 632, 66), fill=(6, 11, 22), alpha=235, accent=COL["accent"])
        ui.text(surf, "TEXT CHAT", (x, y - 30), 11, COL["accent"], True)
        ui.text(surf, "ENTER send  ·  ESC cancel", (x + 600, y - 30), 11, COL["dim"], align="right")
        ui.field_widget(surf, "chat", (x, y - 4, 600, 34), "Type a message...", max_len=200,
                        focusable=False, size=15)


def _draw_player_hud(surf, app, ui, p, rect, split, idx):
    session = app.session
    s = 0.74 if split else 1.0
    fs = lambda n: _scale_font(n, s)
    margin = int(16 * s + 4)
    cx = rect.centerx
    cy = rect.centery
    mode = session.mode

    # ------------------------------------------------------------- damage veil
    flash = float(getattr(p, "hit_flash", 0.0))
    low = p.alive and p.health < 32.0
    if p.alive and (flash > 0.01 or low):
        a_edge = int((78 * flash + (20 + 12 * math.sin(time.time() * 6.0)) * (1.0 if low else 0.0)))
        if a_edge > 0:
            edge = int(64 * s)
            t = max(2, edge // 4)
            for k in range(4):
                aa = max(0, min(220, int(a_edge * (1.0 - k / 4.0))))
                col = (255, 30, 42, aa)
                o = k * t
                pygame.draw.rect(surf, col, (rect.x + o, rect.y + o, rect.w - 2 * o, t))
                pygame.draw.rect(surf, col, (rect.x + o, rect.bottom - o - t, rect.w - 2 * o, t))
                pygame.draw.rect(surf, col, (rect.x + o, rect.y + o, t, rect.h - 2 * o))
                pygame.draw.rect(surf, col, (rect.right - o - t, rect.y + o, t, rect.h - 2 * o))

    # ------------------------------------------------------------- dead overlay
    if not p.alive:
        pygame.draw.rect(surf, (5, 8, 16, 150), rect)
        ui.text(surf, "ELIMINATED", (cx, rect.y + rect.h // 2 - 58 * s), fs(44), COL["bad"], True,
                align="center", shadow=True)
        if session.state == "playing":
            if mode == "onslaught" and p.team == 1:
                sub = "Standing by"
            elif p.respawn_timer > 0:
                sub = f"Respawning in {max(0.0, p.respawn_timer):.1f}"
            else:
                sub = "Waiting for the next wave"
        else:
            sub = ""
        if sub:
            ui.text(surf, sub, (cx, rect.y + rect.h // 2 + 4 * s), fs(18), COL["text"], True, align="center")
        killer = getattr(app, "last_killer", {}).get(p.pid)
        if killer:
            ui.text(surf, f"Eliminated by {killer}", (cx, rect.y + rect.h // 2 + 36 * s), fs(14),
                    COL["muted"], align="center")
        if p.invuln > 0 and p.alive:
            pass

    # ------------------------------------------------------------- top objective
    top_w = int(min(rect.w - 40, 600 * (0.82 if split else 1.0)))
    top_h = int(58 * s)
    top = pygame.Rect(cx - top_w // 2, rect.y + 12, top_w, top_h)
    ui.panel(surf, top, fill=(7, 12, 24), alpha=210, radius=int(12 * s), border=_rgba(COL["border"], 190))
    time_left = session.time_left()
    if time_left is not None:
        tstr = _fmt_time(math.ceil(time_left))
        tcol = COL["bad"] if time_left <= 30 else COL["text"]
    else:
        tstr = "∞"
        tcol = COL["accent"]
    # main score / objective line
    if mode in ("ctf", "domination", "team_deathmatch"):
        b = int(session.team_scores.get(0, 0))
        r = int(session.team_scores.get(1, 0))
        ui.text(surf, str(b), (cx - 82 * s, top.y + 8 * s), fs(26), COL["blue"], True, align="center", mono=True)
        ui.text(surf, ":", (cx, top.y + 8 * s), fs(24), COL["muted"], True, align="center")
        ui.text(surf, str(r), (cx + 82 * s, top.y + 8 * s), fs(26), COL["red"], True, align="center", mono=True)
        target = session.target
        if mode == "ctf":
            title, target_suffix = "CAPTURE THE FLAG", ""
        elif mode == "domination":
            title, target_suffix = "DOMINATION", ""
        else:
            title, target_suffix = "TEAM DEATHMATCH", " KILLS"
        ui.text(surf, f"{title}  ·  FIRST TO {target}{target_suffix}", (cx, top.y + top_h - 19 * s), fs(10), COL["muted"], True, align="center")
        # timer at right end of top bar
        ui.text(surf, tstr, (top.right - 18 * s, top.y + 10 * s), fs(21), tcol, True, align="right", mono=True)
        ui.text(surf, "TIME" if time_left is not None else "UNTIMED", (top.right - 18 * s, top.bottom - 19 * s), fs(9), COL["dim"], True, align="right")
        # flags/zone chips under the bar
        chip_y = top.bottom + int(8 * s)
        if mode == "domination":
            px = cx - int(len(session.points) * 44 * s) // 2
            for pt in session.points:
                col = TEAM_UI.get(pt.owner, (0.62, 0.68, 0.78))
                col = (int(col[0] * 255), int(col[1] * 255), int(col[2] * 255)) if pt.owner >= 0 else COL["muted"]
                box = pygame.Rect(px, chip_y, int(38 * s), int(30 * s))
                pygame.draw.rect(surf, _rgba((8, 14, 26), 210), box, border_radius=6)
                pygame.draw.rect(surf, _rgba(col, 220), box, width=2, border_radius=6)
                ui.text(surf, pt.name, (box.centerx, box.y + int(4 * s)), fs(15), col, True, align="center", mono=True)
                if pt.progress > 0 and pt.capturing_team >= 0:
                    tc = TEAM_UI.get(pt.capturing_team, COL["accent"])
                    bw = int((box.w - 6) * min(1.0, pt.progress))
                    pygame.draw.rect(surf, _rgba(tc, 240), (box.x + 3, box.bottom - 5, bw, 2))
                px += int(46 * s)
        elif mode == "ctf":
            px = cx - int(len(session.flags) * 100 * s) // 2
            for f in session.flags:
                tcol = TEAM_UI.get(f.team, COL["muted"])
                state = f.state.upper()
                label = ("BLUE" if f.team == 0 else "RED")
                txt = f"{label} FLAG: {state}"
                wbox = ui.size_text(txt, fs(10), True)[0] + int(18 * s)
                box = pygame.Rect(px, chip_y, wbox, int(20 * s))
                ui.chip(surf, box, txt, tcol, size=fs(10))
                px += wbox + int(8 * s)
    else:
        if mode == "onslaught":
            enemies = sum(1 for q in session.players.values() if q.team == 1 and q.alive)
            main_line = f"WAVE {session.wave if session.wave else 1} / {session.target}"
            sub = f"ALLIES  ·  {enemies} HOSTILES REMAINING"
            if session.wave_timer > 0:
                sub = f"NEXT WAVE IN {session.wave_timer:.1f}s"
            ui.text(surf, main_line, (cx, top.y + 8 * s), fs(24), COL["accent"], True, align="center", mono=True)
            ui.text(surf, sub, (cx, top.bottom - 18 * s), fs(10), COL["muted"], True, align="center")
        elif mode == "juggernaut":
            ranked = sorted(session.players.values(), key=lambda q: (q.score, q.kills, -q.deaths), reverse=True)
            leader = ranked[0] if ranked else None
            ltxt = f"{leader.name}  {leader.score}" if leader else ""
            ui.text(surf, ltxt, (cx - 12 * s, top.y + 8 * s), fs(22), COL["accent3"], True, align="center")
            ui.text(surf, f"JUGGERNAUT  ·  FIRST TO {session.target} POINTS", (cx, top.bottom - 18 * s), fs(10), COL["muted"], True, align="center")
        else:
            ranked = sorted(session.players.values(), key=lambda q: (q.kills, q.score, -q.deaths), reverse=True)
            leader = ranked[0] if ranked else None
            ltxt = f"{leader.name}  {leader.kills}" if leader else ""
            ui.text(surf, ltxt, (cx - 12 * s, top.y + 8 * s), fs(22), COL["accent"], True, align="center")
            ui.text(surf, f"DEATHMATCH  ·  FIRST TO {session.target} KILLS", (cx, top.bottom - 18 * s), fs(10), COL["muted"], True, align="center")
        ui.text(surf, tstr, (top.right - 18 * s, top.y + 10 * s), fs(21), tcol, True, align="right", mono=True)
        ui.text(surf, "TIME" if time_left is not None else "UNTIMED", (top.right - 18 * s, top.bottom - 19 * s), fs(9), COL["dim"], True, align="right")
    if mode == "juggernaut":
        jug = session.players.get(getattr(session, "juggernaut_pid", None))
        if jug is not None:
            gold = (255, 186, 64)
            is_you = jug.pid == p.pid
            label = "YOU ARE THE JUGGERNAUT" if is_you else f"JUGGERNAUT: {jug.name}  ·  {int(math.ceil(max(0.0, jug.health)))} HP"
            wbox = ui.size_text(label, fs(11), True)[0] + int(30 * s)
            box = pygame.Rect(cx - wbox // 2, top.bottom + int(8 * s), wbox, int(24 * s))
            ui.chip(surf, box, label, gold, size=fs(11), filled=is_you)
    if split:
        ui.chip(surf, (rect.x + 14, rect.y + 14, 38, 22), f"P{idx + 1}", COL["accent2"], size=11, filled=True)

    # -------------------------------------------------------------- crosshair
    if p.alive and session.state == "playing":
        gap = int((5 + float(p.moving) * 2.0 + (5.0 if p.muzzle_t > 0 else 0.0)) * s)
        ln = int(9 * s)
        col = (245, 252, 255)
        shadow = (0, 0, 0)
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            a = (cx + dx * gap, cy + dy * gap)
            b = (cx + dx * (gap + ln), cy + dy * (gap + ln))
            pygame.draw.line(surf, shadow, (a[0] + 1, a[1] + 1), (b[0] + 1, b[1] + 1), 3)
            pygame.draw.line(surf, col, a, b, 2)
        pygame.draw.circle(surf, col, (cx, cy), 2)
        pygame.draw.circle(surf, shadow, (cx, cy), 2, 1)
        if p.reload_t > 0:
            weapon = WEAPONS[p.weapon]
            frac = 1.0 - max(0.0, p.reload_t / max(0.1, weapon["reload"]))
            bw = int(110 * s)
            bx = cx - bw // 2
            by = cy + int(34 * s)
            pygame.draw.rect(surf, _rgba((6, 10, 20), 220), (bx, by, bw, 7 * s and 7), border_radius=3)
            pygame.draw.rect(surf, COL["accent3"], (bx, by, int(bw * frac), 7), border_radius=3)
            ui.text(surf, "RELOADING", (cx, by + int(12 * s)), fs(10), COL["accent3"], True, align="center")
        hitmarker = float(getattr(app, "hitmarker", 0.0))
        if hitmarker > 0:
            hl = int((8 + 10 * (1.0 - hitmarker)) * s)
            hc = COL["bad"] if getattr(app, "hitmarker_kill", False) else (COL["accent3"] if getattr(app, "hitmarker_head", False) else (255, 255, 255))
            alpha = int(min(1.0, hitmarker * 3.5) * 230)
            for dx, dy in ((1, 1), (1, -1), (-1, 1), (-1, -1)):
                a = (cx + dx * int(6 * s), cy + dy * int(6 * s))
                b = (cx + dx * hl, cy + dy * hl)
                pygame.draw.line(surf, _rgba(hc, alpha), a, b, 3 if getattr(app, "hitmarker_kill", False) else 2)

    # ---------------------------------------------------------------- minimap
    mini_size = int((156 if not split else 124) * s)
    mini_y = rect.y + (int(12 + 58 * s + 10) if split else margin + int(36 * s))
    mr = pygame.Rect(rect.right - margin - mini_size, mini_y, mini_size, mini_size)
    _draw_minimap(surf, app, ui, mr, s, p)

    # status under minimap
    sy = mr.bottom + int(5 * s)
    if app.settings.get("show_fps"):
        ui.text(surf, f"{getattr(app, 'fps', 0):.0f} FPS", (mr.right, sy), fs(11), COL["good"], True, align="right")
    if app.online and getattr(app, "net", None) is not None:
        ui.text(surf, f"PING {app.net.ping_ms} ms", (mr.x, sy), fs(11), COL["muted"], True)
    if p.voice:
        ui.text(surf, "◉ VOICE", (mr.x, sy + int(14 * s)), fs(10), COL["good"], True)

    # -------------------------------------------------------------- killfeed
    kf = [e for e in getattr(app, "killfeed", []) if time.time() - e.get("t", 0) < 5.5][-4:]
    ky = rect.y + int(106 * s) + (0 if split else 0)
    for e in kf:
        txt = e.get("text", "")
        age = time.time() - e.get("t", 0)
        alpha = int(255 * max(0.2, min(1.0, 1.0 - (age - 3.5) / 2.0)))
        wpx = ui.size_text(txt, fs(12), True)[0]
        box = pygame.Rect(rect.x + margin, ky, wpx + int(20 * s), int(22 * s))
        pygame.draw.rect(surf, _rgba((6, 11, 22), int(185 * alpha / 255)), box, border_radius=5)
        ui.text(surf, txt, (box.x + int(10 * s), box.y + int(3 * s)), fs(12), e.get("color", COL["text"]),
                True, alpha=alpha)
        ky += int(25 * s)

    # ------------------------------------------------------------ chat log
    if idx == 0 and not app.chat_open:
        logs = getattr(app, "chat_log", [])[-4:]
        ly = rect.bottom - int(156 * s)
        for m in logs:
            name = m.get("name", "?")
            txt = m.get("text", "")
            line = f"{name}: {txt}"
            maxw = int((rect.w - margin * 2 - 320) if split else 620)
            while ui.size_text(line, fs(12))[0] > maxw and len(line) > 6:
                line = line[:-4] + "…"
            col = COL["accent"] if m.get("pid") == "system" else TEAM_UI.get(m.get("team"), COL["muted"])
            box = pygame.Rect(rect.x + margin, ly - int(2 * s), ui.size_text(line, fs(12))[0] + int(12 * s), int(19 * s))
            pygame.draw.rect(surf, _rgba((5, 9, 18), 140), box, border_radius=4)
            ui.text(surf, line, (box.x + int(6 * s), box.y + int(2 * s)), fs(12), col)
            ly += int(20 * s)

    # ------------------------------------------------------------- vitals
    if p.alive:
        # health panel bottom-left
        hp_w = int(260 * s)
        hp_h = int(62 * s)
        hp = pygame.Rect(rect.x + margin, rect.bottom - margin - hp_h, hp_w, hp_h)
        ui.panel(surf, hp, fill=(7, 12, 24), alpha=205, radius=int(10 * s), border=_rgba(COL["border"], 190))
        frac = max(0.0, min(1.0, p.health / max(1.0, p.max_health)))
        hcol = COL["good"] if frac > 0.5 else (COL["accent3"] if frac > 0.25 else COL["bad"])
        bar = pygame.Rect(hp.x + int(14 * s), hp.bottom - int(22 * s), hp.w - int(28 * s), int(9 * s + 2))
        pygame.draw.rect(surf, (26, 36, 54), bar, border_radius=4)
        if frac > 0:
            pygame.draw.rect(surf, hcol, (bar.x, bar.y, max(2, int(bar.w * frac)), bar.h), border_radius=4)
        ui.text(surf, f"{int(math.ceil(max(0.0, p.health)))}", (hp.x + int(16 * s), hp.y + int(8 * s)), fs(26), hcol, True, mono=True)
        ui.text(surf, "HEALTH", (hp.x + int(16 * s) + ui.size_text(f"{int(math.ceil(p.health))}", fs(26), True, True)[0] + int(8 * s), hp.y + int(20 * s)), fs(10), COL["muted"], True)
        ui.text(surf, p.name, (hp.right - int(14 * s), hp.y + int(17 * s)), fs(12), COL["text"], True, align="right")
        # ammo panel bottom-right
        am_w = int(258 * s)
        am_h = int(74 * s)
        am = pygame.Rect(rect.right - margin - am_w, rect.bottom - margin - am_h, am_w, am_h)
        ui.panel(surf, am, fill=(7, 12, 24), alpha=205, radius=int(10 * s), border=_rgba(COL["border"], 190))
        weapon = WEAPONS[p.weapon]
        ui.text(surf, weapon["name"].upper(), (am.x + int(14 * s), am.y + int(8 * s)), fs(12), COL["accent"], True)
        mag = p.ammo[p.weapon]
        res = p.reserve[p.weapon]
        res_txt = "∞" if p.is_bot else str(res)
        ui.text(surf, str(mag), (am.x + int(14 * s), am.y + int(24 * s)), fs(34), COL["text"] if mag > 0 else COL["bad"], True, mono=True)
        mw = ui.size_text(str(mag), fs(34), True, True)[0]
        ui.text(surf, f"/ {res_txt}", (am.x + int(20 * s) + mw, am.y + int(40 * s)), fs(15), COL["muted"], True, mono=True)
        # weapon slots
        sx = am.right - int(104 * s)
        for wi, wd in enumerate(WEAPONS):
            slot = pygame.Rect(sx, am.y + int(10 * s) + wi * int(22 * s), int(90 * s), int(19 * s))
            active = (wi == p.weapon)
            pygame.draw.rect(surf, _rgba((20, 46, 66), 235) if active else _rgba((12, 20, 36), 200), slot, border_radius=4)
            if active:
                pygame.draw.rect(surf, COL["accent"], slot, width=1, border_radius=4)
            ui.text(surf, f"{wi + 1}  {wd['short']}", (slot.x + int(6 * s), slot.y + int(3 * s)), fs(10),
                    COL["accent"] if active else COL["dim"], True)
        # reload progress bar inside ammo panel
        if p.reload_t > 0:
            frac_r = 1.0 - max(0.0, p.reload_t / max(0.1, weapon["reload"]))
            rw = int((am.w - int(28 * s)) * frac_r)
            pygame.draw.rect(surf, COL["accent3"], (am.x + int(14 * s), am.y + am.h - int(8 * s), rw, 3), border_radius=2)
        if p.invuln > 0:
            ui.text(surf, "SPAWN SHIELD", (am.x + am.w // 2, am.y - int(18 * s)), fs(11), COL["accent"], True, align="center")


def _draw_minimap(surf, app, ui, mr, s, local_player):
    session = app.session
    world = app.world
    ui.panel(surf, mr, fill=(5, 9, 18), alpha=205, radius=int(8 * s), border=_rgba(COL["accent"], 150))
    inner = mr.inflate(-int(10 * s), -int(10 * s))
    old_clip = surf.get_clip()
    surf.set_clip(inner)
    half = 29.0

    def to_map(x, z):
        mx = inner.x + (float(x) + half) / (half * 2.0) * inner.w
        my = inner.y + (float(z) + half) / (half * 2.0) * inner.h
        return mx, my

    for b in world.solids:
        h = b.max[1] - b.min[1]
        if h < 0.8:
            continue
        x1, y1 = to_map(b.min[0], b.min[2])
        x2, y2 = to_map(b.max[0], b.max[2])
        r = pygame.Rect(min(x1, x2), min(y1, y2), max(1.5, abs(x2 - x1)), max(1.5, abs(y2 - y1)))
        col = (74, 96, 130, 130) if b.kind in ("perimeter", "corner", "wall", "buttress") else (104, 96, 110, 130)
        pygame.draw.rect(surf, col, r)
    # pickups
    for pk in session.pickups:
        if pk.active:
            mx, my = to_map(pk.pos[0], pk.pos[2])
            col = (70, 240, 140) if pk.kind == "health" else (255, 190, 80)
            pygame.draw.circle(surf, col, (int(mx), int(my)), 2)
    # flags
    for f in session.flags:
        fx, fz = float(f.pos[0]), float(f.pos[2])
        if f.state == "carried" and f.carrier:
            car = session.players.get(f.carrier)
            if car is not None:
                fx, fz = float(car.pos[0]), float(car.pos[2])
        mx, my = to_map(fx, fz)
        tcol = TEAM_UI.get(f.team, COL["muted"])
        r = int(4 * s + 2)
        if f.state == "carried":
            pygame.draw.rect(surf, _rgba(tcol, 255), (mx - r, my - r, r * 2, r * 2), 2)
        else:
            pygame.draw.rect(surf, _rgba(tcol, 255), (mx - r, my - r, r * 2, r * 2))
    # domination points
    for pt in session.points:
        mx, my = to_map(pt.pos[0], pt.pos[2])
        col = TEAM_UI.get(pt.owner, COL["muted"])
        pygame.draw.circle(surf, _rgba(col, 240), (int(mx), int(my)), int(7 * s + 2))
        pygame.draw.circle(surf, (8, 12, 22), (int(mx), int(my)), int(7 * s + 2), 1)
        ui.text(surf, pt.name, (mx, my - 6 * s), max(8, int(11 * s)), (8, 12, 22), True, align="center")
    # players
    players = sorted(session.players.values(), key=lambda q: q.pid == local_player.pid)
    for q in players:
        if not q.alive:
            continue
        mx, my = to_map(q.pos[0], q.pos[2])
        col = q.color()
        rgb = (int(col[0] * 255), int(col[1] * 255), int(col[2] * 255))
        is_self = q.pid == local_player.pid
        is_jugg = bool(getattr(q, "juggernaut", False))
        if is_jugg:
            rgb = (255, 186, 64)
        r = int((4.2 if is_self else 3.0) * max(0.8, s)) + (2 if is_jugg else 0)
        dx = math.sin(q.yaw)
        dy = -math.cos(q.yaw)
        pygame.draw.line(surf, rgb, (mx, my), (mx + dx * r * 2.6, my + dy * r * 2.6), max(2, int(2 * s + 1)))
        if is_jugg:
            pygame.draw.circle(surf, (255, 186, 64), (int(mx), int(my)), r + 4, 2)
        pygame.draw.circle(surf, rgb, (int(mx), int(my)), r)
        if is_self:
            pygame.draw.circle(surf, (255, 255, 255), (int(mx), int(my)), r + 2, 1)
    surf.set_clip(old_clip)
    ui.text(surf, "N", (mr.right - int(12 * s), mr.y + int(4 * s)), max(8, int(10 * s)), COL["dim"], True, align="center")


def _draw_banner(surf, app, ui):
    text = getattr(app, "banner_text", "")
    until = getattr(app, "banner_until", 0.0)
    now = time.time()
    if not text or now >= until:
        return
    remaining = until - now
    alpha = int(255 * min(1.0, remaining / 0.35))
    panel = pygame.Rect(UI_W // 2 - 330, 152, 660, 62)
    pygame.draw.rect(surf, (6, 11, 22, int(200 * alpha / 255)), panel, border_radius=12)
    pygame.draw.rect(surf, _rgba(getattr(app, "banner_color", COL["accent"]), 220 * alpha // 255), panel, width=2, border_radius=12)
    ui.text(surf, text, (UI_W // 2, panel.y + 12), 30, getattr(app, "banner_color", COL["accent"]), True,
            align="center", alpha=alpha, shadow=True)


def _draw_scoreboard(surf, app, ui, locals_):
    session = app.session
    mode = session.mode
    pygame.draw.rect(surf, (4, 8, 16, 165), (0, 0, UI_W, UI_H))
    if mode == "juggernaut":
        players = sorted(session.players.values(), key=lambda q: (-q.score, -q.kills, q.deaths))
    elif mode == "deathmatch":
        players = sorted(session.players.values(), key=lambda q: (-q.kills, -q.score, q.deaths))
    else:
        players = sorted(session.players.values(), key=lambda q: (q.team, -q.kills, -q.score, q.deaths))
    row_h = 30
    panel_h = min(560, 150 + row_h * min(12, len(players)) + 40)
    panel = pygame.Rect(210, 90, 860, panel_h)
    ui.panel(surf, panel, fill=(9, 15, 29), alpha=242, accent=COL["accent"])
    title = next((m["name"] for m in MODES if m["id"] == mode), mode)
    ui.text(surf, title.upper(), (panel.x + 32, panel.y + 22), 24, COL["text"], True)
    if mode in ("ctf", "domination", "team_deathmatch"):
        ts = session.team_scores
        ui.text(surf, f"BLUE {ts.get(0, 0)}", (panel.right - 180, panel.y + 26), 18, COL["blue"], True, align="center")
        ui.text(surf, f"RED {ts.get(1, 0)}", (panel.right - 60, panel.y + 26), 18, COL["red"], True, align="center")
    elif mode == "juggernaut":
        ui.text(surf, f"TARGET {session.target} POINTS", (panel.right - 32, panel.y + 28), 14, COL["accent3"], True, align="right")
    else:
        ui.text(surf, f"TARGET {session.target}", (panel.right - 32, panel.y + 28), 14, COL["muted"], True, align="right")
    hy = panel.y + 68
    cols = [("STRIKER", 32), ("TEAM", 430), ("KILLS", 520), ("DEATHS", 590), ("CAPTURES", 675), ("SCORE", 770)]
    for label, ox in cols:
        ui.text(surf, label, (panel.x + ox, hy), 11, COL["accent"], True)
    pygame.draw.line(surf, _rgba(COL["border"], 160), (panel.x + 24, hy + 22), (panel.right - 24, hy + 22), 1)
    y = hy + 30
    local_ids = {p.pid for p in locals_}
    for i, q in enumerate(players[:12]):
        if i % 2 == 0:
            pygame.draw.rect(surf, _rgba((16, 27, 46), 140), (panel.x + 18, y - 3, panel.w - 36, row_h), border_radius=6)
        if q.pid in local_ids:
            pygame.draw.rect(surf, _rgba(COL["accent"], 28), (panel.x + 18, y - 3, panel.w - 36, row_h), border_radius=6)
            pygame.draw.rect(surf, _rgba(COL["accent"], 120), (panel.x + 18, y - 3, panel.w - 36, row_h), width=1, border_radius=6)
        col = q.color()
        rgb = (int(col[0] * 255), int(col[1] * 255), int(col[2] * 255))
        pygame.draw.circle(surf, rgb, (panel.x + 36, y + 11), 5)
        name = q.name + ("  (YOU)" if q.pid in local_ids else "")
        ui.text(surf, name[:22], (panel.x + 50, y + 2), 15, COL["text"], True)
        ffa = mode in FFA_MODES
        team = "FFA" if ffa else ("BLUE" if q.team == 0 else "RED")
        tcol = COL["muted"] if ffa else TEAM_UI.get(q.team, COL["muted"])
        ui.text(surf, team, (panel.x + 430, y + 4), 13, tcol, True)
        ui.text(surf, str(q.kills), (panel.x + 520, y + 3), 14, COL["text"], True)
        ui.text(surf, str(q.deaths), (panel.x + 590, y + 3), 14, COL["muted"], True)
        ui.text(surf, str(q.captures), (panel.x + 675, y + 3), 14, COL["muted"], True)
        ui.text(surf, str(q.score), (panel.x + 770, y + 3), 14, COL["accent3"], True)
        y += row_h
    if len(players) > 12:
        ui.text(surf, f"+ {len(players) - 12} more", (panel.centerx, y - 2), 12, COL["dim"], align="center")
