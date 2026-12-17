#!/usr/bin/env python3
"""Developer tool: render 256x256 preview icons for every skin.

Run with a working OpenGL display (X11/XWayland), e.g.:
    SDL_VIDEODRIVER=x11 .venv/bin/python tools/generate_skin_icons.py
This is optional - skins work without icon.png (the settings screen draws a
palette placeholder), but shipped example skins include generated previews.
"""
from __future__ import annotations

import os

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import math
import sys
from pathlib import Path

import pygame
import moderngl

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from nexus.config import default_settings
from nexus.renderer import Renderer
from nexus.session import GameSession, make_match_config
from nexus.skins import list_skins, refresh_skins
from nexus.world import World


def main():
    refresh_skins()
    skins = list_skins()
    if not skins:
        print("No skins found under ./skins or ./mods/*/skins")
        return 1
    size = 512
    pygame.init()
    pygame.display.gl_set_attribute(pygame.GL_CONTEXT_MAJOR_VERSION, 3)
    pygame.display.gl_set_attribute(pygame.GL_CONTEXT_MINOR_VERSION, 1)
    pygame.display.gl_set_attribute(pygame.GL_CONTEXT_PROFILE_MASK, pygame.GL_CONTEXT_PROFILE_COMPATIBILITY)
    pygame.display.set_mode((size, size), pygame.OPENGL | pygame.DOUBLEBUF | pygame.HIDDEN)
    ctx = moderngl.create_context(require=310)
    settings = default_settings()
    settings.update(render_scale=1.0, fxaa=True, sky_detail=1, view_distance=70.0, fov=36.0)
    renderer = Renderer(ctx, (size, size), settings)
    world = World("grid")
    # Studio-style lighting for the preview icons: bright key light from the camera side
    world.theme = dict(world.theme)
    world.theme["sun_dir"] = (0.45, 0.55, -0.70)
    world.theme["sun_light"] = (1.25, 1.20, 1.22)
    world.theme["ambient"] = (0.55, 0.57, 0.68)
    world.theme["floor"] = (0.03, 0.035, 0.06)
    world.theme["floor_grid"] = (0.16, 0.22, 0.34)
    renderer.attach_world(world)
    cfg = make_match_config({**settings, "mode": "ctf", "level": "grid", "bots": 0, "timed": False})
    eye = (1.35, 1.32, -3.15)
    target = (0.0, 1.02, 0.0)
    dx, dy, dz = target[0] - eye[0], target[1] - eye[1], target[2] - eye[2]
    yaw = math.atan2(dx, -dz)
    pitch = math.asin(dy / math.sqrt(dx * dx + dy * dy + dz * dz))
    cam = {"pid": None, "pos": eye, "yaw": yaw, "pitch": pitch, "fov": 34.0, "shake": 0.0}
    try:
        from PIL import Image
    except Exception as exc:
        print("Pillow is required:", exc)
        return 1
    for skin in skins:
        session = GameSession(cfg, world, local=True, seed=1)
        p = session.add_player("Preview", is_bot=False, character=skin.name, team=0)
        p.pos[:] = (0.0, 0.0, 0.0)
        p.yaw = 0.0
        p.pitch = 0.0
        session.state = "playing"
        # give the camera a fixed target: slight tilt so the model fills the frame nicely
        renderer.render(world, [cam], session, None, settings, dt=1.0 / 60.0)
        ctx.finish()
        data = ctx.screen.read(viewport=(0, 0, size, size), components=3)
        img = Image.frombytes("RGB", (size, size), data).transpose(Image.FLIP_TOP_BOTTOM)
        # crop to a tighter square around the upper 80% of the character
        img = img.crop((46, 22, 466, 442)).resize((256, 256), Image.LANCZOS)
        out = skin.source_dir / "icon.png"
        img.save(out)
        print("icon:", out)
    pygame.quit()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
