"""Core UI primitives: fonts, widgets, mouse/keyboard/controller navigation."""
from __future__ import annotations

import math
import time

import pygame

UI_W = 1280
UI_H = 720

COL = {
    "bg": (7, 11, 22),
    "panel": (12, 19, 34),
    "panel2": (16, 26, 46),
    "border": (42, 62, 94),
    "border_hi": (57, 232, 255),
    "accent": (57, 232, 255),
    "accent2": (255, 72, 132),
    "accent3": (255, 196, 86),
    "good": (72, 238, 154),
    "bad": (255, 82, 96),
    "text": (231, 239, 250),
    "muted": (142, 162, 192),
    "dim": (94, 112, 142),
    "white": (255, 255, 255),
    "blue": (62, 158, 255),
    "red": (255, 78, 94),
}

FONT_PATHS = {
    "regular": ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"],
    "bold": ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
             "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"],
    "mono": ["/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
             "/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf"],
}


def _rgba(c, a=255):
    return (int(c[0]), int(c[1]), int(c[2]), int(max(0, min(255, a))))


def _fmt_time(sec):
    sec = max(0, int(sec))
    return f"{sec // 60:02d}:{sec % 60:02d}"


class UICore:
    def __init__(self, sound_cb=None):
        self.sound_cb = sound_cb
        self.widgets: list[dict] = []
        self.focus_id = None
        self.hover_id = None
        self.mouse_pos = (-1, -1)
        self.window_size = (1280, 720)
        self.active_field = None
        self.field_cfg: dict[str, dict] = {}
        self.fields: dict[str, str] = {}
        self.field_select_all = False
        self.pending_actions: list[tuple] = []
        self.screen_key = None
        self._fonts: dict[tuple, pygame.font.Font] = {}
        self._qr_cache: dict[tuple, pygame.Surface] = {}
        self._drag_slider = None
        self._blink = False
        self._t = 0.0

    # ---------------------------------------------------------------- fields
    def set_field(self, wid: str, value: str):
        self.fields[wid] = "" if value is None else str(value)

    def get_field(self, wid: str) -> str:
        return self.fields.get(wid, "")

    def activate_field(self, wid: str, clear: bool = False, select_all: bool = False):
        self.active_field = wid
        if clear:
            self.fields[wid] = ""
        self.field_select_all = select_all

    def clear_console_field(self):
        self.fields["console"] = ""
        self.active_field = "console"
        self.field_select_all = False

    def deactivate_field(self):
        self.active_field = None
        self.field_select_all = False

    def reset_screen(self, key, focus=None, keep_field=False):
        if key != self.screen_key:
            self.screen_key = key
            self.focus_id = focus
            if not keep_field:
                self.active_field = None
                self.field_select_all = False
            self.hover_id = None

    def set_window_size(self, w, h):
        self.window_size = (max(1, int(w)), max(1, int(h)))

    def _to_ui(self, pos):
        ww, wh = self.window_size
        return (int(pos[0] * UI_W / ww), int(pos[1] * UI_H / wh))

    def pop_actions(self):
        acts = self.pending_actions
        self.pending_actions = []
        return acts

    def emit(self, action):
        self.pending_actions.append(action)

    def _play(self, name):
        if self.sound_cb is not None:
            try:
                self.sound_cb(name)
            except Exception:
                pass

    def _font(self, size, bold=False, mono=False):
        key = (int(size), bool(bold), bool(mono))
        f = self._fonts.get(key)
        if f is None:
            kind = "mono" if mono else ("bold" if bold else "regular")
            for p in FONT_PATHS[kind]:
                try:
                    f = pygame.font.Font(p, int(size))
                    break
                except Exception:
                    continue
            if f is None:
                f = pygame.font.SysFont("dejavusans", int(size), bold=bold)
            self._fonts[key] = f
        return f

    # ---------------------------------------------------------------- drawing
    def text(self, surf, s, pos, size=18, color=COL["text"], bold=False, align="left",
             mono=False, alpha=255, shadow=False):
        font = self._font(size, bold, mono)
        img = font.render(str(s), True, (int(color[0]), int(color[1]), int(color[2])))
        if alpha < 255:
            img.set_alpha(int(alpha))
        x, y = pos
        if align == "center":
            x -= img.get_width() // 2
        elif align == "right":
            x -= img.get_width()
        x, y = int(x), int(y)
        if shadow:
            sh = font.render(str(s), True, (0, 0, 0))
            sh.set_alpha(int(alpha * 0.55))
            surf.blit(sh, (x + 1, y + 2))
        surf.blit(img, (x, y))
        return img.get_rect(topleft=(x, y))

    def size_text(self, s, size=18, bold=False, mono=False):
        return self._font(size, bold, mono).size(str(s))

    def fit_text(self, s, size, max_width, bold=False, mono=False):
        text = str(s)
        if self.size_text(text, size, bold, mono)[0] <= max_width:
            return text
        ell = "…"
        while text and self.size_text(text + ell, size, bold, mono)[0] > max_width:
            text = text[:-1]
        return (text + ell) if text else ""

    def wrap(self, s, size, width, bold=False):
        font = self._font(size, bold)
        lines, cur = [], ""
        for w in str(s).split():
            trial = (cur + " " + w).strip()
            if font.size(trial)[0] <= width or not cur:
                cur = trial
            else:
                lines.append(cur)
                cur = w
        if cur:
            lines.append(cur)
        return lines or [""]

    def para(self, surf, s, x, y, width, size=16, color=COL["muted"], bold=False,
             line_h=None, alpha=255):
        lh = line_h or int(size * 1.42)
        lines = self.wrap(s, size, width, bold)
        for i, line in enumerate(lines):
            self.text(surf, line, (x, y + i * lh), size, color, bold, alpha=alpha)
        return y + len(lines) * lh

    def panel(self, surf, rect, fill=None, border=COL["border"], radius=14, alpha=232,
              accent=None):
        rect = pygame.Rect(rect)
        if fill is None:
            fill = COL["panel"]
        pygame.draw.rect(surf, _rgba(fill, alpha), rect, border_radius=radius)
        if border is not None:
            pygame.draw.rect(surf, _rgba(border, 210), rect, width=1, border_radius=radius)
        if accent is not None:
            pygame.draw.rect(surf, _rgba(accent, 230), (rect.x + 18, rect.y, 46, 3), border_radius=2)

    def chip(self, surf, rect, label, color=COL["accent"], text_color=None, size=12, filled=False):
        rect = pygame.Rect(rect)
        if filled:
            pygame.draw.rect(surf, _rgba(color, 235), rect, border_radius=rect.h // 2)
            tc = (8, 12, 20) if text_color is None else text_color
        else:
            pygame.draw.rect(surf, _rgba(color, 34), rect, border_radius=rect.h // 2)
            pygame.draw.rect(surf, _rgba(color, 150), rect, width=1, border_radius=rect.h // 2)
            tc = color if text_color is None else text_color
        self.text(surf, label, (rect.centerx, rect.centery - size // 2 - 1), size, tc, True,
                  align="center")

    def style_btn(self, surf, rect, wid, label, accent=None, danger=False, disabled=False,
                  small=False):
        hovered = wid == self.hover_id
        focused = wid == self.focus_id
        accent = accent or (COL["bad"] if danger else COL["accent"])
        if disabled:
            fill, border, tc = (18, 24, 38), (36, 46, 64), COL["dim"]
        elif focused or hovered:
            fill = _rgba((18, 44, 64), 245 if focused else 225)
            border = _rgba(accent, 255)
            tc = COL["white"]
        else:
            fill = _rgba((17, 27, 47), 225)
            border = _rgba(COL["border"], 235)
            tc = COL["text"] if not danger else (255, 150, 158)
        pygame.draw.rect(surf, fill, rect, border_radius=10)
        pygame.draw.rect(surf, border, rect, width=2 if (focused or hovered) else 1, border_radius=10)
        if focused:
            L = 12
            c = _rgba(accent, 255)
            r = rect
            for (x, y, dx, dy) in ((r.left, r.top, 1, 1), (r.right, r.top, -1, 1),
                                   (r.left, r.bottom, 1, -1), (r.right, r.bottom, -1, -1)):
                pygame.draw.line(surf, c, (x, y), (x + dx * L, y), 2)
                pygame.draw.line(surf, c, (x, y), (x, y + dy * L), 2)
        size = 15 if small else 19
        self.text(surf, label, (rect.x + (16 if small else 22), rect.centery - size // 2 - 1),
                  size, tc, True)
        if (focused or hovered) and not disabled:
            self.text(surf, "›", (rect.right - 22, rect.centery - size // 2 - 2), size + 4,
                      accent, True, align="center")

    # ---------------------------------------------------------------- widgets
    def _widget(self, wid, rect, kind, confirm=None, left_action=None, right_action=None,
                focusable=True, disabled=False, **extra):
        w = {"id": wid, "rect": pygame.Rect(rect), "kind": kind, "confirm": confirm,
             "left": left_action, "right": right_action, "focusable": focusable,
             "disabled": disabled}
        w.update(extra)
        self.widgets.append(w)
        return w

    def button(self, surf, wid, rect, label, action, accent=None, danger=False,
               disabled=False, small=False, focusable=True):
        rect = pygame.Rect(rect)
        self.style_btn(surf, rect, wid, label, accent=accent, danger=danger,
                       disabled=disabled, small=small)
        self._widget(wid, rect, "btn", confirm=action, focusable=focusable, disabled=disabled)

    def toggle_row(self, surf, x, y, w, wid, label, value, toggle_action, h=42, disabled=False,
                   desc=None):
        rect = pygame.Rect(x, y, w, h)
        focus = wid in (self.focus_id, self.hover_id)
        if focus:
            pygame.draw.rect(surf, (20, 38, 58, 150), rect, border_radius=10)
            pygame.draw.rect(surf, _rgba(COL["border"], 190), rect, width=1, border_radius=10)
        self.text(surf, label, (rect.x + 14, rect.centery - 9), 17, COL["text"], True)
        sw = pygame.Rect(rect.right - 76, rect.centery - 12, 48, 24)
        col = COL["accent"] if value else (58, 72, 98)
        pygame.draw.rect(surf, _rgba(col, 235 if value else 200), sw, border_radius=12)
        knob_x = sw.right - 14 if value else sw.left + 14
        pygame.draw.circle(surf, (245, 250, 255) if value else (150, 165, 190), (knob_x, sw.centery), 9)
        self.text(surf, "ON" if value else "OFF", (sw.left - 10, rect.centery - 8), 13,
                  COL["accent"] if value else COL["dim"], True, align="right")
        self._widget(wid, rect, "toggle", confirm=toggle_action, focusable=True, disabled=disabled)

    def choice_row(self, surf, x, y, w, wid, label, value_text, adjust_key, h=42,
                   disabled=False, accent=None, confirm_action=None, value_size=16):
        rect = pygame.Rect(x, y, w, h)
        focus = wid in (self.focus_id, self.hover_id)
        if focus:
            pygame.draw.rect(surf, (20, 38, 58, 150), rect, border_radius=10)
            pygame.draw.rect(surf, _rgba(COL["border"], 190), rect, width=1, border_radius=10)
        self.text(surf, label, (rect.x + 14, rect.centery - 9), 17, COL["text"], True)
        ac = accent or COL["accent"]
        self.text(surf, "‹", (rect.right - 190, rect.centery - 12), 22, COL["muted"], True, align="center")
        self.text(surf, value_text, (rect.right - 100, rect.centery - value_size // 2 - 1), value_size,
                  ac, True, align="center")
        self.text(surf, "›", (rect.right - 18, rect.centery - 12), 22, COL["muted"], True, align="center")
        confirm = confirm_action if confirm_action is not None else ("adjust", adjust_key, 1)
        self._widget(wid, rect, "choice", confirm=confirm,
                     left_action=("adjust", adjust_key, -1), right_action=("adjust", adjust_key, 1),
                     focusable=True, disabled=disabled, adjust_key=adjust_key)

    def slider_row(self, surf, x, y, w, wid, label, value_text, fraction, key, value,
                   vmin, vmax, step, h=42, disabled=False):
        rect = pygame.Rect(x, y, w, h)
        focus = wid in (self.focus_id, self.hover_id)
        if focus:
            pygame.draw.rect(surf, (20, 38, 58, 150), rect, border_radius=10)
            pygame.draw.rect(surf, _rgba(COL["border"], 190), rect, width=1, border_radius=10)
        self.text(surf, label, (rect.x + 14, rect.centery - 9), 17, COL["text"], True)
        bar = pygame.Rect(rect.right - 252, rect.centery - 3, 150, 6)
        pygame.draw.rect(surf, (42, 58, 86), bar, border_radius=3)
        frac = max(0.0, min(1.0, float(fraction)))
        fill = pygame.Rect(bar.x, bar.y, int(bar.w * frac), bar.h)
        if fill.w > 0:
            pygame.draw.rect(surf, COL["accent"], fill, border_radius=3)
        knob = (bar.x + int(bar.w * frac), bar.centery)
        pygame.draw.circle(surf, (240, 250, 255), knob, 8)
        pygame.draw.circle(surf, COL["accent"], knob, 8, 2)
        self.text(surf, value_text, (rect.right - 16, rect.centery - 9), 16, COL["accent"],
                  True, align="right")
        self._widget(wid, rect, "slider", confirm=("adjust", key, 1),
                     left_action=("adjust", key, -1), right_action=("adjust", key, 1),
                     focusable=True, disabled=disabled, key=key, value=value,
                     vmin=vmin, vmax=vmax, step=step, bar=bar)

    def field_widget(self, surf, wid, rect, placeholder="", max_len=40, focusable=True,
                     mono=False, size=17, label=None, label_size=13):
        rect = pygame.Rect(rect)
        self.field_cfg[wid] = {"max_len": int(max_len), "mono": mono}
        if wid not in self.fields:
            self.fields[wid] = ""
        active = self.active_field == wid
        focused = wid == self.focus_id
        if label:
            self.text(surf, label, (rect.x, rect.y - 21), label_size, COL["muted"], True)
        pygame.draw.rect(surf, _rgba((10, 16, 30), 245), rect, border_radius=8)
        bcol = COL["accent"] if active else (_rgba(COL["accent"], 190) if focused else _rgba(COL["border"], 220))
        pygame.draw.rect(surf, bcol, rect, width=2 if active else 1, border_radius=8)
        txt = self.fields.get(wid, "")
        font = self._font(size, False, mono)
        avail = rect.w - 24
        shown = txt
        if active and self.field_select_all and txt:
            sel = pygame.Rect(rect.x + 10, rect.y + 6, min(avail, font.size(txt)[0] + 6), rect.h - 12)
            pygame.draw.rect(surf, _rgba(COL["accent"], 70), sel, border_radius=4)
        while shown and font.size(shown)[0] > avail:
            shown = shown[1:]
        if txt:
            self.text(surf, shown, (rect.x + 12, rect.centery - size // 2 - 1), size,
                      COL["text"], False, mono=mono)
        elif placeholder and not active:
            self.text(surf, placeholder, (rect.x + 12, rect.centery - size // 2 - 1), size,
                      COL["dim"], False, mono=mono)
        if active and self._blink:
            tw = font.size(shown)[0] if shown else 0
            cx = rect.x + 10 if self.field_select_all else min(rect.right - 10, rect.x + 13 + tw)
            pygame.draw.line(surf, COL["accent"], (cx, rect.y + 8), (cx, rect.bottom - 8), 2)
        self._widget(wid, rect, "field", focusable=focusable)

    def tab_bar(self, surf, x, y, w, tabs, current, h=42):
        gap = 8
        tw = (w - gap * (len(tabs) - 1)) // len(tabs)
        for i, label in enumerate(tabs):
            rect = pygame.Rect(x + i * (tw + gap), y, tw, h)
            wid = f"tab_{i}"
            active = (i == current)
            focus = wid in (self.focus_id, self.hover_id)
            if active:
                fill, border, tc = _rgba((18, 60, 80), 245), COL["accent"], COL["white"]
            elif focus:
                fill, border, tc = _rgba((20, 36, 58), 235), COL["accent"], COL["text"]
            else:
                fill, border, tc = _rgba((14, 22, 38), 220), _rgba(COL["border"], 220), COL["muted"]
            pygame.draw.rect(surf, fill, rect, border_radius=9)
            pygame.draw.rect(surf, border, rect, width=2 if active or focus else 1, border_radius=9)
            if active:
                pygame.draw.rect(surf, COL["accent"], (rect.x + 16, rect.bottom - 3, rect.w - 32, 3), border_radius=2)
            self.text(surf, label, (rect.centerx, rect.centery - 10), 16, tc, True, align="center")
            self._widget(wid, rect, "tab", confirm=("set_tab", i), focusable=True, tab_index=i)

    # ---------------------------------------------------------------- input
    def handle_event(self, event):
        if event.type == pygame.MOUSEMOTION:
            self.mouse_pos = self._to_ui(event.pos)
            if self._drag_slider is not None and getattr(event, "buttons", (0, 0, 0))[0]:
                w = self._find_widget(self._drag_slider)
                if w is not None:
                    self._slider_set_from_mouse(w, self.mouse_pos[0])
            return
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            pos = self._to_ui(event.pos)
            self.mouse_pos = pos
            hit = self._hit_test(pos)
            if self.active_field is not None and (hit is None or hit["id"] != self.active_field):
                self.active_field = None
                self.field_select_all = False
            if hit is not None and not hit.get("disabled"):
                self.focus_id = hit["id"]
                self._activate_widget(hit, pos[0])
            else:
                self._drag_slider = None
            return
        if event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            self._drag_slider = None
            return
        if event.type == pygame.MOUSEWHEEL:
            hit = self._hit_test(self.mouse_pos)
            if hit is not None and hit["kind"] in ("slider", "choice"):
                act = hit.get("right") if event.y > 0 else hit.get("left")
                if act is not None:
                    self.emit(act)
            return
        if event.type == pygame.KEYDOWN:
            if self.active_field is not None:
                self._field_key(event)
                return
            key = event.key
            nav = None
            if key in (pygame.K_UP, pygame.K_w):
                nav = "up"
            elif key in (pygame.K_DOWN, pygame.K_s):
                nav = "down"
            elif key in (pygame.K_LEFT, pygame.K_a):
                nav = "left"
            elif key in (pygame.K_RIGHT, pygame.K_d):
                nav = "right"
            elif key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
                nav = "confirm"
            elif key in (pygame.K_ESCAPE, pygame.K_BACKSPACE):
                nav = "back"
            elif key == pygame.K_TAB:
                nav = "tab"
            if nav is not None:
                self._handle_nav(nav)

    def handle_nav(self, events):
        for nav in events:
            if self.active_field is not None:
                if nav == "confirm":
                    wid = self.active_field
                    self.active_field = None
                    self.field_select_all = False
                    self._play("ui_click")
                    self.emit(("field_submit", wid))
                elif nav == "back":
                    wid = self.active_field
                    self.active_field = None
                    self.field_select_all = False
                    self._play("ui_back")
                    self.emit(("field_cancel", wid))
                continue
            self._handle_nav(nav)

    def _field_key(self, event):
        wid = self.active_field
        cfg = self.field_cfg.get(wid, {"max_len": 80, "mono": False})
        key = event.key
        if key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self.active_field = None
            self.field_select_all = False
            self._play("ui_click")
            self.emit(("field_submit", wid))
            return
        if key == pygame.K_ESCAPE:
            self.active_field = None
            self.field_select_all = False
            self._play("ui_back")
            self.emit(("field_cancel", wid))
            return
        if key == pygame.K_BACKSPACE:
            if self.field_select_all:
                self.fields[wid] = ""
                self.field_select_all = False
            else:
                self.fields[wid] = self.fields.get(wid, "")[:-1]
            return
        if key == pygame.K_DELETE:
            self.fields[wid] = ""
            self.field_select_all = False
            return
        if key == pygame.K_TAB:
            return
        ch = getattr(event, "unicode", "")
        if ch and ch.isprintable() and ch not in "\r\n\t":
            if self.field_select_all:
                self.fields[wid] = ""
                self.field_select_all = False
            cur = self.fields.get(wid, "")
            if len(cur) < int(cfg.get("max_len", 80)):
                self.fields[wid] = cur + ch

    def _find_widget(self, wid):
        for w in self.widgets:
            if w["id"] == wid:
                return w
        return None

    def _hit_test(self, pos):
        for w in reversed(self.widgets):
            if w["rect"].collidepoint(pos):
                return w
        return None

    def _slider_set_from_mouse(self, w, mx):
        bar = w.get("bar")
        if bar is None:
            return
        frac = max(0.0, min(1.0, (mx - bar.left) / max(1, bar.w)))
        vmin, vmax, step = w["vmin"], w["vmax"], w["step"]
        val = round((vmin + frac * (vmax - vmin)) / step) * step
        val = max(vmin, min(vmax, val))
        if isinstance(step, int) and isinstance(vmin, int) and isinstance(vmax, int):
            val = int(val)
        else:
            val = round(float(val), 4)
        self.emit(("set", w["key"], val))

    def _activate_widget(self, w, mouse_x=None):
        kind = w["kind"]
        if kind == "field":
            self.active_field = w["id"]
            self.field_select_all = bool(self.fields.get(w["id"]))
            self._drag_slider = None
            return
        if kind == "slider":
            self._drag_slider = w["id"]
            if mouse_x is not None:
                self._slider_set_from_mouse(w, mouse_x)
            self._play("ui_click")
            return
        if kind == "choice" and mouse_x is not None:
            act = w["left"] if mouse_x < w["rect"].centerx else w["right"]
            self._drag_slider = None
        else:
            act = w.get("confirm")
            self._drag_slider = None
        if act is not None:
            self._play("ui_click")
            self.emit(act)

    def _focusables(self):
        return [w for w in self.widgets if w.get("focusable") and not w.get("disabled")]

    def _handle_nav(self, nav):
        focus = self._focusables()
        if not focus:
            if nav == "back":
                self._play("ui_back")
                self.emit(("back",))
            return
        ids = [w["id"] for w in focus]
        idx = ids.index(self.focus_id) if self.focus_id in ids else 0
        cur = focus[idx]
        if nav in ("up", "down", "tab"):
            idx = (idx - 1) % len(focus) if nav == "up" else (idx + 1) % len(focus)
            self.focus_id = focus[idx]["id"]
            self._play("ui_hover")
        elif nav in ("left", "right"):
            act = cur.get("left" if nav == "left" else "right")
            if act is not None:
                self._play("ui_click")
                self.emit(act)
        elif nav in ("confirm", "start"):
            kind = cur["kind"]
            if kind == "field":
                self.active_field = cur["id"]
                self.field_select_all = bool(self.fields.get(cur["id"]))
                return
            if kind == "slider":
                act = cur.get("right")
            elif kind == "choice":
                act = cur.get("confirm") or cur.get("right")
            else:
                act = cur.get("confirm")
            if act is not None:
                self._play("ui_click")
                self.emit(act)
        elif nav == "back":
            self._play("ui_back")
            self.emit(("back",))

    # ------------------------------------------------------------- visuals
    def _finish_frame(self, surface):
        focus = self._focusables()
        ids = [w["id"] for w in focus]
        if self.focus_id not in ids:
            self.focus_id = ids[0] if ids else None
        hit = self._hit_test(self.mouse_pos)
        new_hover = hit["id"] if hit is not None and hit.get("focusable") else None
        if new_hover != self.hover_id:
            self.hover_id = new_hover
            if new_hover is not None:
                self._play("ui_hover")
        if self.focus_id:
            w = self._find_widget(self.focus_id)
            if w is not None and self.active_field != w["id"]:
                r = w["rect"].inflate(4, 4)
                col = COL["accent"] if self.focus_id != self.hover_id else (180, 245, 255)
                pygame.draw.rect(surface, _rgba(col, 200), r, width=2, border_radius=12)
                L = 12
                c = _rgba(col, 255)
                for (x, y, dx, dy) in ((r.left, r.top, 1, 1), (r.right, r.top, -1, 1),
                                       (r.left, r.bottom, 1, -1), (r.right, r.bottom, -1, -1)):
                    pygame.draw.line(surface, c, (x, y), (x + dx * L, y), 3)
                    pygame.draw.line(surface, c, (x, y), (x, y + dy * L), 3)

    def backdrop_tint(self, surf, dark_left=False, strength=1.0):
        if dark_left:
            for i in range(0, 660, 20):
                a = int(160 * strength * (1.0 - i / 660.0) ** 1.3)
                pygame.draw.rect(surf, (5, 8, 16, a), (i, 0, 20, UI_H))
            for i in range(660, UI_W, 20):
                a = int(52 * strength * ((i - 660) / 620.0) ** 1.1)
                pygame.draw.rect(surf, (5, 8, 16, a), (i, 0, 20, UI_H))
        else:
            surf.fill((5, 8, 16, int(118 * strength)))

    def header(self, surf, title, subtitle=None, back_hint="ESC  Back"):
        self.backdrop_tint(surf)
        pygame.draw.rect(surf, _rgba((8, 13, 25), 195), (0, 0, UI_W, 84))
        pygame.draw.line(surf, _rgba(COL["accent"], 90), (0, 84), (UI_W, 84), 1)
        self.text(surf, "NEXUS", (42, 18), 26, COL["text"], True)
        self.text(surf, "STRIKE", (156, 18), 26, COL["accent"], True)
        self.text(surf, title, (300, 24), 22, COL["text"], True)
        if subtitle:
            self.text(surf, subtitle, (UI_W - 42, 20), 14, COL["muted"], False, align="right")
        self.text(surf, back_hint, (UI_W - 42, 50), 12, COL["dim"], False, align="right")

    def footer_hint(self, surf, text, right_text=None):
        y = UI_H - 34
        if text:
            self.text(surf, text, (42, y), 13, COL["dim"])
        if right_text:
            self.text(surf, right_text, (UI_W - 42, y), 13, COL["dim"], align="right")

    def _draw_qr(self, surf, data, x, y, size):
        key = (data, int(size))
        cached = self._qr_cache.get(key)
        if cached is None:
            try:
                import qrcode
                qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_L, border=2, box_size=1)
                qr.add_data(data)
                qr.make(fit=True)
                matrix = qr.get_matrix()
                n = len(matrix)
                img = pygame.Surface((size, size), pygame.SRCALPHA)
                img.fill((245, 249, 255, 255))
                cell = size / float(n)
                for r, row in enumerate(matrix):
                    for c, val in enumerate(row):
                        if val:
                            pygame.draw.rect(img, (6, 10, 20, 255),
                                             (int(c * cell), int(r * cell), int(cell) + 1, int(cell) + 1))
                pygame.draw.rect(img, (255, 255, 255, 255), (0, 0, size, size), width=2)
                cached = img
                self._qr_cache.clear()
                self._qr_cache[key] = cached
            except Exception:
                return False
        surf.blit(cached, (x, y))
        return True

    # ------------------------------------------------------- overlays
    def _draw_console(self, surface, app):
        h = 252
        y0 = UI_H - h
        pygame.draw.rect(surface, (4, 8, 16, 222), (0, y0, UI_W, h))
        pygame.draw.line(surface, COL["accent"], (0, y0), (UI_W, y0), 2)
        self.text(surface, "COMMAND CONSOLE", (48, y0 + 16), 13, COL["accent"], True)
        self.text(surface, "` or ESC closes  ·  ENTER runs  ·  type 'help' for commands",
                  (UI_W - 48, y0 + 18), 12, COL["dim"], align="right")
        lines = getattr(app, "console_lines", [])[-6:]
        ly = y0 + 42
        for line in lines:
            color = COL["muted"]
            txt = str(line)
            if txt.startswith(">"):
                color = COL["text"]
            elif txt.lower().startswith("error") or "unknown" in txt.lower():
                color = COL["bad"]
            elif txt.lower().startswith("ok") or "connected" in txt.lower():
                color = COL["good"]
            self.text(surface, txt, (48, ly), 14, color, False, mono=True)
            ly += 21
        self.field_widget(surface, "console", (48, UI_H - 54, UI_W - 96, 38), "type a command...",
                          max_len=240, focusable=False, mono=True, size=16)
        if self.active_field != "console":
            self.text(surface, "> ", (48, UI_H - 80), 15, COL["accent"], True, mono=True)

    def _draw_rebind_banner(self, surface, app):
        action = app.rebinding_action
        mode = getattr(app, "rebinding_mode", "any")
        label = dict(getattr(app, "action_labels", [])).get(action, action)
        box = pygame.Rect(320, 250, 640, 160)
        self.panel(surface, box, fill=(8, 14, 28), alpha=245, accent=COL["accent2"])
        self.text(surface, "REBINDING CONTROL", (box.centerx, box.y + 24), 14, COL["accent2"], True, align="center")
        self.text(surface, label, (box.centerx, box.y + 52), 28, COL["text"], True, align="center")
        if mode == "kb":
            hint = "Press a key or mouse button..."
        elif mode == "pad":
            hint = "Press a controller button..."
        else:
            hint = "Press a key, mouse button or controller button..."
        self.text(surface, hint, (box.centerx, box.y + 100), 16, COL["accent"], True, align="center")
        self.text(surface, "ESC cancels", (box.centerx, box.y + 128), 13, COL["dim"], align="center")
