#!/usr/bin/env python3
"""NEXUS STRIKE entry point."""
from __future__ import annotations

import os

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import argparse
import sys


def build_parser():
    p = argparse.ArgumentParser(prog="nexus-strike",
                                description="NEXUS STRIKE - 3D ModernGL arena shooter")
    p.add_argument("--windowed", action="store_true", help="start in a 1280x720 window instead of fullscreen")
    p.add_argument("--width", type=int, default=0, help="window width for --windowed")
    p.add_argument("--height", type=int, default=0, help="window height for --windowed")
    p.add_argument("--join", default="", metavar="INVITE", help="join a game on launch using an invite link or code")
    p.add_argument("--seed", type=int, default=None, help="random seed for local matches")
    p.add_argument("--config-dir", default="", help="override the settings/config directory")
    p.add_argument("--smoke-test", nargs="?", const=60, type=int, default=0, metavar="FRAMES",
                   help="render N frames headlessly then exit (for benchmarking)")
    p.add_argument("--screenshot", default="", metavar="PATH", help="save the final frame to a PNG")
    p.add_argument("--test-screen", default="",
                   choices=["", "menu", "play_setup", "host_setup", "multiplayer", "join", "settings",
                            "about", "gameplay", "paused", "results", "lobby"],
                   help="jump to a screen at launch (debug / screenshots)")
    p.add_argument("--test-tab", type=int, default=0, help="settings tab for --test-screen settings")
    p.add_argument("--sim-frames", type=int, default=0, help="simulate N local gameplay ticks before rendering")
    p.add_argument("--hidden", action="store_true", help="create a hidden GL window")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    if args.config_dir:
        os.environ["NEXUS_STRIKE_HOME"] = args.config_dir
    if args.screenshot and not args.smoke_test:
        args.smoke_test = 24
    try:
        from nexus.game import Game
    except Exception as exc:
        print("Failed to import game modules:", exc, file=sys.stderr)
        print("Run ./start.sh (it creates a venv and installs requirements) or see README.md.", file=sys.stderr)
        return 1
    try:
        game = Game(args)
    except Exception as exc:
        print("NEXUS STRIKE could not start:", exc, file=sys.stderr)
        return 1
    try:
        game.run()
    except KeyboardInterrupt:
        try:
            game.shutdown()
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
