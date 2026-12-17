"""Sound effects + music playback for NEXUS STRIKE."""
from __future__ import annotations

import math
from pathlib import Path

import pygame

AUDIO_DIR = Path(__file__).resolve().parent.parent / "assets" / "audio"

SFX_NAMES = (
    "rifle", "rifle_enemy", "shotgun", "reload", "hit", "headshot", "hurt",
    "death", "pickup", "switch", "jump", "footstep", "flag_taken",
    "flag_captured", "point", "wave", "ui_click", "ui_hover", "ui_back",
    "voice_on", "victory", "defeat", "explosion", "respawn",
)

MUSIC_NAMES = ("music_menu", "music_battle")

BASE_GAIN = {
    "rifle": 0.55,
    "rifle_enemy": 0.46,
    "shotgun": 0.62,
    "reload": 0.5,
    "hit": 0.5,
    "headshot": 0.6,
    "hurt": 0.62,
    "death": 0.55,
    "pickup": 0.5,
    "switch": 0.4,
    "jump": 0.32,
    "footstep": 0.22,
    "flag_taken": 0.55,
    "flag_captured": 0.65,
    "point": 0.55,
    "wave": 0.6,
    "ui_click": 0.45,
    "ui_hover": 0.25,
    "ui_back": 0.4,
    "voice_on": 0.4,
    "victory": 0.65,
    "defeat": 0.65,
    "explosion": 0.55,
    "respawn": 0.5,
}


class AudioManager:
    def __init__(self, settings: dict):
        self.settings = settings
        self.ok = False
        self.sounds: dict[str, pygame.mixer.Sound] = {}
        self.music: dict[str, pygame.mixer.Sound] = {}
        self.music_channel = None
        self.current_music = None
        self.muted = False
        self._last_played: dict[str, int] = {}
        self.ui_channel = None
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init(frequency=44100, size=-16, channels=2, buffer=512)
            pygame.mixer.set_num_channels(32)
            pygame.mixer.set_reserved(2)
            self.ui_channel = pygame.mixer.Channel(0)
            self.music_channel = pygame.mixer.Channel(1)
            self.ok = True
        except Exception:
            self.ok = False
            return
        for name in SFX_NAMES:
            p = AUDIO_DIR / f"{name}.wav"
            if p.exists():
                try:
                    self.sounds[name] = pygame.mixer.Sound(str(p))
                except Exception:
                    pass
        for name in MUSIC_NAMES:
            p = AUDIO_DIR / f"{name}.wav"
            if p.exists():
                try:
                    self.music[name] = pygame.mixer.Sound(str(p))
                except Exception:
                    pass

    def set_volumes(self) -> None:
        if not self.ok:
            return
        if self.music_channel is not None:
            self.music_channel.set_volume(self._music_volume())

    def _master(self):
        return 0.0 if self.muted else float(self.settings.get("master_volume", 0.8))

    def _sfx_volume(self):
        return self._master() * float(self.settings.get("sfx_volume", 0.9))

    def _music_volume(self):
        return self._master() * float(self.settings.get("music_volume", 0.45)) * 0.7

    def play(self, name: str, volume: float = 1.0, pos=None, listener=None, min_interval_ms: int = 0):
        if not self.ok:
            return
        sound = self.sounds.get(name)
        if sound is None:
            return
        now = pygame.time.get_ticks()
        if min_interval_ms and now - self._last_played.get(name, -99999) < min_interval_ms:
            return
        self._last_played[name] = now
        gain = BASE_GAIN.get(name, 0.5) * self._sfx_volume() * volume
        left = right = gain
        atten = 1.0
        if pos is not None and listener is not None:
            dx = float(pos[0] - listener.pos[0])
            dz = float(pos[2] - listener.pos[2])
            dy = float(pos[1] - (listener.pos[1] + 1.5))
            dist = math.sqrt(dx * dx + dy * dy + dz * dz)
            max_dist = 48.0
            atten = max(0.0, min(1.0, 1.18 - dist / max_dist))
            if atten <= 0.01:
                return
            yaw = float(getattr(listener, "yaw", 0.0))
            rx, rz = math.cos(yaw), math.sin(yaw)
            if dist > 0.05:
                pan = (dx * rx + dz * rz) / max(dist, 0.001)
            else:
                pan = 0.0
            pan = max(-1.0, min(1.0, pan)) * 0.72
            left = gain * atten * (1.0 - pan)
            right = gain * atten * (1.0 + pan)
        else:
            left = right = gain
        if pos is None and name == "ui_hover":
            if self.ui_channel is not None:
                self.ui_channel.set_volume(left, right)
                self.ui_channel.play(sound)
                return
        try:
            ch = pygame.mixer.find_channel(True)
            if ch is not None:
                ch.set_volume(max(0.0, min(1.0, left)), max(0.0, min(1.0, right)))
                ch.play(sound)
        except Exception:
            pass

    def play_music(self, track: str):
        if not self.ok or self.music_channel is None:
            return
        if self.current_music == track:
            self.set_volumes()
            return
        self.current_music = track
        self.music_channel.stop()
        snd = self.music.get(track)
        if snd is not None:
            try:
                self.music_channel.set_volume(self._music_volume())
                self.music_channel.play(snd, loops=-1, fade_ms=700)
            except Exception:
                pass

    def stop_music(self):
        if self.ok and self.music_channel is not None:
            self.music_channel.fadeout(400)
        self.current_music = None

    def pause_music(self, paused: bool):
        if not self.ok or self.music_channel is None:
            return
        if paused:
            self.music_channel.set_volume(self._music_volume() * 0.35)
        else:
            self.music_channel.set_volume(self._music_volume())
