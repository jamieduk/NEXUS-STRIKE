"""Main application: window/GL bootstrap, frame loop, actions, settings wiring."""
from __future__ import annotations

import copy
import math
import os
import sys
import time

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import pygame

from .audio import AudioManager
from .config import (ACTION_LABELS, APP_TITLE, DEFAULT_BINDINGS, DIFFICULTIES, DIFFICULTY_IDS,
                     DURATION_OPTIONS, FPS_OPTIONS, GRAPHICS_KEYS, GRAPHICS_PRESETS, LEVEL_IDS,
                     MODE_IDS, PRESET_ORDER, apply_graphics_preset, auto_graphics_environment,
                     choose_auto_preset, event_to_token, load_settings, mark_custom_graphics,
                     reset_settings, sanitise_settings, save_settings, token_label)
from .entities import EYE_HEIGHT, PlayerInput, WEAPONS
from .input import InputManager
from .match import MatchMixin
from .netcode import clean_host, get_lan_ip, ipv6_select_options
from .online import OnlineMixin
from .renderer import Renderer
from .skins import canonical_character, refresh_skins
from .ui import MenuUI
from .ui_core import COL, UI_H, UI_W
from .world import World

AUTO_PRESET_ORDER = ("auto", "low", "medium", "high", "ultra")
QUALITY_KEYS = {"render_scale", "fxaa", "particles", "sky_detail", "view_distance"}


def create_gl_display(settings, args):
    """Create a pygame OpenGL window and a ModernGL 3.1 context with fallbacks."""
    hidden = bool(getattr(args, "smoke_test", 0) or getattr(args, "screenshot", None) or getattr(args, "hidden", False))
    want_fs = bool(settings.get("fullscreen", True)) and not getattr(args, "windowed", False) and not hidden
    width = int(getattr(args, "width", 0) or 1280)
    height = int(getattr(args, "height", 0) or 720)
    size = (0, 0) if want_fs else (width, height)
    flags = pygame.OPENGL | pygame.DOUBLEBUF
    if want_fs:
        flags |= pygame.FULLSCREEN
    if hidden:
        flags |= pygame.HIDDEN
    attempts = [
        ("gl31-compat", 3, 1, pygame.GL_CONTEXT_PROFILE_COMPATIBILITY),
        ("gl31", 3, 1, 0),
        ("gl33-core", 3, 3, pygame.GL_CONTEXT_PROFILE_CORE),
        ("default", None, None, None),
    ]
    errors = []
    tried_x11_fallback = False
    for name, major, minor, profile in list(attempts):
        for rep in range(2):
            try:
                pygame.display.quit()
            except Exception:
                pass
            try:
                pygame.display.init()
            except Exception as exc:
                errors.append(f"{name}: {exc}")
                break
            try:
                if major is not None:
                    pygame.display.gl_set_attribute(pygame.GL_CONTEXT_MAJOR_VERSION, major)
                    pygame.display.gl_set_attribute(pygame.GL_CONTEXT_MINOR_VERSION, minor)
                    if profile:
                        pygame.display.gl_set_attribute(pygame.GL_CONTEXT_PROFILE_MASK, profile)
                    else:
                        pygame.display.gl_set_attribute(pygame.GL_CONTEXT_PROFILE_MASK, 0)
                vsync = 1 if settings.get("vsync", True) else 0
                try:
                    surf = pygame.display.set_mode(size, flags, vsync=vsync)
                except TypeError:
                    surf = pygame.display.set_mode(size, flags)
                import moderngl
                ctx = moderngl.create_context(require=310)
                w, h = surf.get_size()
                if w <= 0 or h <= 0:
                    raise RuntimeError("Invalid window size")
                return surf, ctx, {"attempt": name, "window_size": (w, h)}
            except Exception as exc:
                errors.append(f"{name}/{rep}: {exc}")
                if (not tried_x11_fallback and not os.environ.get("SDL_VIDEODRIVER")
                        and os.environ.get("DISPLAY") and os.environ.get("WAYLAND_DISPLAY")):
                    tried_x11_fallback = True
                    os.environ["SDL_VIDEODRIVER"] = "x11"
                    continue
                break
    raise RuntimeError("Unable to create an OpenGL 3.1 context:\n" + "\n".join(errors[-8:]))


class Game(MatchMixin, OnlineMixin):
    def __init__(self, args):
        self.args = args
        self.settings = load_settings()
        if getattr(args, "windowed", False):
            self.settings["fullscreen"] = False
        self.seed = getattr(args, "seed", None)
        self.running = True
        self._ui_dirty = True
        self._ui_anim_accum = 0.0
        self._hud_accum = 0.0
        self.app_time = 0.0
        self.frame_count = 0
        self.fps = 0.0
        try:
            pygame.mixer.pre_init(44100, -16, 2, 512)
            pygame.init()
            pygame.joystick.init()
        except Exception:
            pass
        self.screen_surface, self.ctx, disp = create_gl_display(self.settings, args)
        self.window_size = disp["window_size"]
        try:
            pygame.display.set_caption(APP_TITLE)
        except Exception:
            pass
        info = self.ctx.info
        self.gpu_renderer = str(info.get("GL_RENDERER", "Unknown"))
        self.gpu_vendor = str(info.get("GL_VENDOR", "Unknown"))
        self.gl_version = str(info.get("GL_VERSION", str(self.ctx.version_code)))
        self.auto_reason = ""
        self._init_quality_preferences()
        self.renderer = Renderer(self.ctx, self.window_size, self.settings)
        self.renderer.gpu_info = {"renderer": self.gpu_renderer, "vendor": self.gpu_vendor}
        self.audio = AudioManager(self.settings)
        self.ui = MenuUI(self._ui_sound)
        self.ui.set_window_size(*self.window_size)
        self.ui_surface = pygame.Surface((UI_W, UI_H), pygame.SRCALPHA)
        self.input = InputManager(self.settings)
        self.action_labels = ACTION_LABELS
        self.lan_ip = get_lan_ip()
        self.character_page = 0
        refresh_skins()
        self._sanitise_character_setting()
        # flow / networking state
        self.screen = "menu"
        self.settings_tab = 0
        self.return_screen = "menu"
        self.online = False
        self.connecting = False
        self.connected_online = False
        self.net = None
        self.remote = None
        self.remote_config = {}
        self.session = None
        self.world = None
        self.local_ids = []
        self.connect_ctx = None
        self.connect_name = ""
        self.connect_pin = ""
        self.connect_game_id = ""
        self.net_message = ""
        self.net_error = ""
        self.host_pid = None
        self.is_host = False
        self.invite_link = ""
        self.invite_code = ""
        self.invite_pin = ""
        self.invite_host = ""
        self.invite_port = 0
        self.invite_game_id = ""
        self.server_proc = None
        self._server_q = None
        self._server_logs = []
        self.host_server_info = None
        self._host_net_started = False
        self._disc_q = None
        self.game_started_online = False
        # transient UI / effects state
        self.results = None
        self.chat_log = []
        self.console_lines = ["Nexus Strike command console. Type 'help' for commands."]
        self.console_open = False
        self.chat_open = False
        self.killfeed = []
        self.banner_text = ""
        self.banner_color = COL["accent"]
        self.banner_until = 0.0
        self.copy_notice_until = 0.0
        self.hitmarker = 0.0
        self.hitmarker_head = False
        self.hitmarker_kill = False
        self.last_killer = {}
        self.show_scoreboard = False
        self.shake = 0.0
        self.rebinding_action = None
        self.rebinding_mode = "any"
        self.menu_worlds = {}
        self.inputs = []
        self._pending_jump = False
        self._pending_reload = False
        self._pending_switch = False
        self._pending_weapon = -1
        self.net_send_acc = 0.0
        self._force_net_send = False
        self.setup_voice()
        self.ui.reset_screen("menu", "menu_play")
        self.audio.play_music("music_menu")
        self._debug_setup()
        self._last_frame = time.perf_counter()

    # ------------------------------------------------------------ startup
    def _init_quality_preferences(self):
        s = self.settings
        preset = s.get("graphics_preset", "auto")
        if preset == "auto":
            name, reason = choose_auto_preset(self.gpu_renderer, self.gpu_vendor)
            apply_graphics_preset(s, name)
            s["graphics_preset"] = "auto"
            self.auto_reason = f"Auto-tuned ({name}): {reason}"
        elif preset in GRAPHICS_PRESETS:
            apply_graphics_preset(s, preset)
            self.auto_reason = f"Preset applied: {GRAPHICS_PRESETS[preset]['label']}"
        else:
            s["graphics_preset"] = "custom"
            self.auto_reason = "Custom graphics profile"

    def _debug_setup(self):
        args = self.args
        target = getattr(args, "test_screen", None)
        if not target:
            if getattr(args, "join", None):
                self.ui.reset_screen("join", None)
                self.ui.set_field("join_invite", args.join)
                self.ui.set_field("join_name", self.settings.get("player_name", "Striker"))
                self.ui.set_field("join_port", str(self.settings.get("online_host_port", 8765)))
                self._set_screen("join", "join", "join_connect")
                self.join_game()
            return
        if target in ("play_setup", "host_setup", "multiplayer", "join", "about", "settings"):
            self._goto_screen(target)
            if target == "settings":
                self.settings_tab = int(getattr(args, "test_tab", 0) or 0)
                self.ui.focus_id = f"tab_{self.settings_tab}"
            elif target == "join":
                self.ui.set_field("join_host", "192.168.1.20")
                self.ui.set_field("join_pin", "A7K2Q9")
        elif target == "gameplay":
            self.start_local_match()
            sim = int(getattr(args, "sim_frames", 0) or 0)
            if sim > 0 and self.session is not None:
                locals_ = self.local_humans()
                if locals_:
                    p = locals_[0]
                    for i in range(sim):
                        p.ctrl.yaw = 0.15 + 0.4 * math.sin(i * 0.015)
                        p.ctrl.pitch = -0.02
                        p.ctrl.forward = 0.55
                        p.ctrl.strafe = 0.25 * math.sin(i * 0.03)
                        p.ctrl.shoot = (i > 12)
                        self.session.update(1 / 60)
                        self.process_events(self.session.take_events())
                        if self.session.state != "playing":
                            break
                    self._ui_dirty = True
        elif target == "paused":
            self.start_local_match()
            self.pause_game()
        elif target == "results":
            self.start_local_match()
            if self.session is not None:
                self.session.target = 0
                self.session._end_on_time()
                self.process_events(self.session.take_events())
                self.show_results()
        elif target == "lobby":
            self._set_screen("lobby", "lobby", None)
            self.net_message = "Launching local server..."

    @staticmethod
    def _copy_text(text: str) -> bool:
        try:
            import tkinter as tk
            root = tk.Tk()
            root.withdraw()
            try:
                root.clipboard_clear()
                root.clipboard_append(str(text))
                root.update()
            finally:
                root.destroy()
            return True
        except Exception:
            pass
        try:
            pygame.scrap.init()
            pygame.scrap.put(pygame.SCRAP_TEXT, str(text).encode("utf-8"))
            return True
        except Exception:
            return False

    def _sanitise_character_setting(self):
        name = canonical_character(self.settings.get("character", "Default"))
        self.settings["character"] = name
        return name

    def _ui_sound(self, name):
        audio = getattr(self, "audio", None)
        if audio is not None:
            audio.play(name, volume=1.0)

    def _save_settings(self):
        try:
            self.settings = sanitise_settings(self.settings)
        except Exception:
            pass
        save_settings(self.settings)

    def _menu_world(self):
        key = self.settings.get("level", "neon")
        w = self.menu_worlds.get(key)
        if w is None:
            w = World(key)
            self.menu_worlds[key] = w
        return w

    def apply_auto_tune(self, keep_auto=True):
        name, reason = choose_auto_preset(self.gpu_renderer, self.gpu_vendor)
        apply_graphics_preset(self.settings, name)
        if keep_auto:
            self.settings["graphics_preset"] = "auto"
        self.auto_reason = f"Auto-tuned ({name}): {reason}"
        self.renderer.update_settings(self.settings)
        self._save_settings()
        self._ui_dirty = True

    # ----------------------------------------------------------- navigation
    def _prepare_fields(self, screen):
        s = self.settings
        if screen in ("play_setup", "host_setup", "settings"):
            if self.ui.active_field != "player_name":
                self.ui.set_field("player_name", s.get("player_name", "Striker"))
        if screen in ("host_setup", "settings"):
            if self.ui.active_field != "public_host":
                self.ui.set_field("public_host", s.get("public_host", ""))
        if screen in ("host_setup", "settings"):
            if self.ui.active_field != "online_port":
                self.ui.set_field("online_port", str(s.get("online_host_port", 8765)))
        if screen == "join":
            self.ui.set_field("join_invite", "")
            self.ui.set_field("join_host", "")
            self.ui.set_field("join_port", str(s.get("online_host_port", 8765)))
            self.ui.set_field("join_pin", "")
            self.ui.set_field("join_name", s.get("player_name", "Striker"))

    def _goto_screen(self, screen):
        self.net_error = ""
        self.net_message = ""
        self.audio.pause_music(False)
        if screen == "play_setup":
            self._prepare_fields(screen)
            self._set_screen("play_setup", "play_setup", "set_mode")
        elif screen == "host_setup":
            self._prepare_fields(screen)
            self._set_screen("host_setup", "host_setup", "set_mode")
        elif screen == "multiplayer":
            self._set_screen("multiplayer", "multiplayer", "mp_host")
        elif screen == "join":
            self._prepare_fields(screen)
            self._set_screen("join", "join", "join_invite")
        elif screen == "settings":
            self.return_screen = "menu"
            self.settings_tab = 0
            self._prepare_fields(screen)
            self._set_screen("settings", "settings", "tab_0")
        elif screen == "about":
            self._set_screen("about", "about", "about_back")
        elif screen == "menu":
            self.leave_to_menu()
            return
        self.audio.play_music("music_menu")
        self.input.set_mouse_capture(False)
        self._ui_dirty = True

    # ------------------------------------------------------------- events
    def _handle_events(self):
        try:
            events = pygame.event.get()
        except Exception:
            events = []
        if not events:
            return
        for e in events:
            if e.type == pygame.QUIT:
                self.running = False
                return
            self.input.on_event(e)
        if self.rebinding_action is not None:
            for e in events:
                if e.type == pygame.KEYDOWN and e.key == pygame.K_ESCAPE:
                    self.rebinding_action = None
                    self._ui_dirty = True
                    continue
                tok = event_to_token(e)
                if tok:
                    self._apply_rebind(tok)
            # The captured key/button must not immediately fire its new action.
            self.input.clear_edges()
            return
        pass_to_ui = (self.screen != "playing") or self.chat_open or self.console_open or self.ui.active_field is not None
        if not pass_to_ui:
            return
        console_kb = set()
        if self.console_open:
            console_kb = set(self.settings.get("bindings", {}).get("console", {}).get("kb", []) or [])
        for e in events:
            if self.console_open and e.type == pygame.KEYDOWN and f"k:{e.key}" in console_kb:
                # The console toggle key closes the box instead of typing itself.
                continue
            self.ui.handle_event(e)
        self._ui_dirty = True

    def _apply_rebind(self, token):
        action = self.rebinding_action
        if not action:
            return
        binds = self.settings.setdefault("bindings", copy.deepcopy(DEFAULT_BINDINGS))
        bind = binds.setdefault(action, {"kb": [], "pad": None})
        changed = False
        if token.startswith("k:") or token.startswith("m:"):
            if self.rebinding_mode in ("any", "kb"):
                for other, ob in binds.items():
                    if other != action and token in (ob.get("kb") or []):
                        ob["kb"] = [t for t in ob["kb"] if t != token]
                bind["kb"] = [token]
                changed = True
        elif token.startswith("j:"):
            if self.rebinding_mode in ("any", "pad"):
                for other, ob in binds.items():
                    if other != action and ob.get("pad") == token:
                        ob["pad"] = None
                bind["pad"] = token
                changed = True
        if changed:
            self._save_settings()
            self.audio.play("ui_click", volume=0.7)
        self.rebinding_action = None
        self._ui_dirty = True

    # ------------------------------------------------------------- actions
    def _handle_action(self, action):
        if not isinstance(action, (tuple, list)) or not action:
            return
        name = action[0]
        if name == "goto":
            self._goto_screen(action[1])
        elif name == "back":
            self._action_back()
        elif name == "adjust":
            self._adjust(action[1], int(action[2]))
        elif name == "set":
            self._set_value(action[1], action[2])
        elif name == "toggle":
            self._toggle(action[1])
        elif name == "auto_tune":
            self.apply_auto_tune()
        elif name == "set_tab":
            self.settings_tab = max(0, min(5, int(action[1])))
            if self.settings_tab in (3, 5):
                self._prepare_fields("settings")
            elif self.settings_tab == 4:
                refresh_skins()
                self._sanitise_character_setting()
            self.ui.focus_id = f"tab_{self.settings_tab}"
            self._ui_dirty = True
        elif name == "refresh_characters":
            refresh_skins()
            self._sanitise_character_setting()
            self.character_page = 0
            self._ui_dirty = True
        elif name == "char_page":
            self.character_page = max(0, int(getattr(self, "character_page", 0)) + int(action[1]))
            self._ui_dirty = True
        elif name == "rebind":
            self.rebinding_action = action[1]
            self.rebinding_mode = action[2] if len(action) > 2 else "any"
            self.input.set_mouse_capture(False)
            self._ui_dirty = True
        elif name == "reset_controls":
            self.settings["bindings"] = copy.deepcopy(DEFAULT_BINDINGS)
            self._save_settings()
            self._ui_dirty = True
        elif name == "reset_settings":
            reset_settings(self.settings)
            self._init_quality_preferences()
            self._prepare_fields("settings")
            self.audio.set_volumes()
            self.renderer.update_settings(self.settings)
            self._save_settings()
            self.ui.focus_id = "settings_back"
            self._ui_dirty = True
        elif name == "test_sound":
            self.audio.play("rifle", volume=0.85)
            self._ui_dirty = True
        elif name == "start_local":
            self.start_local_match()
        elif name == "host_game":
            self.host_game()
        elif name == "join_game":
            self.join_game()
        elif name == "start_match":
            if self.online and self.is_host and self.net is not None:
                self.net.send_start()
        elif name == "send_chat":
            ctx = action[1] if len(action) > 1 else "chat"
            wid = "chat_lobby" if ctx == "lobby" else "chat"
            text = self.ui.get_field(wid)
            self.send_chat_text(text, ctx)
            self.ui.set_field(wid, "")
            if wid == "chat":
                self.close_chat()
            else:
                self.ui.deactivate_field()
                self._ui_dirty = True
        elif name == "leave_online":
            self.leave_online(go_screen="menu")
        elif name == "copy_invite":
            if self.invite_link:
                if self._copy_text(self.invite_link):
                    self.copy_notice_until = time.time() + 1.8
                    self.net_error = ""
                else:
                    self.net_error = "Could not access the system clipboard. You can scan the QR code or type the PIN instead."
                self._ui_dirty = True
        elif name == "pause_settings":
            self.return_screen = "paused"
            self.settings_tab = 0
            self._prepare_fields("settings")
            self._set_screen("settings", "settings", "tab_0")
            self.audio.pause_music(True)
        elif name == "resume":
            self.resume_game()
        elif name == "switch_side":
            locals_ = self.local_humans()
            self._request_switch_side(locals_[0] if locals_ else None)
            self._ui_dirty = True
        elif name == "restart":
            self.restart_local()
        elif name == "leave_match":
            if self.online:
                self.leave_online(go_screen="menu")
            else:
                self.leave_to_menu()
        elif name == "rematch":
            if self.online:
                if self.is_host and self.net is not None:
                    self.net.send_start()
            else:
                self.start_local_match()
        elif name == "return_lobby":
            if self.online and self.is_host and self.net is not None:
                self.net.send_lobby()
        elif name == "quit":
            self.running = False
        elif name == "field_submit":
            self._field_submit(action[1])
        elif name == "field_cancel":
            self._field_cancel(action[1])
        # unknown actions are ignored

    def _action_back(self):
        screen = self.screen
        if screen == "settings":
            self._save_settings()
            self.renderer.update_settings(self.settings)
            if self.return_screen == "paused":
                self.return_screen = "menu"
                self._set_screen("paused", "paused", "pause_settings")
            else:
                self._goto_screen("menu")
        elif screen == "play_setup":
            self._goto_screen("menu")
        elif screen == "host_setup":
            self._goto_screen("multiplayer")
        elif screen == "join":
            if self.connecting:
                self.leave_online(go_screen="multiplayer")
            else:
                self._goto_screen("multiplayer")
        elif screen == "multiplayer":
            self._goto_screen("menu")
        elif screen == "about":
            self._goto_screen("menu")
        elif screen == "paused":
            self.resume_game()
        elif screen == "lobby":
            if self.connecting or self.online:
                self.leave_online(go_screen="multiplayer")
            else:
                self._goto_screen("menu")
        # menu and results: do nothing

    def _field_submit(self, wid):
        if wid == "player_name" or wid == "join_name":
            val = self.ui.get_field(wid).strip()[:18] or "Striker"
            self.settings["player_name"] = val
            self.ui.set_field("player_name", val)
            self.ui.set_field("join_name", val)
            self._save_settings()
            self._ui_dirty = True
        elif wid in ("join_invite", "join_host", "join_port", "join_pin"):
            if self.screen == "join" and not self.connecting and not self.discovery_active():
                self.join_game()
        elif wid == "public_host":
            val = clean_host(self.ui.get_field("public_host"))[:80]
            self.settings["public_host"] = val
            self.ui.set_field("public_host", val)
            self._save_settings()
            self._ui_dirty = True
        elif wid == "online_port":
            raw = self.ui.get_field("online_port").strip()
            try:
                port = int(raw)
                if not (1 <= port <= 65535):
                    raise ValueError
            except ValueError:
                port = int(self.settings.get("online_host_port", 8765))
            self.settings["online_host_port"] = port
            self.ui.set_field("online_port", str(port))
            self._save_settings()
            self._ui_dirty = True
        elif wid == "chat_lobby":
            text = self.ui.get_field(wid)
            self.send_chat_text(text, "lobby")
            self.ui.set_field(wid, "")
            self.ui.deactivate_field()
            self._ui_dirty = True
        elif wid == "chat":
            text = self.ui.get_field(wid)
            self.send_chat_text(text, "chat")
            self.ui.set_field(wid, "")
            self.close_chat()
            self._ui_dirty = True
        elif wid == "console":
            text = self.ui.get_field("console")
            self.ui.set_field("console", "")
            keep = self.execute_console(text)
            if self.console_open:
                if keep:
                    self.ui.activate_field("console", clear=True)
                else:
                    self.close_console()
            self._ui_dirty = True

    def _field_cancel(self, wid):
        if wid == "chat_lobby":
            self.ui.set_field(wid, "")
            self.ui.deactivate_field()
            self._ui_dirty = True
        elif wid == "chat":
            self.ui.set_field(wid, "")
            self.close_chat()
            self._ui_dirty = True
        elif wid == "console":
            self.ui.set_field("console", "")
            self.close_console()
            self._ui_dirty = True
        else:
            self.ui.deactivate_field()
            self._ui_dirty = True

    def discovery_active(self):
        return getattr(self, "_disc_q", None) is not None

    # ---------------------------------------------------------- settings
    def _graphics_changed(self):
        self.renderer.update_settings(self.settings)
        self._save_settings()

    def _apply_live_gameplay_settings(self):
        """Apply AI speed / team balance changes to an active local match immediately."""
        sess = self.session
        if sess is None or not getattr(sess, "local_mode", False):
            return
        try:
            sess.ai_speed = max(0.25, min(1.5, float(self.settings.get("ai_speed", 0.65))))
            sess.auto_balance = bool(self.settings.get("auto_balance", True))
            sess.auto_balance_time = max(3.0, min(60.0, float(self.settings.get("auto_balance_time", 10))))
        except (TypeError, ValueError):
            return
        if sess._balance_timer > sess.auto_balance_time:
            sess._balance_timer = sess.auto_balance_time
        for p in sess.players.values():
            if p.is_bot and p.brain is not None:
                p.fire_rate_mult = float(sess.diff["ai_rate"]) * sess.ai_speed
                p.brain.diff["ai_speed"] = sess.ai_speed

    def _adjust(self, key, delta):
        s = self.settings
        if key == "graphics_preset":
            order = list(AUTO_PRESET_ORDER)
            cur = s.get("graphics_preset", "auto")
            idx = order.index(cur) if cur in order else (len(order) - 1 if delta > 0 else 0)
            nxt = order[(idx + delta) % len(order)]
            if nxt == "auto":
                self.apply_auto_tune(keep_auto=True)
            else:
                apply_graphics_preset(s, nxt)
                self.auto_reason = f"Preset: {GRAPHICS_PRESETS[nxt]['label']}"
                s["graphics_preset"] = nxt
                self._graphics_changed()
            self._ui_dirty = True
            return
        changed_gfx = False
        if key == "mode":
            seq = list(MODE_IDS)
            s["mode"] = seq[(seq.index(s.get("mode", seq[0])) + delta) % len(seq)]
        elif key == "level":
            seq = list(LEVEL_IDS)
            s["level"] = seq[(seq.index(s.get("level", seq[0])) + delta) % len(seq)]
        elif key == "difficulty":
            seq = list(DIFFICULTY_IDS)
            s["difficulty"] = seq[(seq.index(s.get("difficulty", "normal")) + delta) % len(seq)]
        elif key == "duration":
            seq = list(DURATION_OPTIONS)
            cur = int(s.get("duration", 5))
            idx = seq.index(cur) if cur in seq else 2
            s["duration"] = seq[(idx + delta) % len(seq)]
        elif key == "fps_limit":
            seq = list(FPS_OPTIONS)
            cur = int(s.get("fps_limit", 60))
            idx = seq.index(cur) if cur in seq else 3
            s["fps_limit"] = seq[(idx + delta) % len(seq)]
        elif key == "bots":
            s["bots"] = max(0, min(15, int(s.get("bots", 7)) + delta))
        elif key == "local_players":
            s["local_players"] = 2 if int(s.get("local_players", 1)) == 1 else 1
        elif key == "max_players":
            s["max_players"] = max(2, min(12, int(s.get("max_players", 8)) + delta))
        elif key == "sky_detail":
            s["sky_detail"] = max(0, min(3, int(s.get("sky_detail", 1)) + delta))
            changed_gfx = True
        elif key == "render_scale":
            s["render_scale"] = round(max(0.4, min(1.0, float(s.get("render_scale", 0.8)) + delta * 0.05)), 2)
            changed_gfx = True
        elif key == "particles":
            s["particles"] = round(max(0.2, min(1.8, float(s.get("particles", 0.8)) + delta * 0.1)), 2)
            changed_gfx = True
        elif key == "view_distance":
            s["view_distance"] = max(45.0, min(140.0, float(s.get("view_distance", 75.0)) + delta * 5.0))
            changed_gfx = True
        elif key == "fov":
            s["fov"] = max(65.0, min(110.0, float(s.get("fov", 82.0)) + delta))
        elif key == "ai_speed":
            s["ai_speed"] = round(max(0.25, min(1.5, float(s.get("ai_speed", 0.65)) + delta * 0.05)), 2)
        elif key == "auto_balance_time":
            s["auto_balance_time"] = max(3, min(60, int(round(float(s.get("auto_balance_time", 10)) + delta))))
        elif key == "ctf_target":
            s["ctf_target"] = max(1, min(20, int(s.get("ctf_target", 3)) + delta))
        elif key == "online_family":
            seq = ["auto", "ipv4", "ipv6"]
            cur = str(s.get("online_family", "auto") or "auto")
            idx = seq.index(cur) if cur in seq else 0
            s["online_family"] = seq[(idx + delta) % len(seq)]
        elif key == "online_ipv6":
            opts = ipv6_select_options()
            cur = str(s.get("online_ipv6", "auto") or "auto")
            idx = opts.index(cur) if cur in opts else 0
            s["online_ipv6"] = opts[(idx + delta) % len(opts)]
        elif key in ("sensitivity", "controller_sensitivity"):
            s[key] = round(max(0.2, min(3.0, float(s.get(key, 1.0)) + delta * 0.1)), 2)
        elif key in ("master_volume", "sfx_volume", "music_volume", "voice_volume"):
            s[key] = round(max(0.0, min(1.0, float(s.get(key, 0.8)) + delta * 0.05)), 2)
            self.audio.set_volumes()
        if key in QUALITY_KEYS:
            mark_custom_graphics(s)
        self._save_settings()
        if changed_gfx:
            self._graphics_changed()
        else:
            self.renderer.update_settings(s)
        if key in ("ai_speed", "auto_balance_time"):
            self._apply_live_gameplay_settings()
        self._ui_dirty = True

    def _set_value(self, key, value):
        s = self.settings
        if key == "character":
            name = canonical_character(value)
            s["character"] = name
            self._save_settings()
            if self.session is not None and getattr(self.session, "local_mode", False):
                for p in self.local_humans():
                    p.character = name
            self._ui_dirty = True
            return
        try:
            if key == "render_scale":
                s[key] = round(max(0.4, min(1.0, float(value))), 2)
            elif key == "particles":
                s[key] = round(max(0.2, min(1.8, float(value))), 2)
            elif key == "view_distance":
                s[key] = round(max(45.0, min(140.0, float(value))), 1)
            elif key == "fov":
                s[key] = round(max(65.0, min(110.0, float(value))), 1)
            elif key == "ai_speed":
                s[key] = round(max(0.25, min(1.5, float(value))), 2)
            elif key == "auto_balance_time":
                s[key] = int(max(3, min(60, int(round(float(value))))))
            elif key == "ctf_target":
                s[key] = int(max(1, min(20, int(round(float(value))))))
            elif key in ("sensitivity", "controller_sensitivity"):
                s[key] = round(max(0.2, min(3.0, float(value))), 2)
            elif key in ("master_volume", "sfx_volume", "music_volume", "voice_volume"):
                s[key] = round(max(0.0, min(1.0, float(value))), 2)
                self.audio.set_volumes()
            else:
                return
        except (TypeError, ValueError):
            return
        if key in QUALITY_KEYS:
            mark_custom_graphics(s)
            self._graphics_changed()
        else:
            self._save_settings()
            self.renderer.update_settings(s)
        if key in ("ai_speed", "auto_balance_time"):
            self._apply_live_gameplay_settings()
        self._ui_dirty = True

    def _toggle(self, key):
        s = self.settings
        if key not in ("timed", "fxaa", "vsync", "fullscreen", "show_fps", "invert_y", "voice_enabled", "auto_balance"):
            return
        s[key] = not bool(s.get(key, False))
        if key == "fxaa":
            mark_custom_graphics(s)
        if key == "fullscreen" or key == "vsync":
            self.auto_reason = "Display mode changes (fullscreen / vsync) apply on next launch."
        self._save_settings()
        self.renderer.update_settings(s)
        if key == "voice_enabled" and not s[key] and self.voice is not None and self.voice.running:
            self.voice.close_streams()
        if key == "auto_balance":
            self._apply_live_gameplay_settings()
        self._ui_dirty = True

    # -------------------------------------------------------------- input
    def _update_input(self, dt):
        local_count = 1
        if self.screen == "playing" and not self.online:
            local_count = max(1, min(2, int(self.settings.get("local_players", 1))))
        inputs = self.input.poll(dt, local_count)
        self.inputs = inputs
        navs = self.input.take_nav()
        if self.rebinding_action is None:
            if navs:
                for nav in navs:
                    self.ui.handle_nav(nav)
                self._ui_dirty = True
            bindings = self.settings.get("bindings", {})
            if self.screen == "playing" and not self.chat_open and not self.console_open and self.ui.active_field is None:
                if self.input.action_edge_any_pad("pause", bindings):
                    self.pause_game()
                    return
            if self.console_open:
                if self.input.action_edge_any_pad("console", bindings):
                    self.close_console()
                    return
            elif self.ui.active_field is None and self.input.action_edge_any_pad("console", bindings):
                self.open_console()
            elif (self.screen == "playing" and not self.chat_open and not self.console_open
                  and self.ui.active_field is None and self.input.action_edge_any_pad("chat", bindings)):
                self.open_chat()
            if (self.screen == "playing" and not self.chat_open and not self.console_open
                    and self.ui.active_field is None):
                self._apply_switch_hotkey()
        # scoreboard (hold)
        new_sb = False
        if self.screen == "playing" and not self.chat_open and not self.console_open and self.ui.active_field is None:
            bind = self.settings.get("bindings", {}).get("scoreboard", {})
            toks = list(bind.get("kb") or [])
            if bind.get("pad"):
                toks.append(bind["pad"])
            new_sb = any(t in self.input.down for t in toks)
        if new_sb != self.show_scoreboard:
            self.show_scoreboard = new_sb
            self._ui_dirty = True

    def _apply_switch_hotkey(self):
        bind = self.settings.get("bindings", {}).get("switch_team")
        if not bind:
            return
        kb_hit = any(tok in self.input.edges for tok in (bind.get("kb") or []))
        pad_tok = bind.get("pad")
        pad_hit = bool(pad_tok and pad_tok in self.input.edges)
        if not (kb_hit or pad_hit):
            return
        locals_ = self.local_humans()
        if not locals_:
            return
        if self.online or len(locals_) < 2:
            self._request_switch_side(locals_[0])
        else:
            if kb_hit:
                self._request_switch_side(locals_[0])
            if pad_hit:
                self._request_switch_side(locals_[1] if len(locals_) > 1 else locals_[0])

    # ------------------------------------------------------------- update
    def _update(self, dt):
        self.app_time += dt
        self._update_input(dt)
        for action in self.ui.pop_actions():
            self._handle_action(action)
        if self.online or self.connecting or self.server_proc is not None or self._server_q is not None or self._disc_q is not None:
            self.update_online(dt)
        if self.screen == "playing":
            if self.online and self.remote is not None:
                self._update_online_playing(dt)
            elif self.session is not None:
                self._update_local_playing(dt)
        self._update_voice(dt)
        # transient timers
        if self.hitmarker > 0.0:
            self.hitmarker = max(0.0, self.hitmarker - dt * 2.8)
            self._ui_dirty = True
        if self.shake > 0.0:
            self.shake = max(0.0, self.shake - dt * 3.8)
        if self.banner_text and time.time() > self.banner_until:
            self.banner_text = ""
            self._ui_dirty = True
        now = time.time()
        if self.killfeed and now - self.killfeed[0].get("t", 0) > 8.0:
            self.killfeed = [e for e in self.killfeed if now - e.get("t", 0) <= 8.0]
        if self.screen == "playing":
            self._hud_accum += dt
            if self._hud_accum >= 0.10:
                self._hud_accum = 0.0
                self._ui_dirty = True
        self._ui_anim_accum += dt
        instant = self.input and (self.input.edges or self.ui.active_field is not None)
        if instant and not self._ui_dirty:
            self._ui_dirty = True
        # fps estimate
        if dt > 0:
            inst = 1.0 / dt
            self.fps = inst if self.fps <= 0 else self.fps * 0.92 + inst * 0.08

    def _update_local_playing(self, dt):
        if self.session is None:
            return
        if self.console_open or self.chat_open:
            return  # local matches pause while typing in chat or the console
        locals_ = self.local_humans()
        for i, p in enumerate(locals_[: len(self.inputs)]):
            p.ctrl.copy_from(self.inputs[i])
        if self.session.state == "playing":
            self.session.update(dt)
            events = self.session.take_events()
            if events:
                self.process_events(events)
            if self.session.state == "ended" and self.screen == "playing":
                self.show_results()

    def _update_online_playing(self, dt):
        remote = self.remote
        if remote is None:
            return
        remote.interpolate_remote(dt)
        for p in remote.players.values():
            if p.hit_flash > 0.0:
                p.hit_flash = max(0.0, p.hit_flash - dt * 3.0)
        local_id = self.local_ids[0] if self.local_ids else None
        lp = remote.players.get(local_id) if local_id else None
        cur = PlayerInput()
        if lp is not None:
            cur.yaw = float(lp.yaw)
            cur.pitch = float(lp.pitch)
        unlocked = (not self.chat_open and not self.console_open and self.ui.active_field is None
                    and self.inputs and self.screen == "playing")
        if unlocked:
            cur = self.inputs[0]
        self.send_online_input(dt, cur, locked=not unlocked)

    # ------------------------------------------------------------- render
    def _build_cams(self, session, world):
        use_match = (self.screen in ("playing", "paused", "results") and session is not None
                     and self.local_humans())
        if use_match:
            cams = []
            for p in self.local_humans()[:2]:
                if p.alive:
                    eye = (float(p.pos[0]), float(p.pos[1]) + EYE_HEIGHT, float(p.pos[2]))
                    pitch = float(p.pitch)
                else:
                    eye = (float(p.pos[0]), float(p.pos[1]) + 0.7, float(p.pos[2]))
                    pitch = -0.22
                cams.append({"pid": p.pid, "pos": eye, "yaw": float(p.yaw), "pitch": pitch,
                             "fov": float(self.settings.get("fov", 82.0)), "shake": self.shake})
            return cams, True
        t = self.app_time
        angle = t * 0.05
        radius = 25.5
        height = 8.8 + 0.8 * math.sin(t * 0.17)
        eye = (math.sin(angle) * radius, height, math.cos(angle) * radius)
        target = (0.0, 2.2, 0.0)
        dx, dy, dz = target[0] - eye[0], target[1] - eye[1], target[2] - eye[2]
        norm = math.sqrt(dx * dx + dy * dy + dz * dz) or 1.0
        yaw = math.atan2(dx, -dz)
        pitch = math.asin(max(-1.0, min(1.0, dy / norm)))
        return [{"pid": None, "pos": eye, "yaw": yaw, "pitch": pitch, "fov": 62.0, "shake": 0.0}], False

    def _render(self, dt):
        session = None
        match_view = (self.screen in ("playing", "paused", "results") and self.session is not None
                      and self.world is not None)
        if match_view:
            world = self.world
            session = self.session
        else:
            if self.online and self.remote is not None and self.world is not None:
                world = self.world
            else:
                world = self._menu_world()
        cams, _ = self._build_cams(session, world)
        # UI redraw / upload caching
        animated = False
        if self.ui.active_field is not None or self.chat_open or self.console_open or self.hitmarker > 0.0:
            animated = True
        if self.banner_text and time.time() < self.banner_until:
            animated = True
        redraw = self._ui_dirty or (animated and self._ui_anim_accum >= 0.06)
        upload = False
        if redraw:
            prev_focus, prev_hover = self.ui.focus_id, self.ui.hover_id
            self.ui.render(self.ui_surface, self)
            self._ui_dirty = False
            self._ui_anim_accum = 0.0
            upload = True
            if self.ui.focus_id != prev_focus or self.ui.hover_id != prev_hover:
                self._ui_dirty = True
        self.renderer.render(world, cams, session, self.ui_surface, self.settings, dt=dt, ui_upload=upload)

    # --------------------------------------------------------------- loop
    def run(self):
        smoke_frames = int(getattr(self.args, "smoke_test", 0) or 0)
        frames = 0
        times = []
        start = time.perf_counter()
        last = start
        while self.running:
            now = time.perf_counter()
            dt = min(0.05, max(0.001, now - last))
            last = now
            self._handle_events()
            if not self.running:
                break
            self._update(dt)
            if not self.running:
                break
            self._render(dt)
            try:
                pygame.display.flip()
            except Exception:
                pass
            elapsed = time.perf_counter() - now
            times.append(elapsed)
            self.frame_count += 1
            frames += 1
            if smoke_frames and frames >= smoke_frames:
                break
            if not smoke_frames:
                limit = int(self.settings.get("fps_limit", 0) or 0)
                if limit > 0:
                    target = 1.0 / limit
                    rem = target - (time.perf_counter() - now)
                    if rem > 0.0005:
                        time.sleep(rem)
        if getattr(self.args, "screenshot", None):
            self._save_screenshot(self.args.screenshot)
        if smoke_frames:
            total = time.perf_counter() - start
            avg = sum(times) / max(1, len(times))
            print(f"[smoke] screen={self.screen} frames={frames} total={total:.2f}s avg={avg * 1000:.2f}ms (~{1.0 / avg if avg > 0 else 0:.1f} fps) "
                  f"gpu={self.gpu_renderer} preset={self.settings.get('graphics_preset')} scale={self.settings.get('render_scale')} "
                  f"fxaa={self.settings.get('fxaa')} sky={self.settings.get('sky_detail')}", flush=True)
        self.shutdown()

    def _save_screenshot(self, path):
        try:
            self.ctx.finish()
            w, h = self.window_size
            data = self.ctx.screen.read(viewport=(0, 0, w, h), components=3)
            from PIL import Image
            img = Image.frombytes("RGB", (w, h), data).transpose(Image.FLIP_TOP_BOTTOM)
            img.save(path)
            print(f"[screenshot] saved {path} ({w}x{h})", flush=True)
        except Exception as exc:
            print(f"[screenshot] failed: {exc}", file=sys.stderr, flush=True)

    def shutdown(self):
        try:
            self._save_settings()
        except Exception:
            pass
        try:
            self._disconnect_silent()
        except Exception:
            pass
        try:
            if self.voice is not None:
                self.voice.close()
        except Exception:
            pass
        try:
            self.audio.stop_music()
        except Exception:
            pass
        try:
            pygame.quit()
        except Exception:
            pass
