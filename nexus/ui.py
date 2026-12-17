"""MenuUI: composes the core widget engine with menu/settings screens and HUD."""
from __future__ import annotations

import time

import pygame

from .hud import draw_hud
from .ui_core import UICore
from .ui_menus import MenusMixin
from .ui_settings import SettingsMixin


class MenuUI(MenusMixin, SettingsMixin, UICore):
    def render(self, surface, app):
        self.widgets = []
        self._t = time.time()
        self._blink = (pygame.time.get_ticks() // 450) % 2 == 0
        surface.fill((0, 0, 0, 0))
        screen = app.screen
        if screen == "playing":
            draw_hud(surface, app, self)
        elif screen == "menu":
            self._draw_main_menu(surface, app)
        elif screen == "play_setup":
            self._draw_play_setup(surface, app, hosting=False)
        elif screen == "host_setup":
            self._draw_play_setup(surface, app, hosting=True)
        elif screen == "multiplayer":
            self._draw_multiplayer(surface, app)
        elif screen == "join":
            self._draw_join(surface, app)
        elif screen == "lobby":
            self._draw_lobby(surface, app)
        elif screen == "settings":
            self._draw_settings(surface, app)
        elif screen == "about":
            self._draw_about(surface, app)
        elif screen == "paused":
            self._draw_pause(surface, app)
        elif screen == "results":
            self._draw_results(surface, app)
        if app.console_open:
            self._draw_console(surface, app)
        if getattr(app, "rebinding_action", None):
            self._draw_rebind_banner(surface, app)
        self._finish_frame(surface)
