"""ModernGL 3.1 / GLSL 140 renderer optimised for Raspberry Pi 5 (V3D) and desktops."""
from __future__ import annotations

import math
import random

import moderngl
import numpy as np
import pygame

from .entities import EYE_HEIGHT, WEAPONS
from .math3d import (camera_basis, gl_bytes, make_instance, normalize, perspective,
                     rotation_columns, vec3)
from .skins import get_skin, resolve_color, token_colors

CUBE_CAP = 7000
POINT_CAP = 6000
LINE_CAP = 1400
GRAVITY_PARTICLE = 5.0


def _cube_mesh():
    faces = [
        ((1, 0, 0), (0, 1, 0), (0, 0, 1)),
        ((-1, 0, 0), (0, 0, 1), (0, 1, 0)),
        ((0, 1, 0), (0, 0, 1), (1, 0, 0)),
        ((0, -1, 0), (1, 0, 0), (0, 0, 1)),
        ((0, 0, 1), (1, 0, 0), (0, 1, 0)),
        ((0, 0, -1), (0, 1, 0), (1, 0, 0)),
    ]
    verts = []
    for n, u, v in faces:
        n = np.array(n, dtype=np.float32)
        u = np.array(u, dtype=np.float32) * 0.5
        v = np.array(v, dtype=np.float32) * 0.5
        a = -u - v
        b = u - v
        c = u + v
        d = -u + v
        for p in (a, b, c, a, c, d):
            verts.extend((float(p[0]), float(p[1]), float(p[2]),
                          float(n[0]), float(n[1]), float(n[2])))
    return np.array(verts, dtype="f4")


FULLSCREEN_TRI = np.array([-1.0, -1.0, 3.0, -1.0, -1.0, 3.0], dtype="f4")

INST_VERT = """
#version 140
uniform mat4 u_view_proj;
in vec3 in_pos;
in vec3 in_normal;
in vec3 in_m0;
in vec3 in_m1;
in vec3 in_m2;
in vec3 in_trans;
in vec4 in_color;
in float in_emissive;
in float in_flag;
out vec3 v_world;
out vec3 v_normal;
out vec4 v_color;
out float v_emissive;
out float v_flag;
void main() {
    vec3 world = in_m0 * in_pos.x + in_m1 * in_pos.y + in_m2 * in_pos.z + in_trans;
    vec3 nrm = normalize(
        in_m0 * (in_normal.x / max(dot(in_m0, in_m0), 0.000001)) +
        in_m1 * (in_normal.y / max(dot(in_m1, in_m1), 0.000001)) +
        in_m2 * (in_normal.z / max(dot(in_m2, in_m2), 0.000001)));
    v_world = world;
    v_normal = nrm;
    v_color = in_color;
    v_emissive = in_emissive;
    v_flag = in_flag;
    gl_Position = u_view_proj * vec4(world, 1.0);
}
"""

INST_FRAG = """
#version 140
uniform vec3 u_sun_dir;
uniform vec3 u_sun_color;
uniform vec3 u_ambient;
uniform vec3 u_fog_color;
uniform vec3 u_cam_pos;
uniform vec3 u_grid_color;
uniform float u_fog_start;
uniform float u_fog_end;
in vec3 v_world;
in vec3 v_normal;
in vec4 v_color;
in float v_emissive;
in float v_flag;
out vec4 f_color;
void main() {
    vec3 n = normalize(v_normal);
    float ndl = max(dot(n, u_sun_dir), 0.0);
    float hemi = 0.55 + 0.45 * max(n.y, 0.0);
    vec3 base = v_color.rgb;
    vec3 lit = base * (u_ambient * hemi + u_sun_color * ndl);
    vec3 fill_dir = normalize(vec3(-u_sun_dir.x, 0.25, -u_sun_dir.z));
    lit += base * vec3(0.10, 0.13, 0.20) * (0.5 + 0.5 * max(dot(n, fill_dir), 0.0));
    if (v_flag > 0.5) {
        vec2 g1 = abs(fract(v_world.xz * 0.5 - 0.5) - 0.5);
        float line1 = 1.0 - smoothstep(0.0, 0.028, min(g1.x, g1.y));
        vec2 g2 = abs(fract(v_world.xz * 0.125) - 0.5);
        float line2 = 1.0 - smoothstep(0.0, 0.014, min(g2.x, g2.y));
        float d = length(v_world.xz - u_cam_pos.xz);
        float fade = 1.0 - smoothstep(u_fog_start * 0.35, u_fog_end * 0.95, d);
        lit += u_grid_color * (line1 * 0.55 + line2 * 0.9) * fade;
        // soft light pool around the camera on the deck
        lit += u_grid_color * 0.12 * (1.0 - smoothstep(0.0, 12.0, d));
    }
    float em = clamp(v_emissive, 0.0, 1.6);
    lit = mix(lit, base, min(em, 1.0) * 0.72);
    lit += base * em * 0.40;
    float dist = length(v_world - u_cam_pos);
    float fog = smoothstep(u_fog_start, u_fog_end, dist);
    lit = mix(lit, u_fog_color, fog * 0.94);
    f_color = vec4(lit, 1.0);
}
"""

SKY_VERT = """
#version 140
in vec2 in_pos;
out vec2 v_ndc;
void main() {
    v_ndc = in_pos;
    gl_Position = vec4(in_pos, 0.0, 1.0);
}
"""

SKY_FRAG = """
#version 140
in vec2 v_ndc;
out vec4 f_color;
uniform vec3 u_fwd;
uniform vec3 u_right;
uniform vec3 u_up;
uniform vec3 u_zenith;
uniform vec3 u_horizon;
uniform vec3 u_ground;
uniform vec3 u_sun_dir;
uniform vec3 u_sun_color;
uniform vec3 u_fog_color;
uniform float u_tan_half;
uniform float u_aspect;
uniform float u_time;
uniform float u_detail;
float hash21(vec2 p) {
    return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453);
}
float noise2(vec2 p) {
    vec2 i = floor(p);
    vec2 f = fract(p);
    f = f * f * (3.0 - 2.0 * f);
    float a = hash21(i);
    float b = hash21(i + vec2(1.0, 0.0));
    float c = hash21(i + vec2(0.0, 1.0));
    float d = hash21(i + vec2(1.0, 1.0));
    return mix(mix(a, b, f.x), mix(c, d, f.x), f.y);
}
float fbm2(vec2 p) {
    float v = 0.0;
    float a = 0.5;
    for (int i = 0; i < 3; i++) {
        if (float(i) < min(u_detail - 1.0, 2.0) + 0.5) {
            v += a * noise2(p);
        }
        p = p * 2.03 + vec2(17.1, 9.2);
        a *= 0.5;
    }
    return v;
}
void main() {
    vec3 dir = normalize(u_fwd + u_right * (v_ndc.x * u_aspect * u_tan_half)
                         + u_up * (v_ndc.y * u_tan_half));
    float h = clamp(dir.y * 0.5 + 0.5, 0.0, 1.0);
    vec3 col = mix(u_horizon, u_zenith, smoothstep(0.52, 1.0, h));
    if (dir.y < 0.0) {
        col = mix(u_horizon, u_ground, smoothstep(0.0, -0.22, dir.y));
    }
    vec3 sdir = normalize(u_sun_dir);
    float sd = max(dot(dir, sdir), 0.0);
    col += u_sun_color * (pow(sd, 800.0) * 2.6 + pow(sd, 24.0) * 0.32 + pow(sd, 5.0) * 0.10);
    if (dir.y > -0.02 && u_detail > 1.5) {
        vec2 cuv = dir.xz / (dir.y + 0.38) * 1.45 + vec2(u_time * 0.007, u_time * 0.002);
        float c = fbm2(cuv);
        c = smoothstep(0.50, 0.80, c);
        vec3 ccol = mix(u_fog_color * 0.9, u_sun_color * 0.5 + u_horizon * 0.55, 0.4);
        col = mix(col, ccol, c * smoothstep(0.0, 0.2, dir.y) * 0.62);
    }
    if (dir.y > 0.0 && u_detail > 2.5) {
        vec2 sp = dir.xz / (dir.y + 0.35) * 46.0;
        vec2 cell = floor(sp);
        float hsh = hash21(cell);
        float star = step(0.994, hsh) * smoothstep(0.42, 0.05, length(fract(sp) - 0.5));
        float tw = 0.65 + 0.35 * sin(u_time * 1.9 + hsh * 50.0);
        col += vec3(0.8, 0.9, 1.0) * star * tw * smoothstep(0.02, 0.3, dir.y) * 0.95;
    }
    float edge = 1.0 - abs(dir.y);
    col += u_sun_color * 0.075 * edge * edge;
    f_color = vec4(col, 1.0);
}
"""

POINT_VERT = """
#version 140
uniform mat4 u_view_proj;
uniform float u_point_scale;
in vec3 in_pos;
in vec4 in_color;
in float in_size;
out vec4 v_color;
void main() {
    vec4 clip = u_view_proj * vec4(in_pos, 1.0);
    gl_Position = clip;
    gl_PointSize = clamp(in_size * u_point_scale / max(clip.w, 0.12), 1.0, 128.0);
    v_color = in_color;
}
"""

POINT_FRAG = """
#version 140
in vec4 v_color;
out vec4 f_color;
void main() {
    vec2 d = gl_PointCoord * 2.0 - 1.0;
    float r2 = dot(d, d);
    if (r2 > 1.0) discard;
    float a = (1.0 - r2);
    a = a * a;
    f_color = vec4(v_color.rgb, v_color.a * a);
}
"""

LINE_VERT = """
#version 140
uniform mat4 u_view_proj;
in vec3 in_pos;
in vec4 in_color;
out vec4 v_color;
void main() {
    gl_Position = u_view_proj * vec4(in_pos, 1.0);
    v_color = in_color;
}
"""

LINE_FRAG = """
#version 140
in vec4 v_color;
out vec4 f_color;
void main() {
    f_color = v_color;
}
"""

UI_VERT = """
#version 140
in vec2 in_pos;
out vec2 v_uv;
void main() {
    v_uv = vec2(in_pos.x * 0.5 + 0.5, 0.5 - in_pos.y * 0.5);
    gl_Position = vec4(in_pos, 0.0, 1.0);
}
"""

UI_FRAG = """
#version 140
uniform sampler2D u_tex;
in vec2 v_uv;
out vec4 f_color;
void main() {
    f_color = texture(u_tex, v_uv);
}
"""

COMP_VERT = """
#version 140
in vec2 in_pos;
out vec2 v_uv;
void main() {
    v_uv = in_pos * 0.5 + 0.5;
    gl_Position = vec4(in_pos, 0.0, 1.0);
}
"""

COMP_FRAG = """
#version 140
uniform sampler2D u_scene;
uniform vec2 u_texel;
uniform float u_fxaa;
uniform float u_split;
uniform float u_vignette;
in vec2 v_uv;
out vec4 f_color;
void main() {
    vec3 col;
    if (u_fxaa > 0.5) {
        vec3 c = texture(u_scene, v_uv).rgb;
        vec3 n = texture(u_scene, v_uv + vec2(0.0, u_texel.y)).rgb;
        vec3 s = texture(u_scene, v_uv - vec2(0.0, u_texel.y)).rgb;
        vec3 e = texture(u_scene, v_uv + vec2(u_texel.x, 0.0)).rgb;
        vec3 w = texture(u_scene, v_uv - vec2(u_texel.x, 0.0)).rgb;
        float lc = dot(c, vec3(0.299, 0.587, 0.114));
        float ln = dot(n, vec3(0.299, 0.587, 0.114));
        float ls = dot(s, vec3(0.299, 0.587, 0.114));
        float le = dot(e, vec3(0.299, 0.587, 0.114));
        float lw = dot(w, vec3(0.299, 0.587, 0.114));
        float lmin = min(lc, min(min(ln, ls), min(le, lw)));
        float lmax = max(lc, max(max(ln, ls), max(le, lw)));
        if (lmax - lmin > 0.085) {
            vec3 avg = (n + s + e + w) * 0.25;
            col = mix(c, avg, 0.58);
        } else {
            col = c;
        }
    } else {
        col = texture(u_scene, v_uv).rgb;
    }
    vec2 luv = v_uv;
    if (u_split > 0.5) {
        luv.x = fract(v_uv.x * 2.0);
    }
    vec2 d = (luv - 0.5) * vec2(1.12, 1.0) * 1.28;
    float vig = 1.0 - u_vignette * pow(clamp(length(d), 0.0, 1.0), 2.3);
    col *= vig;
    // gentle highlight rolloff so emissive trim keeps detail
    col = col / (1.0 + max(col - 0.72, 0.0) * 0.5);
    f_color = vec4(col, 1.0);
}
"""


def _set(prog, name, value):
    if name in prog:
        prog[name].value = value


def _set_mat(prog, name, mat):
    if name in prog:
        prog[name].write(gl_bytes(mat))


class GeoWriter:
    """Fast preallocated instanced-cube writer (avoids per-box numpy allocations)."""
    __slots__ = ("arr", "n", "cap")

    def __init__(self, capacity):
        self.arr = np.empty((capacity, 18), dtype=np.float32)
        self.n = 0
        self.cap = capacity

    def reset(self):
        self.n = 0

    def cube(self, center, size, color, yaw=0.0, pitch=0.0, roll=0.0, emissive=0.0, flag=0.0):
        n = self.n
        if n >= self.cap:
            return
        row = self.arr[n]
        self.n = n + 1
        sx, sy, sz = size
        if pitch == 0.0 and roll == 0.0:
            c = math.cos(yaw)
            s = math.sin(yaw)
            row[0] = c * sx
            row[1] = 0.0
            row[2] = s * sx
            row[3] = 0.0
            row[4] = sy
            row[5] = 0.0
            row[6] = -s * sz
            row[7] = 0.0
            row[8] = c * sz
        else:
            c0, c1, c2 = rotation_columns(yaw, pitch, roll)
            row[0:3] = c0 * sx
            row[3:6] = c1 * sy
            row[6:9] = c2 * sz
        row[9] = center[0]
        row[10] = center[1]
        row[11] = center[2]
        row[12] = color[0]
        row[13] = color[1]
        row[14] = color[2]
        row[15] = color[3] if len(color) > 3 else 1.0
        row[16] = emissive
        row[17] = flag

    def part(self, base, yaw, lx, ly, lz, size, color, emissive=0.0, pitch=0.0, roll=0.0):
        c = math.cos(yaw)
        s = math.sin(yaw)
        center = (base[0] + lx * c - lz * s, base[1] + ly, base[2] + lx * s + lz * c)
        self.cube(center, size, color, yaw, pitch, roll, emissive)

    def basis(self, center, right, up, fwd, size, color, emissive=0.0):
        n = self.n
        if n >= self.cap:
            return
        row = self.arr[n]
        self.n = n + 1
        sx, sy, sz = size
        row[0] = right[0] * sx
        row[1] = right[1] * sx
        row[2] = right[2] * sx
        row[3] = up[0] * sy
        row[4] = up[1] * sy
        row[5] = up[2] * sy
        row[6] = fwd[0] * sz
        row[7] = fwd[1] * sz
        row[8] = fwd[2] * sz
        row[9] = center[0]
        row[10] = center[1]
        row[11] = center[2]
        row[12] = color[0]
        row[13] = color[1]
        row[14] = color[2]
        row[15] = color[3] if len(color) > 3 else 1.0
        row[16] = emissive
        row[17] = 0.0


class Renderer:
    def __init__(self, ctx, size, settings):
        self.ctx = ctx
        self.width, self.height = int(size[0]), int(size[1])
        self.settings = settings
        self.time = 0.0
        self.rand = random.Random(1337)
        self.world = None
        self.theme = None
        self.static_count = 0
        self.static_buf = None
        self.static_vao = None
        self.dyn_count = 0
        self.vm_count = 0
        self.fw, self.fh = self.width, self.height
        self.ui_tex = None
        self.ui_size = (0, 0)
        self.particles: list[dict] = []
        self.tracers: list[dict] = []
        self.fxaa = False
        self.view_distance = 80.0
        self.sky_detail = 1
        self.particle_scale = 0.8
        self.gpu_info = {}
        self.writer_static = GeoWriter(CUBE_CAP)
        self.writer_ent = GeoWriter(CUBE_CAP)
        self.writer_vm = GeoWriter(256)
        self._compile()
        self._create_buffers()
        self._create_fbo()
        self.update_settings(settings)

    # --------------------------------------------------------------- setup
    def _compile(self):
        ctx = self.ctx
        self.prog_inst = ctx.program(vertex_shader=INST_VERT, fragment_shader=INST_FRAG)
        self.prog_sky = ctx.program(vertex_shader=SKY_VERT, fragment_shader=SKY_FRAG)
        self.prog_point = ctx.program(vertex_shader=POINT_VERT, fragment_shader=POINT_FRAG)
        self.prog_line = ctx.program(vertex_shader=LINE_VERT, fragment_shader=LINE_FRAG)
        self.prog_ui = ctx.program(vertex_shader=UI_VERT, fragment_shader=UI_FRAG)
        self.prog_comp = ctx.program(vertex_shader=COMP_VERT, fragment_shader=COMP_FRAG)

    def _create_buffers(self):
        ctx = self.ctx
        cube = _cube_mesh()
        self.cube_vbo = ctx.buffer(cube.tobytes())
        self.full_vbo = ctx.buffer(FULLSCREEN_TRI.tobytes())
        self.static_buf = ctx.buffer(reserve=CUBE_CAP * 18 * 4, dynamic=True)
        self.dyn_buf = ctx.buffer(reserve=CUBE_CAP * 18 * 4, dynamic=True)
        self.vm_buf = ctx.buffer(reserve=256 * 18 * 4, dynamic=True)
        self.static_vao = self._make_inst_vao(self.static_buf)
        self.dyn_vao = self._make_inst_vao(self.dyn_buf)
        self.vm_vao = self._make_inst_vao(self.vm_buf)
        self.sky_vao = ctx.vertex_array(self.prog_sky, [(self.full_vbo, "2f", "in_pos")])
        self.ui_vao = ctx.vertex_array(self.prog_ui, [(self.full_vbo, "2f", "in_pos")])
        self.comp_vao = ctx.vertex_array(self.prog_comp, [(self.full_vbo, "2f", "in_pos")])
        self.point_buf = ctx.buffer(reserve=POINT_CAP * 8 * 4, dynamic=True)
        self.point_vao = ctx.vertex_array(
            self.prog_point, [(self.point_buf, "3f 4f 1f", "in_pos", "in_color", "in_size")])
        self.line_buf = ctx.buffer(reserve=LINE_CAP * 2 * 7 * 4, dynamic=True)
        self.line_vao = ctx.vertex_array(
            self.prog_line, [(self.line_buf, "3f 4f", "in_pos", "in_color")])
        self.point_cap = POINT_CAP
        self.line_cap = LINE_CAP

    def _make_inst_vao(self, inst_buf):
        return self.ctx.vertex_array(self.prog_inst, [
            (self.cube_vbo, "3f 3f", "in_pos", "in_normal"),
            (inst_buf, "3f 3f 3f 3f 4f 1f 1f/i",
             "in_m0", "in_m1", "in_m2", "in_trans", "in_color", "in_emissive", "in_flag"),
        ])

    def _create_fbo(self):
        ctx = self.ctx
        scale = float(self.settings.get("render_scale", 0.8))
        self.fw = max(64, int(self.width * scale))
        self.fh = max(64, int(self.height * scale))
        if getattr(self, "scene_fbo", None) is not None:
            try:
                self.scene_fbo.release()
                self.scene_tex.release()
                self.scene_depth.release()
            except Exception:
                pass
        self.scene_tex = ctx.texture((self.fw, self.fh), 4)
        self.scene_tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
        self.scene_tex.repeat_x = False
        self.scene_tex.repeat_y = False
        self.scene_depth = ctx.depth_renderbuffer((self.fw, self.fh))
        self.scene_fbo = ctx.framebuffer(color_attachments=[self.scene_tex],
                                         depth_attachment=self.scene_depth)

    def resize(self, width, height):
        self.width, self.height = int(width), int(height)
        self._create_fbo()

    def update_settings(self, settings):
        self.settings = settings
        new_scale = float(settings.get("render_scale", 0.8))
        want_w = max(64, int(self.width * new_scale))
        want_h = max(64, int(self.height * new_scale))
        if (want_w, want_h) != (self.fw, self.fh) and getattr(self, "scene_fbo", None) is not None:
            self._create_fbo()
        self.fxaa = bool(settings.get("fxaa", False))
        self.view_distance = float(settings.get("view_distance", 80.0))
        self.sky_detail = int(settings.get("sky_detail", 1))
        self.particle_scale = float(settings.get("particles", 0.8))

    def attach_world(self, world):
        self.world = world
        self.theme = world.theme
        w = self.writer_static
        w.reset()
        floor_col = (*self.theme["floor"], 1.0)
        w.cube((0.0, -0.5, 0.0), (160.0, 1.0, 160.0), floor_col, flag=1.0)
        for b in world.boxes:
            cx = (b.min[0] + b.max[0]) * 0.5
            cy = (b.min[1] + b.max[1]) * 0.5
            cz = (b.min[2] + b.max[2]) * 0.5
            bw = b.max[0] - b.min[0]
            bh = b.max[1] - b.min[1]
            bd = b.max[2] - b.min[2]
            w.cube((cx, cy, cz), (bw, bh, bd), b.color, emissive=b.emissive)
        self.static_count = w.n
        self.static_buf.write(w.arr[: w.n].tobytes())

    # --------------------------------------------------------------- effects
    def clear_effects(self):
        self.particles.clear()
        self.tracers.clear()

    def _grow_point_cap(self, needed):
        cap = 1
        while cap < needed:
            cap *= 2
        self.point_cap = cap
        self.point_buf = self.ctx.buffer(reserve=cap * 8 * 4, dynamic=True)
        self.point_vao = self.ctx.vertex_array(
            self.prog_point, [(self.point_buf, "3f 4f 1f", "in_pos", "in_color", "in_size")])

    def _grow_line_cap(self, needed):
        cap = 1
        while cap < needed:
            cap *= 2
        self.line_cap = cap
        self.line_buf = self.ctx.buffer(reserve=cap * 2 * 7 * 4, dynamic=True)
        self.line_vao = self.ctx.vertex_array(
            self.prog_line, [(self.line_buf, "3f 4f", "in_pos", "in_color")])

    def _add_particle(self, pos, vel, color, size, life, gravity=GRAVITY_PARTICLE, drag=0.6):
        cap = int(220 + 900 * self.particle_scale)
        if len(self.particles) >= cap:
            return
        self.particles.append({
            "pos": [float(pos[0]), float(pos[1]), float(pos[2])],
            "vel": [float(vel[0]), float(vel[1]), float(vel[2])],
            "color": (float(color[0]), float(color[1]), float(color[2]), float(color[3])),
            "size": float(size),
            "life": float(life),
            "max": float(life),
            "gravity": float(gravity),
            "drag": float(drag),
        })

    def spawn_burst(self, pos, color, count=14, speed=4.0, size=0.11, life=0.5,
                    gravity=GRAVITY_PARTICLE, up_bias=0.8, radius=0.06):
        n = max(1, int(count * max(0.25, self.particle_scale)))
        rng = self.rand
        for _ in range(n):
            a = rng.random() * math.tau
            el = (rng.random() - 0.25) * 1.6
            sp = speed * (0.35 + rng.random() * 0.9)
            vx = math.cos(a) * math.cos(el) * sp
            vz = math.sin(a) * math.cos(el) * sp
            vy = math.sin(el) * sp + up_bias
            jitter = (rng.random() - 0.5) * radius * 2
            p = (pos[0] + jitter, pos[1] + (rng.random() - 0.5) * radius * 2, pos[2] + jitter)
            self._add_particle(p, (vx, vy, vz), color, size * (0.6 + rng.random() * 0.9),
                               life * (0.5 + rng.random() * 0.8), gravity, 1.2)
        self._add_particle(pos, (0, 0, 0), (color[0], color[1], color[2], 0.7),
                           size * 5.5, life * 0.32, 0.0, 0.0)

    def spawn_shot(self, pos, direction, weapon_idx, scale=1.0):
        weapon = WEAPONS[weapon_idx % len(WEAPONS)]
        col = (*weapon["tracer"], 1.0)
        count = 4 if weapon["id"] == "pulse" else 9
        dirv = normalize(np.array(direction, dtype=np.float32))
        rng = self.rand
        n = max(1, int(count * max(0.3, self.particle_scale) * scale))
        for _ in range(n):
            sp = rng.uniform(2.5, 8.0) * (1.0 if weapon["id"] == "pulse" else 1.4)
            vel = dirv * sp + np.array([rng.uniform(-1, 1), rng.uniform(-0.6, 1), rng.uniform(-1, 1)])
            self._add_particle(pos, vel, col, rng.uniform(0.05, 0.10), rng.uniform(0.05, 0.11), 0.0, 2.0)
        self._add_particle(pos, dirv * 0.8, (col[0], col[1], col[2], 0.85),
                           0.42 * (0.8 + 0.4 * scale), 0.075, 0.0, 0.0)

    def spawn_tracer(self, a, b, weapon_idx):
        weapon = WEAPONS[weapon_idx % len(WEAPONS)]
        col = weapon["tracer"]
        self.tracers.append({
            "a": (float(a[0]), float(a[1]), float(a[2])),
            "b": (float(b[0]), float(b[1]), float(b[2])),
            "color": (col[0], col[1], col[2], 0.92),
            "life": 0.085 if weapon["id"] == "pulse" else 0.07,
            "max": 0.085,
        })
        if len(self.tracers) > LINE_CAP - 8:
            del self.tracers[: len(self.tracers) - (LINE_CAP - 8)]

    def spawn_impact(self, pos, normal, surface="wall", scale=1.0):
        if surface == "flesh":
            col = (1.0, 0.25, 0.18, 1.0)
            count = 6
        else:
            col = (1.0, 0.78, 0.38, 1.0)
            count = 5
        n = max(1, int(count * max(0.3, self.particle_scale) * scale))
        rng = self.rand
        nvec = normalize(np.array(normal, dtype=np.float32))
        for _ in range(n):
            sp = rng.uniform(1.2, 4.2)
            v = nvec * sp + np.array([rng.uniform(-1.6, 1.6), rng.uniform(0.0, 1.8), rng.uniform(-1.6, 1.6)])
            self._add_particle((pos[0] + nvec[0] * 0.05, pos[1] + nvec[1] * 0.05, pos[2] + nvec[2] * 0.05),
                               v, col, rng.uniform(0.045, 0.085), rng.uniform(0.16, 0.34), 4.5, 1.0)
        self._add_particle(pos, (0, 0, 0), (col[0], col[1], col[2], 0.55),
                           0.34 * scale, 0.09, 0.0, 0.0)

    def spawn_pickup(self, pos, kind):
        col = (0.3, 1.0, 0.55, 1.0) if kind == "health" else (1.0, 0.72, 0.24, 1.0)
        self.spawn_burst(pos, col, count=10, speed=2.2, size=0.07, life=0.55,
                         gravity=-1.2, up_bias=1.4, radius=0.2)

    def spawn_flag_event(self, pos, team, big=False):
        col = (0.25, 0.65, 1.0, 1.0) if team == 0 else (1.0, 0.3, 0.38, 1.0)
        self.spawn_burst(pos, col, count=22 if big else 12, speed=5.5 if big else 3.5,
                         size=0.09, life=0.8 if big else 0.55, gravity=1.5, up_bias=2.2, radius=0.3)

    def spawn_point_event(self, pos, team):
        col = (0.3, 0.65, 1.0, 1.0) if team == 0 else (1.0, 0.3, 0.4, 1.0)
        self.spawn_burst((pos[0], 0.4, pos[2]), col, count=24, speed=5.0, size=0.09,
                         life=0.8, gravity=1.2, up_bias=2.8, radius=1.6)

    def _update_effects(self, dt):
        dt = min(0.05, max(0.0, dt))
        alive = []
        for p in self.particles:
            p["life"] -= dt
            if p["life"] <= 0.0:
                continue
            vel = p["vel"]
            vel[1] -= p["gravity"] * dt
            drag = max(0.0, 1.0 - p["drag"] * dt)
            vel[0] *= drag
            vel[1] *= drag
            vel[2] *= drag
            pos = p["pos"]
            pos[0] += vel[0] * dt
            pos[1] += vel[1] * dt
            pos[2] += vel[2] * dt
            alive.append(p)
        self.particles = alive
        for t in self.tracers:
            t["life"] -= dt
        self.tracers = [t for t in self.tracers if t["life"] > 0.0]

    # --------------------------------------------------------------- helpers
    def _append_box(self, out, center, size, color, yaw=0.0, pitch=0.0, roll=0.0, emissive=0.0, flag=0.0):
        out.cube(center, size, color, yaw, pitch, roll, emissive, flag)

    def _part(self, out, base, yaw, lx, ly, lz, sx, sy, sz, color, emissive=0.0, pitch=0.0, roll=0.0):
        out.part(base, yaw, lx, ly, lz, (sx, sy, sz), color, emissive, pitch, roll)

    def _append_basis_box(self, out, center, right, up, fwd, size, color, emissive=0.0):
        out.basis(center, right, up, fwd, size, color, emissive)

    # ------------------------------------------------------------- entities
    def _build_entities(self, session, viewer_pid, time, cam_pos):
        out = self.writer_ent
        out.reset()
        if session is None:
            # Menu backdrop: slow orbiting neon monoliths
            for i in range(16):
                a = time * 0.08 + i * (math.tau / 16.0)
                r = 18.0 + 4.0 * math.sin(i * 2.3)
                y = 2.4 + 2.8 * (0.5 + 0.5 * math.sin(time * 0.35 + i * 1.7))
                col = (0.18, 0.86, 1.0, 1.0) if i % 2 == 0 else (1.0, 0.3, 0.6, 1.0)
                self._append_box(out, (math.sin(a) * r, y, math.cos(a) * r),
                                 (0.28, 0.28, 1.7 if i % 3 else 0.9), col,
                                 yaw=a, pitch=time * 0.3 + i, roll=0.3 * i,
                                 emissive=0.65)
            for i in range(10):
                a = -time * 0.05 + i * (math.tau / 10.0)
                self._append_box(out, (math.sin(a) * 20.0, 0.28, math.cos(a) * 20.0),
                                 (1.8, 0.16, 1.8), (0.3, 0.7, 0.85, 1.0), yaw=a + 0.4, emissive=0.55)
            return out
        world = self.world
        # pickups
        for pk in session.pickups:
            if not pk.active:
                continue
            kind = pk.kind
            base_col = (0.24, 1.0, 0.55, 1.0) if kind == "health" else (1.0, 0.72, 0.22, 1.0)
            spin = time * 1.7 + pk.pos[0] * 0.3 + pk.pos[2] * 0.2
            y = float(pk.pos[1]) + 1.0 + 0.12 * math.sin(time * 2.2 + pk.pos[0] + pk.pos[2])
            self._append_box(out, (pk.pos[0], y, pk.pos[2]), (0.36, 0.36, 0.36), base_col,
                             yaw=spin, pitch=0.35, roll=spin * 0.7, emissive=0.85)
            if kind == "health":
                self._append_box(out, (pk.pos[0], y, pk.pos[2]), (0.48, 0.12, 0.12),
                                 (0.9, 1.0, 0.92, 1.0), yaw=spin, pitch=0.35, roll=spin * 0.7,
                                 emissive=1.2)
                self._append_box(out, (pk.pos[0], y, pk.pos[2]), (0.12, 0.48, 0.12),
                                 (0.9, 1.0, 0.92, 1.0), yaw=spin, pitch=0.35, roll=spin * 0.7,
                                 emissive=1.2)
            else:
                self._append_box(out, (pk.pos[0], y + 0.02, pk.pos[2]), (0.18, 0.44, 0.18),
                                 (1.0, 0.95, 0.75, 1.0), yaw=spin, pitch=0.35, roll=spin * 0.7,
                                 emissive=1.15)
            self._append_box(out, (pk.pos[0], 0.05, pk.pos[2]), (0.9, 0.03, 0.9),
                             (base_col[0], base_col[1], base_col[2], 1.0), emissive=0.45)

        # flags (CTF)
        for f in session.flags:
            team_col = (0.22, 0.62, 1.0, 1.0) if f.team == 0 else (1.0, 0.28, 0.36, 1.0)
            fx, fy, fz = float(f.pos[0]), float(f.pos[1]), float(f.pos[2])
            if f.state == "carried":
                # pole rises above the carrier
                bx, bz = fx, fz
                by = max(float(f.pos[1]) - 1.45, 0.0)
                self._append_box(out, (bx, by + 1.3, bz), (0.07, 2.6, 0.07), (0.68, 0.72, 0.8, 1.0),
                                 emissive=0.15)
                self._append_box(out, (bx + 0.42, by + 2.35, bz), (0.86, 0.52, 0.06), team_col,
                                 yaw=math.sin(time * 4.0) * 0.25, emissive=0.75)
                self._append_box(out, (bx, by + 2.68, bz), (0.16, 0.16, 0.16), (1.0, 0.95, 0.7, 1.0),
                                 yaw=time * 2.0, pitch=time * 1.3, emissive=1.2)
            else:
                pole_h = 3.6
                self._append_box(out, (fx, fy + pole_h * 0.5, fz), (0.08, pole_h, 0.08),
                                 (0.66, 0.70, 0.78, 1.0), emissive=0.12)
                wave = math.sin(time * 3.2 + fz) * 0.12
                self._append_box(out, (fx + 0.48, fy + 3.05 + 0.04 * math.sin(time * 4 + fx), fz),
                                 (0.96, 0.56, 0.06), team_col, yaw=wave, emissive=0.7)
                self._append_box(out, (fx, fy + 0.14, fz), (1.25, 0.28, 1.25), team_col,
                                 yaw=time * 0.5, emissive=0.4)
                self._append_box(out, (fx, fy + pole_h + 0.14, fz), (0.17, 0.17, 0.17),
                                 (1.0, 0.94, 0.7, 1.0), yaw=time * 1.8, pitch=time * 1.1, emissive=1.2)

        # domination points
        for pt in session.points:
            px, pz = float(pt.pos[0]), float(pt.pos[2])
            if pt.owner == 0:
                oc = (0.22, 0.62, 1.0, 1.0)
            elif pt.owner == 1:
                oc = (1.0, 0.28, 0.36, 1.0)
            else:
                oc = (0.65, 0.70, 0.80, 1.0)
            cap_col = None
            if pt.capturing_team == 0:
                cap_col = (0.22, 0.62, 1.0, 1.0)
            elif pt.capturing_team == 1:
                cap_col = (1.0, 0.28, 0.36, 1.0)
            ring_r = 2.45
            for i in range(12):
                a = i / 12.0 * math.tau + time * 0.18
                cx, cz = px + math.cos(a) * ring_r, pz + math.sin(a) * ring_r
                frac = i / 12.0
                if cap_col is not None and frac <= pt.progress:
                    col = cap_col
                    em = 1.15
                else:
                    col = oc
                    em = 0.55 if pt.owner >= 0 else 0.32
                self._append_box(out, (cx, 0.07, cz), (0.34, 0.08, 0.34), col,
                                 yaw=a, pitch=0.0, roll=0.0, emissive=em)
            bob = 0.25 * math.sin(time * 1.8 + pt.pos[0])
            self._append_box(out, (px, 3.15 + bob, pz), (0.55, 0.55, 0.55), oc,
                             yaw=time * 0.9, pitch=0.6, roll=time * 0.45, emissive=1.05)
            self._append_box(out, (px, 3.15 + bob, pz), (0.9, 0.10, 0.10), oc,
                             yaw=-time * 0.7, pitch=0.6, emissive=0.6)
            self._append_box(out, (px, 0.05, pz), (4.6, 0.03, 4.6), oc,
                             emissive=0.18)

        # players
        for p in session.players.values():
            if not p.alive or p.pid == viewer_pid:
                continue
            self._append_player(out, p, time)

        # floating team / mode beacons are enough; dropped weapons are skipped
        return out

    def _append_player(self, out, p, time):
        yaw = float(p.yaw)
        base = (float(p.pos[0]), float(p.pos[1]), float(p.pos[2]))
        is_jugg = bool(getattr(p, "juggernaut", False))
        team = p.color()
        tc = (float(team[0]), float(team[1]), float(team[2]), 1.0)
        if is_jugg:
            tc = (1.0, 0.72, 0.18, 1.0)
        skin = None
        char_name = getattr(p, "character", "Default")
        if char_name and str(char_name).strip().lower() != "default":
            try:
                skin = get_skin(char_name)
            except Exception:
                skin = None
        if skin is not None:
            self._append_skin_body(out, p, time, skin, base, yaw, tc, is_jugg)
            top_y = max(1.2, min(4.0, skin.top_y()))
        else:
            self._append_builtin_body(out, p, base, yaw, tc, is_jugg)
            top_y = 1.80
        # Universal overhead team/juggernaut beacon
        bob = 0.08 * math.sin(time * 2.6 + p.slot * 1.3)
        if skin is None or skin.beacon:
            self._part(out, base, yaw, 0.0, top_y + 0.30 + bob, 0.0, 0.12, 0.12, 0.12, tc,
                       emissive=1.15, pitch=time * 1.3, roll=time * 0.9)
        if is_jugg:
            gold = (1.0, 0.72, 0.18, 1.0)
            # crown
            self._part(out, base, yaw, -0.14, top_y + 0.18 + bob * 0.4, -0.01, 0.09, 0.14, 0.10, gold, emissive=1.2)
            self._part(out, base, yaw, 0.0, top_y + 0.24 + bob * 0.4, -0.01, 0.10, 0.21, 0.10, gold, emissive=1.25)
            self._part(out, base, yaw, 0.14, top_y + 0.18 + bob * 0.4, -0.01, 0.09, 0.14, 0.10, gold, emissive=1.2)
            # rotating ground ring
            for k in range(8):
                ang = time * 1.7 + k * (math.tau / 8.0)
                wx = base[0] + math.cos(ang) * 0.74
                wz = base[2] + math.sin(ang) * 0.74
                self._append_box(out, (wx, base[1] + 0.07, wz), (0.20, 0.06, 0.20), gold,
                                 yaw=ang, emissive=1.0)
            # orbiting aura shards
            for k in range(3):
                ang = -time * 2.2 + k * (math.tau / 3.0)
                self._append_box(out, (base[0] + math.cos(ang) * 0.58,
                                       base[1] + max(1.0, top_y * 0.69) + 0.25 * math.sin(time * 3.0 + k),
                                       base[2] + math.sin(ang) * 0.58),
                                 (0.07, 0.26, 0.07), gold, yaw=ang, pitch=0.4, emissive=0.95)
        if p.invuln > 0.0:
            em = 0.5 + 0.3 * math.sin(time * 12.0 + p.slot)
            h = max(1.5, top_y + 0.1)
            cy = 0.04 + h * 0.5
            for sx in (-0.5, 0.5):
                for sz in (-0.48, 0.48):
                    self._part(out, base, yaw, sx, cy, sz, 0.045, h, 0.045, tc, emissive=em)
            self._part(out, base, yaw, 0.0, 0.04, 0.0, 0.95, 0.035, 0.95, tc, emissive=0.45)

    def _append_builtin_body(self, out, p, base, yaw, tc, is_jugg):
        if is_jugg:
            suit = (0.25, 0.16, 0.075, 1.0)
            suit_dark = (0.14, 0.085, 0.04, 1.0)
            plate = (0.64, 0.43, 0.13, 1.0)
        else:
            suit = (0.115, 0.13, 0.17, 1.0)
            suit_dark = (0.065, 0.075, 0.105, 1.0)
            plate = (tc[0] * 0.52 + 0.05, tc[1] * 0.52 + 0.06, tc[2] * 0.52 + 0.08, 1.0)
        stride = math.sin(float(p.walk_phase)) * 0.34 * float(p.moving)
        # legs (swing along facing direction)
        for side, ph in ((1.0, stride), (-1.0, -stride)):
            lx = side * 0.135
            lz = ph
            self._part(out, base, yaw, lx, 0.39, lz, 0.21, 0.74, 0.25, suit_dark)
            self._part(out, base, yaw, lx, 0.10, lz - 0.03, 0.23, 0.18, 0.34, suit)
            self._part(out, base, yaw, lx, 0.58, lz - 0.11, 0.14, 0.12, 0.05, plate, 0.35)
        # torso
        self._part(out, base, yaw, 0.0, 1.10, 0.0, 0.52, 0.62, 0.32, suit)
        self._part(out, base, yaw, 0.0, 1.18, -0.165, 0.36, 0.30, 0.055, plate, 0.25)
        self._part(out, base, yaw, 0.0, 1.34, -0.17, 0.22, 0.09, 0.045, tc, 0.9)
        self._part(out, base, yaw, 0.0, 0.81, 0.0, 0.47, 0.10, 0.34, suit_dark)
        # backpack
        self._part(out, base, yaw, 0.0, 1.14, 0.21, 0.34, 0.40, 0.16, suit_dark)
        self._part(out, base, yaw, 0.0, 1.22, 0.30, 0.16, 0.12, 0.04, tc, 0.85)
        # shoulders & arms
        for side in (-1.0, 1.0):
            self._part(out, base, yaw, side * 0.32, 1.33, 0.0, 0.17, 0.18, 0.30, plate)
            self._part(out, base, yaw, side * 0.35, 1.07, -0.11, 0.145, 0.42, 0.17, suit)
            self._part(out, base, yaw, side * 0.355, 0.87, -0.22, 0.14, 0.13, 0.18, suit_dark)
        # head + visor
        self._part(out, base, yaw, 0.0, 1.61, 0.0, 0.35, 0.35, 0.35, suit_dark)
        self._part(out, base, yaw, 0.0, 1.64, -0.18, 0.29, 0.115, 0.045, tc, 1.15)
        self._part(out, base, yaw, 0.0, 1.80, 0.05, 0.11, 0.08, 0.30, plate)
        # weapon held forward
        self._part(out, base, yaw, 0.20, 1.06, -0.38, 0.11, 0.13, 0.58, suit_dark)
        self._part(out, base, yaw, 0.20, 1.055, -0.69, 0.065, 0.065, 0.16, (0.62, 0.70, 0.80, 1.0))
        wcol = WEAPONS[p.weapon % len(WEAPONS)]["tracer"]
        self._part(out, base, yaw, 0.20, 1.085, -0.34, 0.035, 0.035, 0.26,
                   (wcol[0], wcol[1], wcol[2], 1.0), 1.0)

    def _append_skin_body(self, out, p, time, skin, base, yaw, tc, is_jugg):
        tokens = token_colors(tc, is_jugg)
        stride = math.sin(float(p.walk_phase)) * 0.34 * float(p.moving)
        bob = 0.045 * math.sin(time * 2.2 + p.slot * 1.3)
        for part in skin.parts:
            lx, ly, lz = part.pos
            anim = part.anim
            if anim == "leg_l":
                lz += stride
            elif anim == "leg_r":
                lz -= stride
            elif anim == "arm_l":
                lz -= stride * 0.6
            elif anim == "arm_r":
                lz += stride * 0.6
            elif anim == "bob":
                ly += bob
            color = resolve_color(part.color, tokens)
            self._part(out, base, yaw, lx, ly, lz, part.size[0], part.size[1], part.size[2],
                       color, part.emissive)

    def _build_viewmodel(self, session, cam, time):
        out = self.writer_vm
        out.reset()
        pid = cam.get("pid")
        if session is None or not pid:
            return out
        p = session.players.get(pid)
        if p is None or not p.alive:
            return out
        pos = np.array(cam["pos"], dtype=np.float32)
        yaw = float(cam["yaw"])
        pitch = float(cam["pitch"])
        fwd, right, up = camera_basis(yaw, pitch)
        weapon_idx = int(p.weapon) % len(WEAPONS)
        weapon = WEAPONS[weapon_idx]
        wcol = weapon["tracer"]
        accent = (wcol[0], wcol[1], wcol[2], 1.0)
        dark = (0.17, 0.20, 0.27, 1.0)
        metal = (0.34, 0.39, 0.48, 1.0)
        light = (0.56, 0.61, 0.69, 1.0)
        bob_x = math.sin(float(p.walk_phase)) * 0.010 * float(p.moving)
        bob_y = abs(math.cos(float(p.walk_phase))) * 0.012 * float(p.moving)
        recoil = min(1.0, float(p.muzzle_t) / 0.07)
        reload_p = 0.0
        if p.reload_t > 0.0:
            total = max(0.1, float(weapon["reload"]))
            reload_p = math.sin(math.pi * min(1.0, max(0.0, 1.0 - p.reload_t / total)))
        tilt = reload_p * 0.6
        ct, st = math.cos(tilt), math.sin(tilt)
        r2 = right * ct + up * st
        u2 = up * ct - right * st
        scale = 0.94
        base = (pos + r2 * (0.275 + bob_x - 0.04 * reload_p)
                + u2 * (-0.295 + bob_y - 0.22 * reload_p)
                + fwd * (0.68 - 0.05 * recoil - 0.05 * reload_p))

        def box(ar, au, af, size, color, emissive=0.0):
            center = base + r2 * (ar * scale) + u2 * (au * scale) + fwd * (af * scale)
            self._append_basis_box(out, center, r2, u2, fwd,
                                   (size[0] * scale, size[1] * scale, size[2] * scale),
                                   color, emissive)

        if weapon_idx == 0:
            # pulse rifle
            box(0.0, 0.0, 0.0, (0.115, 0.145, 0.42), dark)
            box(0.0, 0.086, 0.02, (0.060, 0.036, 0.32), metal)
            box(0.0, 0.0, 0.29, (0.065, 0.065, 0.24), metal)
            box(0.0, 0.0, 0.43, (0.082, 0.082, 0.065), accent, 0.85)
            box(-0.060, 0.0, -0.02, (0.014, 0.034, 0.26), accent, 0.75)
            box(0.0, -0.15, -0.05, (0.080, 0.22, 0.11), dark)
            box(0.0, 0.120, 0.04, (0.030, 0.052, 0.06), accent, 0.7)
            box(0.0, 0.0, 0.14, (0.120, 0.030, 0.16), light)
            box(-0.02, -0.05, -0.185, (0.14, 0.17, 0.15), (0.30, 0.34, 0.42, 1.0))
        else:
            # scatter gun: bulkier, wider
            box(0.0, 0.0, 0.0, (0.14, 0.165, 0.44), dark)
            box(0.0, 0.01, 0.28, (0.105, 0.095, 0.28), metal)
            box(0.0, 0.01, 0.42, (0.125, 0.115, 0.065), accent, 0.8)
            box(-0.072, 0.0, -0.02, (0.016, 0.038, 0.24), accent, 0.7)
            box(0.0, -0.17, -0.05, (0.090, 0.22, 0.11), dark)
            box(0.0, 0.115, 0.08, (0.034, 0.052, 0.06), accent, 0.7)
            box(0.0, 0.140, 0.04, (0.11, 0.038, 0.18), light)
            box(-0.02, -0.06, -0.19, (0.15, 0.18, 0.16), (0.30, 0.34, 0.42, 1.0))
        if recoil > 0.05:
            size = 0.085 + 0.085 * recoil
            center = base + u2 * (0.0) + fwd * (0.50 * scale)
            self._append_basis_box(out, center, r2, u2, fwd,
                                   (size * scale, size * 0.8 * scale, size * scale), accent, 1.0)
        return out

    # --------------------------------------------------------------- render
    def render(self, world, cams, session, ui_surface, settings, dt=0.016, mode=None,
               ui_upload=True):
        """Render a complete frame (scene + effects + UI).

        cams: list of dicts with keys pos, yaw, pitch, pid (optional), fov (optional),
              shake (optional scalar).  Length 2 enables split screen.
        """
        ctx = self.ctx
        self.update_settings(settings)
        self.time += dt
        self._update_effects(dt)
        if self.world is not world:
            self.attach_world(world)
        theme = world.theme
        sky = theme["sky"]
        split = len(cams) > 1
        view_dist = float(self.view_distance)
        fog_color = sky["fog"]
        fog_start = max(10.0, view_dist * 0.18)
        fog_end = max(fog_start + 25.0, view_dist * 1.06)
        far = max(160.0, view_dist * 1.7)

        # ---------------------------------------------------------- scene pass
        self.scene_fbo.use()
        ctx.viewport = (0, 0, self.fw, self.fh)
        ctx.enable(moderngl.DEPTH_TEST)
        ctx.depth_func = "<="
        ctx.clear(float(fog_color[0]), float(fog_color[1]), float(fog_color[2]), 1.0, depth=1.0)

        for i, cam in enumerate(cams[:2]):
            if split:
                half = self.fw // 2
                vx = 0 if i == 0 else half
                vw = half if i == 0 else self.fw - half
                ctx.viewport = (vx, 0, vw, self.fh)
                aspect = vw / float(self.fh)
            else:
                ctx.viewport = (0, 0, self.fw, self.fh)
                aspect = self.fw / float(self.fh)
            fov = float(cam.get("fov", settings.get("fov", 82.0)))
            if split:
                fov = min(96.0, fov * 1.06)
            proj = perspective(fov, aspect, 0.08, far)
            pos = np.array(cam["pos"], dtype=np.float32)
            yaw = float(cam["yaw"])
            pitch = float(cam["pitch"])
            shake = float(cam.get("shake", 0.0))
            if shake > 0.001:
                t = self.time * 41.0
                yaw += math.sin(t * 1.3 + i) * 0.012 * shake
                pitch += math.cos(t * 1.7) * 0.010 * shake
                pos = pos + vec3(math.sin(t * 2.1) * 0.025 * shake, math.cos(t * 1.9) * 0.02 * shake, 0.0)
            fwd, right, up = camera_basis(yaw, pitch)
            view = _view_matrix(pos, fwd, right, up)
            view_proj = (proj @ view).astype(np.float32)
            tan_half = math.tan(math.radians(fov) * 0.5)

            # sky
            ctx.disable(moderngl.DEPTH_TEST)
            ctx.disable(moderngl.CULL_FACE)
            ctx.disable(moderngl.BLEND)
            if "u_fwd" in self.prog_sky:
                self.prog_sky["u_fwd"].value = tuple(float(v) for v in fwd)
                self.prog_sky["u_right"].value = tuple(float(v) for v in right)
                self.prog_sky["u_up"].value = tuple(float(v) for v in up)
            _set(self.prog_sky, "u_tan_half", tan_half)
            _set(self.prog_sky, "u_aspect", aspect)
            _set(self.prog_sky, "u_time", self.time)
            _set(self.prog_sky, "u_detail", float(self.sky_detail))
            self._sky_uniforms(sky)
            self.sky_vao.render(moderngl.TRIANGLES)

            # world + entities
            ctx.enable(moderngl.DEPTH_TEST)
            ctx.depth_func = "<="
            ctx.enable(moderngl.CULL_FACE)
            ctx.cull_face = "back"
            ctx.disable(moderngl.BLEND)
            _set_mat(self.prog_inst, "u_view_proj", view_proj)
            self._inst_uniforms(world, theme, fog_color, fog_start, fog_end, pos)
            if self.static_count:
                self.static_vao.render(moderngl.TRIANGLES, instances=self.static_count)
            entities = self._build_entities(session, cam.get("pid"), self.time, pos)
            n = entities.n
            if n:
                self.dyn_buf.write(entities.arr[:n].tobytes())
                self.dyn_vao.render(moderngl.TRIANGLES, instances=n)

            # viewmodel (no depth so it never clips into walls)
            vm = self._build_viewmodel(session, cam, self.time)
            n = vm.n
            if n:
                self.vm_buf.write(vm.arr[:n].tobytes())
                ctx.disable(moderngl.DEPTH_TEST)
                ctx.enable(moderngl.CULL_FACE)
                ctx.disable(moderngl.BLEND)
                self.vm_vao.render(moderngl.TRIANGLES, instances=n)

            # effects: tracer lines + additive point sprites (depth tested, no depth writes)
            if self.tracers or self.particles:
                ctx.enable(moderngl.DEPTH_TEST)
                ctx.depth_func = "<="
                ctx.disable(moderngl.CULL_FACE)
                ctx.enable(moderngl.BLEND)
                ctx.blend_func = (moderngl.SRC_ALPHA, moderngl.ONE)
                if self.tracers:
                    ctx.line_width = 2.0
                    _set_mat(self.prog_line, "u_view_proj", view_proj)
                    rows = self._build_lines()
                    if rows:
                        data = np.array(rows, dtype=np.float32)
                        if len(data) > self.line_cap * 2:
                            data = data[: self.line_cap * 2]
                        if len(data) // 2 > self.line_cap:
                            self._grow_line_cap(len(data) // 2)
                        self.line_buf.write(data.tobytes())
                        self.line_vao.render(moderngl.LINES, vertices=len(data))
                if self.particles:
                    _set_mat(self.prog_point, "u_view_proj", view_proj)
                    _set(self.prog_point, "u_point_scale", self.fh * 0.5 * float(proj[1, 1]))
                    rows = self._build_points()
                    if rows:
                        data = np.array(rows, dtype=np.float32)
                        if len(data) > self.point_cap:
                            self._grow_point_cap(len(data))
                        self.point_buf.write(data.tobytes())
                        self.point_vao.render(moderngl.POINTS, vertices=len(data))
                ctx.disable(moderngl.BLEND)

        # ------------------------------------------------------ composite pass
        ctx.screen.use()
        ctx.viewport = (0, 0, self.width, self.height)
        ctx.disable(moderngl.DEPTH_TEST)
        ctx.disable(moderngl.CULL_FACE)
        ctx.disable(moderngl.BLEND)
        self.scene_tex.use(0)
        _set(self.prog_comp, "u_scene", 0)
        _set(self.prog_comp, "u_texel", (1.0 / self.fw, 1.0 / self.fh))
        _set(self.prog_comp, "u_fxaa", 1.0 if self.fxaa else 0.0)
        _set(self.prog_comp, "u_split", 1.0 if split else 0.0)
        _set(self.prog_comp, "u_vignette", 0.26)
        self.comp_vao.render(moderngl.TRIANGLES)

        # --------------------------------------------------------- UI overlay
        if ui_surface is not None:
            self._draw_ui(ui_surface, ui_upload)

    def _draw_ui(self, surface, upload=True):
        ctx = self.ctx
        w, h = surface.get_size()
        if self.ui_tex is None or self.ui_size != (w, h):
            if self.ui_tex is not None:
                try:
                    self.ui_tex.release()
                except Exception:
                    pass
            self.ui_tex = ctx.texture((w, h), 4)
            self.ui_tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
            self.ui_tex.repeat_x = False
            self.ui_tex.repeat_y = False
            self.ui_size = (w, h)
            upload = True
        if upload:
            try:
                data = pygame.image.tobytes(surface, "RGBA", False)
                self.ui_tex.write(data)
            except Exception:
                return
        if self.ui_tex is None:
            return
        self.ui_tex.use(0)
        _set(self.prog_ui, "u_tex", 0)
        ctx.enable(moderngl.BLEND)
        ctx.blend_func = (moderngl.SRC_ALPHA, moderngl.ONE_MINUS_SRC_ALPHA)
        ctx.disable(moderngl.DEPTH_TEST)
        ctx.disable(moderngl.CULL_FACE)
        self.ui_vao.render(moderngl.TRIANGLES)
        ctx.disable(moderngl.BLEND)

    # ------------------------------------------------------------- uniforms
    def _sky_uniforms(self, sky):
        p = self.prog_sky
        for name, key in (("u_zenith", "zenith"), ("u_horizon", "horizon"), ("u_ground", "ground"),
                          ("u_sun_color", "sun_color"), ("u_fog_color", "fog")):
            if name in p:
                v = sky[key]
                p[name].value = (float(v[0]), float(v[1]), float(v[2]))
        if "u_sun_dir" in p:
            sd = normalize(np.array(sky["sun_dir"], dtype=np.float32))
            p["u_sun_dir"].value = (float(sd[0]), float(sd[1]), float(sd[2]))

    def _inst_uniforms(self, world, theme, fog_color, fog_start, fog_end, cam_pos):
        p = self.prog_inst
        if "u_sun_dir" in p:
            sd = normalize(np.array(theme["sun_dir"], dtype=np.float32))
            p["u_sun_dir"].value = (float(sd[0]), float(sd[1]), float(sd[2]))
        for name, key in (("u_sun_color", "sun_light"), ("u_ambient", "ambient"),
                          ("u_grid_color", "floor_grid")):
            if name in p:
                v = theme[key]
                p[name].value = (float(v[0]), float(v[1]), float(v[2]))
        if "u_fog_color" in p:
            p["u_fog_color"].value = (float(fog_color[0]), float(fog_color[1]), float(fog_color[2]))
        if "u_cam_pos" in p:
            p["u_cam_pos"].value = (float(cam_pos[0]), float(cam_pos[1]), float(cam_pos[2]))
        _set(p, "u_fog_start", float(fog_start))
        _set(p, "u_fog_end", float(fog_end))

    def _build_points(self):
        rows = []
        for p in self.particles:
            frac = max(0.0, min(1.0, p["life"] / p["max"]))
            a = p["color"][3] * min(1.0, frac * 1.8)
            rows.append((p["pos"][0], p["pos"][1], p["pos"][2],
                         p["color"][0], p["color"][1], p["color"][2], a, p["size"]))
            if len(rows) >= self.point_cap:
                break
        return rows

    def _build_lines(self):
        rows = []
        for t in self.tracers:
            frac = max(0.0, min(1.0, t["life"] / t["max"]))
            a = t["color"][3] * frac
            c = (t["color"][0], t["color"][1], t["color"][2], a)
            a0 = t["a"]
            b0 = t["b"]
            rows.append((a0[0], a0[1], a0[2], *c))
            rows.append((b0[0], b0[1], b0[2], *c))
            if len(rows) >= self.line_cap * 2:
                break
        return rows


def _view_matrix(eye, fwd, right, up):
    m = np.eye(4, dtype=np.float32)
    neg_f = -np.asarray(fwd, dtype=np.float32)
    m[0, :3] = right
    m[1, :3] = up
    m[2, :3] = neg_f
    m[0, 3] = -float(np.dot(right, eye))
    m[1, 3] = -float(np.dot(up, eye))
    m[2, 3] = float(np.dot(fwd, eye))
    return m
