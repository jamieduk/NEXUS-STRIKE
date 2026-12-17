"""Small numpy based 3D math helpers.

Convention: vectors are numpy float32 arrays, matrices are conventional
row-major arrays (translation in the last column).  ``gl_bytes`` transposes
row-major matrices so that OpenGL / GLSL reads them as column-major.
"""
from __future__ import annotations

import math
import numpy as np


def vec3(x=0.0, y=0.0, z=0.0):
    return np.array((x, y, z), dtype=np.float32)


def normalize(v):
    v = np.asarray(v, dtype=np.float32)
    n = float(np.linalg.norm(v))
    if n < 1e-8:
        return np.zeros_like(v)
    return v / n


def clamp(x, lo, hi):
    return lo if x < lo else hi if x > hi else x


def lerp(a, b, t):
    return a + (b - a) * t


def angle_diff(a, b):
    """Shortest signed difference a - b in radians."""
    d = (a - b + math.pi) % (math.tau) - math.pi
    return d


def smoothstep(e0, e1, x):
    t = clamp((x - e0) / (e1 - e0) if e1 != e0 else 0.0, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def perspective(fovy_deg, aspect, near=0.08, far=260.0):
    f = 1.0 / math.tan(math.radians(fovy_deg) * 0.5)
    m = np.zeros((4, 4), dtype=np.float32)
    m[0, 0] = f / max(aspect, 1e-4)
    m[1, 1] = f
    m[2, 2] = (far + near) / (near - far)
    m[2, 3] = (2.0 * far * near) / (near - far)
    m[3, 2] = -1.0
    return m


def look_at(eye, center, up=(0.0, 1.0, 0.0)):
    eye = np.asarray(eye, dtype=np.float32)
    center = np.asarray(center, dtype=np.float32)
    f = normalize(center - eye)
    s = normalize(np.cross(f, np.asarray(up, dtype=np.float32)))
    if np.linalg.norm(s) < 1e-6:
        s = vec3(1.0, 0.0, 0.0)
    u = np.cross(s, f)
    m = np.eye(4, dtype=np.float32)
    m[0, :3] = s
    m[1, :3] = u
    m[2, :3] = -f
    m[0, 3] = -float(np.dot(s, eye))
    m[1, 3] = -float(np.dot(u, eye))
    m[2, 3] = float(np.dot(f, eye))
    return m


def camera_basis(yaw, pitch):
    cp = math.cos(pitch)
    fwd = vec3(math.sin(yaw) * cp, math.sin(pitch), -math.cos(yaw) * cp)
    right = vec3(math.cos(yaw), 0.0, math.sin(yaw))
    up = np.cross(right, fwd).astype(np.float32)
    return fwd, right, up


def view_matrix(eye, yaw, pitch):
    fwd, _, _ = camera_basis(yaw, pitch)
    return look_at(eye, np.asarray(eye, dtype=np.float32) + fwd)


def gl_bytes(m):
    return np.ascontiguousarray(np.asarray(m, dtype=np.float32).T).tobytes()


def basis_matrix(right, up, fwd):
    """3x3 matrix whose columns are right, up, fwd."""
    return np.stack((right, up, fwd), axis=1).astype(np.float32)


def rotation_y_columns(yaw):
    """Rotation columns for model facing -Z turned by yaw (see Session)."""
    c, s = math.cos(yaw), math.sin(yaw)
    return (
        np.array((c, 0.0, s), dtype=np.float32),
        np.array((0.0, 1.0, 0.0), dtype=np.float32),
        np.array((-s, 0.0, c), dtype=np.float32),
    )


def rotation_columns(yaw=0.0, pitch=0.0, roll=0.0):
    cy, sy = math.cos(yaw), math.sin(yaw)
    cx, sx = math.cos(pitch), math.sin(pitch)
    cz, sz = math.cos(roll), math.sin(roll)
    # Model facing -Z; columns map local +X to camera-right and local -Z to forward.
    ry = np.array(((cy, 0.0, -sy), (0.0, 1.0, 0.0), (sy, 0.0, cy)), dtype=np.float32)
    rx = np.array(((1.0, 0.0, 0.0), (0.0, cx, -sx), (0.0, sx, cx)), dtype=np.float32)
    rz = np.array(((cz, -sz, 0.0), (sz, cz, 0.0), (0.0, 0.0, 1.0)), dtype=np.float32)
    m = ry @ rx @ rz
    return m[:, 0].copy(), m[:, 1].copy(), m[:, 2].copy()


def make_instance(pos, size, color, yaw=0.0, pitch=0.0, roll=0.0, emissive=0.0, flag=0.0):
    """Return 18 floats for the instanced cube buffer.

    Layout: m0(3) m1(3) m2(3) trans(3) rgba(4) emissive(1) flag(1)
    """
    c0, c1, c2 = rotation_columns(yaw, pitch, roll)
    sx, sy, sz = size
    out = np.empty(18, dtype=np.float32)
    out[0:3] = c0 * sx
    out[3:6] = c1 * sy
    out[6:9] = c2 * sz
    out[9:12] = pos
    out[12:16] = color
    out[16] = emissive
    out[17] = flag
    return out


def ray_aabb(origin, direction, bmin, bmax, max_t=1e9):
    """Slab intersection. Returns (t, normal, hit) ; t is max_t when missed."""
    origin = np.asarray(origin, dtype=np.float64)
    direction = np.asarray(direction, dtype=np.float64)
    bmin = np.asarray(bmin, dtype=np.float64)
    bmax = np.asarray(bmax, dtype=np.float64)
    tmin = 0.0
    tmax = max_t
    normal = np.zeros(3, dtype=np.float64)
    axis = -1
    sign = 0.0
    for i in range(3):
        d = direction[i]
        if abs(d) < 1e-9:
            if origin[i] < bmin[i] or origin[i] > bmax[i]:
                return max_t, None, False
            continue
        inv = 1.0 / d
        t1 = (bmin[i] - origin[i]) * inv
        t2 = (bmax[i] - origin[i]) * inv
        s = -1.0
        if t1 > t2:
            t1, t2 = t2, t1
            s = 1.0
        if t1 > tmin:
            tmin = t1
            normal = np.zeros(3)
            normal[i] = s
            axis = i
            sign = s
        if t2 < tmax:
            tmax = t2
        if tmin > tmax:
            return max_t, None, False
    if tmin < 0.0:
        return max_t, None, False
    if axis < 0:
        return max_t, None, False
    return float(tmin), normal.astype(np.float32), True
