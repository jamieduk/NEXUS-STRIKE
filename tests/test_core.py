"""Headless tests for NEXUS STRIKE core logic (no GL display required)."""
from __future__ import annotations

import math
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("NEXUS_STRIKE_HOME", "/tmp/nexus_strike_test_config")
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from nexus.config import (DEFAULT_BINDINGS, GRAPHICS_PRESETS, LEVEL_IDS, MODE_IDS,
                          apply_graphics_preset, choose_auto_preset, default_settings,
                          sanitise_settings, score_target)
from nexus.entities import WEAPONS, PlayerInput
from nexus.netcode import decode_invite, encode_invite, invite_link, make_pin
from nexus.session import GameSession, make_match_config
from nexus.skins import (canonical_character, get_skin, list_skins, refresh_skins,
                         skin_exists)
from nexus.world import World

AUDIO_DIR = ROOT / "assets" / "audio"


def make_session(mode="deathmatch", level="neon", bots=3, local=1, timed=False, difficulty="normal", seed=7):
    s = default_settings()
    s.update(mode=mode, level=level, bots=bots, local_players=local, timed=timed,
             duration=1, difficulty=difficulty)
    world = World(level)
    sess = GameSession(make_match_config(s), world, local=True, seed=seed)
    p1 = sess.add_local_player("Tester", team=0)
    p2 = sess.add_local_player("Player2", team=0) if local == 2 else None
    sess.start_match()
    return sess, world, p1, p2


def step(sess, seconds=1.0, keep_events=False):
    events = []
    for _ in range(int(seconds * 60)):
        if sess.state != "playing":
            break
        sess.update(1 / 60)
        events += sess.take_events()
    return events


class ConfigTests(unittest.TestCase):
    def test_defaults_and_sanitise(self):
        s = default_settings()
        self.assertIn(s["mode"], MODE_IDS)
        self.assertIn("forward", s["bindings"])
        self.assertIn("pad", s["bindings"]["jump"])
        s["render_scale"] = 99
        s["fov"] = -5
        s["mode"] = "bogus"
        s["player_name"] = "   "
        s = sanitise_settings(s)
        self.assertLessEqual(s["render_scale"], 1.0)
        self.assertGreaterEqual(s["fov"], 65.0)
        self.assertEqual(s["mode"], "deathmatch")
        self.assertEqual(s["player_name"], "Striker")

    def test_presets_and_auto_detect(self):
        s = default_settings()
        apply_graphics_preset(s, "low")
        self.assertEqual(s["render_scale"], GRAPHICS_PRESETS["low"]["render_scale"])
        self.assertFalse(s["fxaa"])
        apply_graphics_preset(s, "ultra")
        self.assertTrue(s["fxaa"])
        name, reason = choose_auto_preset("V3D 7.1.10.2", "Broadcom")
        self.assertIn(name, ("low", "medium", "high", "ultra"))
        self.assertTrue(reason)
        name2, _ = choose_auto_preset("llvmpipe (LLVM 15)", "Mesa")
        self.assertEqual(name2, "low")

    def test_score_targets_exist_for_all_modes(self):
        for mode in MODE_IDS:
            self.assertGreater(score_target(mode, "normal"), 0)


class WorldTests(unittest.TestCase):
    def test_all_levels_have_spawns_and_points(self):
        for level_id in LEVEL_IDS:
            w = World(level_id)
            self.assertGreaterEqual(len(w.spawns["blue"]), 1)
            self.assertGreaterEqual(len(w.spawns["red"]), 1)
            self.assertGreaterEqual(len(w.spawns["ffa"]), 4)
            self.assertGreaterEqual(len(w.waypoints), 8)
            self.assertEqual(len(w.control_points), 3)
            self.assertIn("blue", w.flag_bases)
            self.assertIn("red", w.flag_bases)
            # flag bases and control points must be clear for players
            for base in w.flag_bases.values():
                self.assertTrue(w.is_free(base[0], base[2], 0.5, 1.8), level_id)
            for pt in w.control_points:
                self.assertTrue(w.is_free(pt["pos"][0], pt["pos"][2], 0.6, 1.8), level_id)

    def test_raycast_hits_wall_and_misses_open_sky(self):
        w = World("neon")
        t, n, box = w.raycast((0, 1.5, 0), (0, 1, 0), 100)
        self.assertIsNone(box)
        t, n, box = w.raycast((0, 1.5, 0), (0, 0, 1), 100)
        self.assertIsNotNone(box)
        self.assertGreater(t, 20)
        self.assertLess(t, 30)
        self.assertIsNotNone(n)
        # ray across the arena must hit level geometry before the far wall
        t2, n2, box2 = w.raycast((0.0, 1.0, 0.0), (1, 0, 0), 40)
        self.assertIsNotNone(box2)
        self.assertLess(t2, 29.0)

    def test_spawn_clearance(self):
        for level_id in LEVEL_IDS:
            w = World(level_id)
            for team in ("blue", "red"):
                for s in w.spawns[team]:
                    self.assertTrue(w.is_free(s[0], s[2], 0.35, 1.8), (level_id, team, s))


class InviteTests(unittest.TestCase):
    def test_invite_round_trip(self):
        pin = make_pin()
        self.assertEqual(len(pin), 6)
        token = encode_invite("192.168.1.42", 8765, "AB12CD", pin)
        link = invite_link(token)
        info = decode_invite(link)
        self.assertEqual(info, {"host": "192.168.1.42", "port": 8765, "game_id": "AB12CD", "pin": pin})
        self.assertEqual(decode_invite("garbage"), None)
        self.assertEqual(decode_invite(token + "."), info)


class SessionTests(unittest.TestCase):
    def test_simulation_runs_in_every_mode(self):
        for mode in MODE_IDS:
            sess, world, p1, _ = make_session(mode=mode, bots=3, seed=11)
            self.assertEqual(sess.state, "playing")
            self.assertGreaterEqual(len(sess.players), 2)
            events = step(sess, 1.5)
            self.assertTrue(events)
        # all arenas simulate without crashing
        for level_id in LEVEL_IDS:
            sess, world, p1, _ = make_session(level=level_id, bots=2, seed=3)
            step(sess, 0.8)
            self.assertIsNotNone(sess.snapshot())

    def test_movement_and_collision(self):
        sess, world, p1, _ = make_session(mode="deathmatch", bots=0, seed=5)
        # remove bots so player can be tested alone
        for pid in [pid for pid, p in sess.players.items() if p.is_bot]:
            sess.players.pop(pid, None)
        p = p1
        p.pos[:] = (0.0, 0.0, 25.0)
        p.yaw = 0.0
        p.ctrl.yaw = 0.0
        p.ctrl.pitch = 0.0
        p.ctrl.forward = 1.0
        start = p.pos.copy()
        for _ in range(30):
            p.ctrl.yaw = 0.0
            p.ctrl.forward = 1.0
            p.ctrl.shoot = False
            sess.update(1 / 60)
            sess.take_events()
        self.assertLess(float(p.pos[2]), float(start[2]) - 1.0)  # moved toward -Z
        self.assertAlmostEqual(float(p.pos[1]), 0.0, places=2)  # stayed on ground

    def test_shooting_damages_target_and_kill_ends_match(self):
        s = default_settings()
        s.update(mode="deathmatch", level="neon", bots=0, timed=False)
        world = World("neon")
        sess = GameSession(make_match_config(s), world, local=True, seed=1)
        p1 = sess.add_local_player("Shooter", team=0)
        p2 = sess.add_local_player("Target", team=0)
        sess.start_match()
        for pid in [pid for pid, p in sess.players.items() if p.is_bot]:
            sess.players.pop(pid, None)
        p1.pos[:] = (0.0, 0.0, 0.0)
        p2.pos[:] = (0.0, 0.0, -6.0)
        p1.yaw = 0.0
        p2.invuln = 0.0
        p1.invuln = 0.0
        # disable shield on target and shoot until dead
        events = []
        for _ in range(120):
            p1.ctrl.yaw = 0.0
            p1.ctrl.shoot = True
            sess.update(1 / 60)
            events += sess.take_events()
            if not p2.alive:
                break
        self.assertFalse(p2.alive)
        self.assertTrue(any(e["kind"] == "kill" for e in events))
        self.assertGreaterEqual(p1.kills, 1)
        # target respawns after timer
        step(sess, 4.0)
        self.assertTrue(p2.alive)

    def test_ctf_pickup_and_capture(self):
        s = default_settings()
        s.update(mode="ctf", level="neon", bots=0, timed=False)
        world = World("neon")
        sess = GameSession(make_match_config(s), world, local=True, seed=2)
        p1 = sess.add_local_player("Runner", team=0)
        p2 = sess.add_local_player("Defender", team=1)
        sess.start_match()
        for pid in [pid for pid, p in sess.players.items() if p.is_bot]:
            sess.players.pop(pid, None)
        # hold defender far away
        p2.pos[:] = (24.0, 0.0, 24.0)
        p2.alive = True
        # move runner onto the red flag
        red_flag = sess.flags[1]
        p1.pos[:] = (float(red_flag.pos[0]), 0.0, float(red_flag.pos[2]))
        p1.invuln = 0.0
        p2.invuln = 0.0
        sess.update(1 / 60)
        self.assertEqual(red_flag.state, "carried")
        self.assertEqual(red_flag.carrier, p1.pid)
        # now move runner to own base while enemy flag state is not carried
        base = sess.world.flag_bases["blue"]
        p1.pos[:] = (float(base[0]), 0.0, float(base[2]))
        for _ in range(5):
            p1.pos[:] = (float(base[0]), 0.0, float(base[2]))
            sess.update(1 / 60)
            sess.take_events()
            if sess.team_scores[0] >= 1:
                break
        self.assertGreaterEqual(sess.team_scores[0], 1)
        self.assertEqual(red_flag.state, "home")
        self.assertGreaterEqual(p1.captures, 1)

    def test_domination_capture_and_scoring(self):
        s = default_settings()
        s.update(mode="domination", level="neon", bots=0, timed=False)
        world = World("neon")
        sess = GameSession(make_match_config(s), world, local=True, seed=2)
        p1 = sess.add_local_player("Captain", team=0)
        sess.start_match()
        for pid in [pid for pid, p in sess.players.items() if p.is_bot]:
            sess.players.pop(pid, None)
        pt = sess.points[1]
        p1.invuln = 0.0
        for _ in range(int(3.3 * 60)):
            p1.pos[:] = (float(pt.pos[0]), 0.0, float(pt.pos[2]))
            p1.alive = True
            sess.update(1 / 60)
            sess.take_events()
            if pt.owner == 0:
                break
        self.assertEqual(pt.owner, 0)
        p1.pos[:] = (24.0, 0.0, 24.0)
        for _ in range(130):
            sess.update(1 / 60)
            sess.take_events()
        self.assertGreaterEqual(sess.team_scores[0], 1)

    def test_team_deathmatch_scores_and_friendly_fire(self):
        s = default_settings()
        s.update(mode="team_deathmatch", level="neon", bots=0, timed=False)
        world = World("neon")
        sess = GameSession(make_match_config(s), world, local=True, seed=2)
        p1 = sess.add_local_player("Blue", team=0)
        sess.start_match()
        for pid in [pid for pid, p in sess.players.items() if p.is_bot]:
            sess.players.pop(pid, None)
        p1.pos[:] = (0.0, 0.0, 0.0)
        p1.yaw = 0.0
        ally = sess.add_player("Ally", is_bot=False, team=0)
        enemy = sess.add_player("Enemy", is_bot=False, team=1)
        ally.pos[:] = (0.0, 0.0, -5.0)
        enemy.pos[:] = (0.0, 0.0, -9.0)
        for q in (p1, ally, enemy):
            q.invuln = 0.0
            q.alive = True
        # friend doesn't hurt teammate (ally is closest, directly in the line of fire)
        p1.ctrl.yaw = 0.0
        p1.ctrl.shoot = True
        sess.update(1 / 60)
        sess.take_events()
        self.assertAlmostEqual(ally.health, ally.max_health)
        # remove the ally and shoot the enemy: team score increases
        ally.pos[:] = (20.0, 0.0, 20.0)
        p1.ammo[0] = 30
        p1.reload_t = 0.0
        p1.shoot_cd = 0.0
        p1.ctrl.shoot = False
        for _ in range(90):
            p1.ctrl.shoot = True
            sess.update(1 / 60)
            sess.take_events()
            if not enemy.alive:
                break
        self.assertFalse(enemy.alive)
        self.assertGreaterEqual(sess.team_scores[0], 1)
        self.assertGreaterEqual(sess.team_scores[1], 0)
        self.assertEqual(sess.state, "playing")
        sess.team_scores[1] = sess.target
        sess._check_match_end()
        self.assertEqual(sess.state, "ended")
        self.assertEqual(sess.winner["team"], 1)
        res = sess.results()
        self.assertEqual(res["mode"], "team_deathmatch")

    def test_ctf_target_setting_controls_captures_to_win(self):
        s = default_settings()
        s.update(mode="ctf", level="neon", bots=0, timed=False, ctf_target=5)
        cfg = make_match_config(s)
        self.assertEqual(cfg["ctf_target"], 5)
        self.assertEqual(cfg["score_limit"], 5)
        sess = GameSession(cfg, World("neon"), local=True, seed=2)
        p1 = sess.add_local_player("Runner", team=0)
        sess.start_match()
        for pid in [pid for pid, p in sess.players.items() if p.is_bot]:
            sess.players.pop(pid, None)
        self.assertEqual(sess.target, 5)
        sess.team_scores[0] = 4
        sess._check_match_end()
        self.assertEqual(sess.state, "playing")
        sess.team_scores[0] = 5
        sess._check_match_end()
        self.assertEqual(sess.state, "ended")
        self.assertEqual(sess.winner["team"], 0)
        self.assertEqual(sess.results()["target"], 5)
        # other modes ignore ctf_target
        s2 = default_settings()
        s2.update(mode="deathmatch", bots=0, timed=False, ctf_target=9, difficulty="normal")
        cfg2 = make_match_config(s2)
        self.assertEqual(cfg2["score_limit"], score_target("deathmatch", "normal"))
        # config carried into remote snapshots
        snap = sess.snapshot(include_events=False)
        remote = GameSession(cfg, World("neon"), local=False, seed=None)
        remote.load_snapshot(snap, local_ids=[p1.pid])
        self.assertEqual(remote.target, 5)

    def test_switch_side_auto_balance_and_timer(self):
        s = default_settings()
        s.update(mode="team_deathmatch", level="neon", bots=3, timed=False,
                 auto_balance=True, auto_balance_time=3, score_limit=9999)
        sess = GameSession(make_match_config(s), World("neon"), local=True, seed=4)
        p1 = sess.add_local_player("Switcher", team=0)
        sess.start_match()
        sess.target = 9999
        counts = lambda: {t: sum(1 for p in sess.players.values() if p.team == t) for t in (0, 1)}
        self.assertLessEqual(abs(counts()[0] - counts()[1]), 1)
        self.assertEqual(p1.team, 0)
        old_z = float(p1.pos[2])
        self.assertTrue(sess.switch_player_team(p1.pid))
        self.assertEqual(p1.team, 1)
        self.assertGreaterEqual(p1.invuln, 1.9)
        self.assertLess(float(p1.pos[2]), old_z)  # relocated to Red's spawn side
        events = sess.take_events()
        self.assertTrue(any(e["kind"] == "switch_team" and e["team"] == 1 for e in events))
        self.assertEqual(abs(counts()[0] - counts()[1]), 2)
        # after the configured interval a bot is moved to rebalance (the human stays on their chosen side)
        auto_seen = False
        for _ in range(int(3.4 * 60)):
            sess.update(1 / 60)
            for e in sess.take_events():
                if e["kind"] == "auto_balance":
                    auto_seen = True
            if auto_seen:
                break
        self.assertTrue(auto_seen)
        self.assertLessEqual(abs(counts()[0] - counts()[1]), 1)
        self.assertEqual(p1.team, 1)
        self.assertNotIn(p1.pid, [e.get("pid") for e in sess.events if e.get("kind") == "switch_team"])

    def test_auto_balance_can_be_disabled(self):
        s = default_settings()
        s.update(mode="team_deathmatch", level="neon", bots=3, timed=False,
                 auto_balance=False, auto_balance_time=3, score_limit=9999)
        sess = GameSession(make_match_config(s), World("neon"), local=True, seed=4)
        p1 = sess.add_local_player("Switcher", team=0)
        sess.start_match()
        sess.target = 9999
        sess.switch_player_team(p1.pid)
        sess.take_events()
        before = {t: sum(1 for p in sess.players.values() if p.team == t) for t in (0, 1)}
        auto_seen = False
        for _ in range(int(3.4 * 60)):
            sess.update(1 / 60)
            for e in sess.take_events():
                if e["kind"] == "auto_balance":
                    auto_seen = True
        after = {t: sum(1 for p in sess.players.values() if p.team == t) for t in (0, 1)}
        self.assertFalse(auto_seen)
        self.assertEqual(before, after)
        self.assertEqual(p1.team, 1)

    def test_switch_side_drops_ctf_flag_only_in_pvp_team_modes(self):
        s = default_settings()
        s.update(mode="ctf", level="neon", bots=0, timed=False)
        sess = GameSession(make_match_config(s), World("neon"), local=True, seed=1)
        a = sess.add_local_player("Runner", team=0)
        b = sess.add_local_player("Defender", team=1)
        sess.start_match()
        for pid in [pid for pid, p in sess.players.items() if p.is_bot]:
            sess.players.pop(pid, None)
        red = sess.flags[1]
        a.pos[:] = (float(red.pos[0]), 0.0, float(red.pos[2]))
        sess.update(1 / 60)
        self.assertEqual(red.state, "carried")
        self.assertTrue(sess.switch_player_team(a.pid))
        self.assertEqual(red.state, "dropped")
        self.assertIsNone(red.carrier)
        self.assertEqual(a.team, 1)
        # FFA/Onslaught have no side switching
        for mode in ("deathmatch", "onslaught"):
            sx = default_settings()
            sx.update(mode=mode, bots=0, timed=False)
            se = GameSession(make_match_config(sx), World("neon"), local=True, seed=1)
            px = se.add_local_player("Solo", team=0)
            se.start_match()
            self.assertFalse(se.switch_player_team(px.pid))

    def test_ai_speed_scales_bot_fire_rate(self):
        rates = {}
        for speed in (0.25, 0.65, 1.5):
            s = default_settings()
            s.update(mode="deathmatch", bots=1, timed=False, ai_speed=speed, difficulty="normal")
            sess = GameSession(make_match_config(s), World("neon"), local=True, seed=1)
            sess.add_local_player("Tester", team=0)
            sess.start_match()
            bot = next(p for p in sess.players.values() if p.is_bot)
            rates[speed] = bot.fire_rate_mult
            self.assertAlmostEqual(bot.brain.diff.get("ai_speed"), speed)
        self.assertAlmostEqual(rates[0.25] / rates[0.65], 0.25 / 0.65, places=4)
        self.assertLess(rates[0.25], rates[0.65])
        self.assertLess(rates[0.65], rates[1.5])

    def test_chat_console_key_remap_settings(self):
        s = default_settings()
        self.assertEqual(s["bindings"]["console"]["kb"], ["k:96"])
        self.assertIn("switch_team", s["bindings"])
        self.assertIn("switch_team", [a for a, _ in __import__("nexus.config", fromlist=["ACTION_LABELS"]).ACTION_LABELS])
        self.assertAlmostEqual(s["ai_speed"], 0.65)
        self.assertTrue(s["auto_balance"])
        self.assertEqual(s["auto_balance_time"], 10)
        self.assertEqual(s["character"], "Default")
        self.assertEqual(s["ctf_target"], 3)
        s["character"] = "   "
        s["ctf_target"] = 999
        s = sanitise_settings(s)
        self.assertEqual(s["character"], "Default")
        self.assertEqual(s["ctf_target"], 20)
        s["ctf_target"] = 0
        s = sanitise_settings(s)
        self.assertEqual(s["ctf_target"], 1)
        s["ai_speed"] = 9.0
        s["auto_balance_time"] = 999
        s = sanitise_settings(s)
        self.assertEqual(s["ai_speed"], 1.5)
        self.assertEqual(s["auto_balance_time"], 60)

    def test_juggernaut_crown_scoring_and_winner(self):
        sess, world, p1, _ = make_session(mode="juggernaut", bots=3, seed=3)
        self.assertIsNotNone(sess.juggernaut_pid)
        jug = sess.players[sess.juggernaut_pid]
        self.assertTrue(jug.juggernaut)
        self.assertGreater(jug.max_health, jug.base_max_health)
        self.assertGreater(jug.damage_mult, jug.base_damage_mult)
        # choose a different alive striker to kill the Juggernaut
        attacker = next(q for q in sess.players.values() if q is not jug and q.alive)
        jug.invuln = 0.0
        attacker.invuln = 0.0
        jug.health = 1.0
        sess._damage(attacker, jug, 50.0, False, "pulse")
        self.assertFalse(jug.alive)
        self.assertFalse(jug.juggernaut)
        self.assertAlmostEqual(jug.max_health, jug.base_max_health)
        self.assertTrue(attacker.juggernaut)
        self.assertEqual(sess.juggernaut_pid, attacker.pid)
        self.assertEqual(attacker.score, 3)  # base kill + 2 crown bonus
        self.assertEqual(attacker.kills, 1)
        events = sess.take_events()
        self.assertTrue(any(e["kind"] == "kill" and e.get("juggernaut_kill") for e in events))
        self.assertTrue(any(e["kind"] == "juggernaut" and e.get("pid") == attacker.pid for e in events))
        # kills as the Juggernaut are worth 2 points
        victim = next(q for q in sess.players.values() if q is not attacker and q.alive)
        victim.invuln = 0.0
        victim.health = 1.0
        sess._damage(attacker, victim, 50.0, False, "pulse")
        self.assertEqual(attacker.score, 5)
        self.assertEqual(attacker.kills, 2)
        # reaching the score target ends the match with the top striker as winner
        attacker.score = sess.target
        sess._check_match_end()
        self.assertEqual(sess.state, "ended")
        self.assertEqual(sess.winner["pid"], attacker.pid)
        res = sess.results()
        self.assertEqual(res["mode"], "juggernaut")
        self.assertEqual(res["stats"][0]["pid"], attacker.pid)

    def test_juggernaut_snapshot_round_trip(self):
        sess, world, p1, _ = make_session(mode="juggernaut", bots=3, seed=6)
        step(sess, 0.2)
        snap = sess.snapshot(include_events=False)
        self.assertIn("juggernaut", snap)
        self.assertEqual(snap["juggernaut"], sess.juggernaut_pid)
        remote = GameSession(sess.config, world, local=False, seed=None)
        remote.load_snapshot(snap, local_ids=[p1.pid])
        self.assertEqual(remote.juggernaut_pid, sess.juggernaut_pid)
        rjug = remote.players[remote.juggernaut_pid]
        self.assertTrue(rjug.juggernaut)
        self.assertAlmostEqual(rjug.max_health, sess.players[sess.juggernaut_pid].max_health)

    def test_onslaught_waves_and_enemy_bots(self):
        sess, world, p1, _ = make_session(mode="onslaught", bots=2, difficulty="easy", seed=4)
        enemies = [p for p in sess.players.values() if p.team == 1]
        self.assertGreaterEqual(len(enemies), 2)
        self.assertGreaterEqual(sess.wave, 1)
        self.assertFalse(any(p.is_local for p in enemies))

    def test_snapshot_round_trip(self):
        sess, world, p1, _ = make_session(mode="ctf", bots=2, seed=9)
        step(sess, 0.3)
        snap = sess.snapshot(include_events=False)
        remote = GameSession(sess.config, world, local=False, seed=None)
        remote.state = "lobby"
        remote.load_snapshot(snap, local_ids=[p1.pid])
        self.assertEqual(remote.state, "playing")
        self.assertEqual(set(remote.players.keys()), set(sess.players.keys()))
        self.assertTrue(remote.players[p1.pid].is_local)
        self.assertAlmostEqual(remote.elapsed, sess.elapsed, places=2)
        self.assertEqual(len(remote.flags), len(sess.flags))
        # applying a second snapshot moves positions smoothly
        for _ in range(3):
            remote.load_snapshot(snap, local_ids=[p1.pid])
            remote.interpolate_remote(0.1)
        self.assertIsNotNone(remote.players[p1.pid])

    def test_input_net_round_trip(self):
        inp = PlayerInput()
        inp.forward = 0.5
        inp.strafe = -0.25
        inp.yaw = 1.2
        inp.pitch = -0.3
        inp.jump = True
        inp.shoot = True
        inp.weapon = 1
        other = PlayerInput()
        other.from_net(inp.to_net())
        self.assertAlmostEqual(other.forward, 0.5)
        self.assertAlmostEqual(other.yaw, 1.2)
        self.assertTrue(other.jump and other.shoot)
        self.assertEqual(other.weapon, 1)
        # bad data is sanitised
        other.from_net({"f": float("nan"), "s": "oops", "w": 99})
        self.assertEqual(other.forward, 0.0)
        self.assertEqual(other.strafe, 0.0)
        self.assertEqual(other.weapon, -1)

    def test_difficulty_changes_bot_stats(self):
        easy, *_ = make_session(mode="deathmatch", bots=3, difficulty="easy", seed=1)
        insane, *_ = make_session(mode="deathmatch", bots=3, difficulty="insane", seed=1)
        be = next(p for p in easy.players.values() if p.is_bot)
        bi = next(p for p in insane.players.values() if p.is_bot)
        self.assertGreater(bi.max_health, be.max_health)
        self.assertGreater(bi.damage_mult, be.damage_mult)


class SkinTests(unittest.TestCase):
    def test_example_skins_load(self):
        refresh_skins()
        names = {sk.name for sk in list_skins()}
        for wanted in ("Striker", "Ghost", "Vex", "Nova", "Rook", "Ember"):
            self.assertIn(wanted, names)
        for name in ("Striker", "Ghost", "Vex", "Nova", "Rook"):
            sk = get_skin(name)
            self.assertIsNotNone(sk)
            self.assertGreaterEqual(len(sk.parts), 20)
            self.assertTrue(sk.icon_path is not None and sk.icon_path.is_file())
        ember = get_skin("Ember")
        self.assertEqual(ember.source, "example_ember_pack")
        self.assertIn("mods", str(ember.source_dir).replace("\\", "/"))
        self.assertEqual(canonical_character("vex"), "Vex")
        self.assertEqual(canonical_character("NoSuchSkin"), "Default")
        self.assertEqual(canonical_character("Default"), "Default")
        self.assertFalse(skin_exists("NoSuchSkin"))
        self.assertFalse(skin_exists("Default"))

    def test_drop_in_skin_loading_and_invalid_fallback(self):
        import json
        import os
        import tempfile
        old_skins = os.environ.get("NEXUS_SKINS_DIR")
        old_mods = os.environ.get("NEXUS_MODS_DIR")
        try:
            with tempfile.TemporaryDirectory() as tmp:
                tmp = Path(tmp)
                sk_dir = tmp / "skins"
                mods_dir = tmp / "mods"
                hero = sk_dir / "TestHero"
                hero.mkdir(parents=True)
                (hero / "skin.json").write_text(json.dumps({
                    "author": "Tester", "description": "Unit test hero",
                    "parts": [
                        {"pos": [0, 1.0, 0], "size": [0.5, 1.0, 0.3], "color": "@team", "emissive": 0.5},
                        {"pos": [0, 1.6, -0.1], "size": [0.3, 0.3, 0.3], "color": "#ff8800"},
                    ],
                }))
                broken = sk_dir / "Broken"
                broken.mkdir(parents=True)
                (broken / "skin.json").write_text("{ not valid json !")
                empty = sk_dir / "Empty"
                empty.mkdir(parents=True)
                (empty / "skin.json").write_text(json.dumps({"parts": []}))
                mod_sk = mods_dir / "TestMod" / "skins" / "ModHero"
                mod_sk.mkdir(parents=True)
                (mod_sk / "skin.json").write_text(json.dumps({
                    "parts": [{"pos": [0, 1, 0], "size": [0.4, 1.2, 0.3], "color": [0.2, 0.8, 1.0]}],
                }))
                os.environ["NEXUS_SKINS_DIR"] = str(sk_dir)
                os.environ["NEXUS_MODS_DIR"] = str(mods_dir)
                refresh_skins()
                names = {sk.name for sk in list_skins()}
                self.assertIn("TestHero", names)
                self.assertIn("ModHero", names)
                self.assertNotIn("Broken", names)
                self.assertNotIn("Empty", names)
                th = get_skin("testhero")
                self.assertIsNotNone(th)
                self.assertEqual(th.author, "Tester")
                self.assertEqual(len(th.parts), 2)
                self.assertEqual(th.parts[0].color, "@team")
                self.assertEqual(th.parts[1].color[0], 1.0)
                self.assertEqual(get_skin("ModHero").source, "TestMod")
                self.assertIsNone(get_skin("Broken"))
                self.assertEqual(canonical_character("Broken"), "Default")
                # no icon.png -> icon_path is None; site falls back to a palette placeholder
                self.assertIsNone(th.icon_path)
        finally:
            if old_skins is None:
                os.environ.pop("NEXUS_SKINS_DIR", None)
            else:
                os.environ["NEXUS_SKINS_DIR"] = old_skins
            if old_mods is None:
                os.environ.pop("NEXUS_MODS_DIR", None)
            else:
                os.environ["NEXUS_MODS_DIR"] = old_mods
            refresh_skins()

    def test_player_character_net_round_trip_and_bot_matching(self):
        from nexus.entities import Player
        p = Player("x", "Tester", 0, character="Ghost")
        net = p.to_net()
        self.assertEqual(net["ch"], "Ghost")
        q = Player("x", "Tester", 0)
        q.from_net(net)
        self.assertEqual(q.character, "Ghost")
        s = default_settings()
        s.update(mode="deathmatch", level="neon", bots=1, timed=False)
        world = World("neon")
        sess = GameSession(make_match_config(s), world, local=True, seed=2)
        local = sess.add_local_player("SkinUser", team=0, character="Ghost")
        sess.start_match()
        bots = [x for x in sess.players.values() if x.is_bot]
        self.assertTrue(bots)
        self.assertEqual(bots[0].character, bots[0].name)
        snap = sess.snapshot(include_events=False)
        remote = GameSession(sess.config, world, local=False, seed=None)
        remote.load_snapshot(snap, local_ids=[local.pid])
        self.assertEqual(remote.players[local.pid].character, "Ghost")
        self.assertEqual(remote.players[bots[0].pid].character, bots[0].name)


class AudioTests(unittest.TestCase):
    def test_audio_assets_exist(self):
        for name in ("rifle.wav", "shotgun.wav", "music_menu.wav", "music_battle.wav",
                     "flag_captured.wav", "victory.wav", "defeat.wav", "LICENSE.txt"):
            self.assertTrue((AUDIO_DIR / name).exists(), name)


if __name__ == "__main__":
    unittest.main()
