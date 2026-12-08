#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""
view_gigapixel.py - pan/zoom viewer for huge images.

The image is decoded once and uploaded to the GPU as a grid of FULL-RESOLUTION
textures.  There is no pyramid, no mipmap, no LOD: every zoom level is sampled
from the same full-resolution texels.

  * zoom to 100%  -> 1 image pixel == 1 screen pixel (nearest, no filtering)
  * zoom in       -> nearest sampling (blocks), still no interpolation
  * zoom out      -> unavoidable minification of the full-res data (toggle with N)

Usage:
    view_gigapixel.py IMAGE [--size 1600x1000] [--fullscreen] [--smooth]
"""
import argparse
import ctypes
import os
import sys
import time

import numpy as np
import pyvips

os.environ.setdefault("SDL_VIDEO_CENTERED", "1")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")


def parse_size(s):
    w, h = s.lower().split("x")
    return int(w), int(h)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("image")
    ap.add_argument("--size", default="1800x1000")
    ap.add_argument("--fullscreen", action="store_true")
    ap.add_argument("--smooth", action="store_true", help="start with linear filtering")
    ap.add_argument("--crop", nargs=4, type=int, metavar=("X", "Y", "W", "H"),
                    help="(debug) only load this region")
    ap.add_argument("--selftest", metavar="OUT.png",
                    help="render one 100%% frame, save it, compare with source, exit")
    args = ap.parse_args()

    src = pyvips.Image.new_from_file(args.image, access="random")
    if args.crop:
        x, y, w, h = args.crop
        src = src.crop(x, y, w, h)
    # normalise to RGB / RGBA for the GPU uploader
    if src.interpretation == "cmyk":
        src = src.colourspace("srgb")
    if src.bands == 1:
        src = src.bandjoin([src, src])
    elif src.bands == 2:
        g = src[0]
        src = g.bandjoin([g, g])
    W, H = src.width, src.height
    print(f"image: {W} x {H} = {W * H / 1e6:.1f} MP, {src.bands} bands")
    print(f"full-res footprint: {W * H * 4 / 1e9:.2f} GB in VRAM (RGBA8)")

    import pygame
    from OpenGL import GL

    pygame.init()
    flags = pygame.OPENGL | pygame.DOUBLEBUF
    if args.fullscreen:
        flags |= pygame.FULLSCREEN
    win_w, win_h = parse_size(args.size)
    try:
        pygame.display.set_mode((win_w, win_h), flags, vsync=1)
    except (TypeError, pygame.error):
        pygame.display.set_mode((win_w, win_h), flags)
    pygame.display.set_caption("Loading...")
    print("GL:", GL.glGetString(GL.GL_RENDERER).decode())

    max_tex = int(GL.glGetIntegerv(GL.GL_MAX_TEXTURE_SIZE))
    TILE = min(16384, max_tex)
    cols = (W + TILE - 1) // TILE
    rows = (H + TILE - 1) // TILE
    BAND = 4096
    print(f"tile={TILE}  grid={cols}x{rows}  textures={cols * rows}")

    # ---- allocate full-res textures -------------------------------------
    textures = [[None] * cols for _ in range(rows)]
    for r in range(rows):
        for c in range(cols):
            tw = min(TILE, W - c * TILE)
            th = min(TILE, H - r * TILE)
            tex = GL.glGenTextures(1)
            GL.glBindTexture(GL.GL_TEXTURE_2D, tex)
            for pname, val in ((GL.GL_TEXTURE_WRAP_S, GL.GL_CLAMP_TO_EDGE),
                               (GL.GL_TEXTURE_WRAP_T, GL.GL_CLAMP_TO_EDGE),
                               (GL.GL_TEXTURE_MIN_FILTER, GL.GL_LINEAR),
                               (GL.GL_TEXTURE_MAG_FILTER, GL.GL_NEAREST)):
                GL.glTexParameteri(GL.GL_TEXTURE_2D, pname, val)
            GL.glTexImage2D(GL.GL_TEXTURE_2D, 0, GL.GL_RGBA8, tw, th, 0,
                            GL.GL_RGBA, GL.GL_UNSIGNED_BYTE, None)
            err = GL.glGetError()
            if err:
                print(f"GL alloc error {err} on tile {r},{c}")
            textures[r][c] = (tex, tw, th, c * TILE, r * TILE)
    GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
    GL.glPixelStorei(GL.GL_UNPACK_ALIGNMENT, 1)

    # ---- status / progress ----------------------------------------------
    def draw_status(frac, msg):
        sw, sh = pygame.display.get_window_size()
        GL.glViewport(0, 0, sw, sh)
        GL.glClearColor(0.06, 0.06, 0.07, 1.0)
        GL.glClear(GL.GL_COLOR_BUFFER_BIT)
        GL.glMatrixMode(GL.GL_PROJECTION)
        GL.glLoadIdentity()
        GL.glOrtho(0, 1, 0, 1, -1, 1)
        GL.glMatrixMode(GL.GL_MODELVIEW)
        GL.glLoadIdentity()
        GL.glDisable(GL.GL_TEXTURE_2D)
        GL.glColor4f(0.18, 0.18, 0.20, 1.0)
        GL.glBegin(GL.GL_QUADS)
        GL.glVertex2f(0.1, 0.45)
        GL.glVertex2f(0.9, 0.45)
        GL.glVertex2f(0.9, 0.55)
        GL.glVertex2f(0.1, 0.55)
        GL.glEnd()
        GL.glColor4f(0.30, 0.65, 1.0, 1.0)
        GL.glBegin(GL.GL_QUADS)
        GL.glVertex2f(0.1, 0.45)
        GL.glVertex2f(0.1 + 0.8 * max(0.0, min(1.0, frac)), 0.45)
        GL.glVertex2f(0.1 + 0.8 * max(0.0, min(1.0, frac)), 0.55)
        GL.glVertex2f(0.1, 0.55)
        GL.glEnd()
        pygame.display.flip()
        pygame.display.set_caption(msg)
        print(msg, flush=True)

    # ---- decode + upload, band by band ---------------------------------
    t_start = time.time()
    draw_status(0.0, "Decoding and uploading to VRAM...")
    for y0 in range(0, H, BAND):
        bh = min(BAND, H - y0)
        r = y0 // TILE
        ty = y0 - r * TILE
        band = src.crop(0, y0, W, bh)
        buf = band.write_to_memory()
        arr = np.frombuffer(buf, dtype=np.uint8).reshape(bh, W, src.bands)
        if src.bands == 3:
            pass
        elif src.bands == 4:
            arr = arr[:, :, :3]
        for c in range(cols):
            x0 = c * TILE
            tw = min(TILE, W - x0)
            sub = np.ascontiguousarray(arr[:, x0:x0 + tw, :3])
            tex = textures[r][c][0]
            GL.glBindTexture(GL.GL_TEXTURE_2D, tex)
            GL.glTexSubImage2D(GL.GL_TEXTURE_2D, 0, 0, ty, tw, bh,
                               GL.GL_RGB, GL.GL_UNSIGNED_BYTE, sub)
            err = GL.glGetError()
            if err:
                print(f"GL upload error {err} at band {y0} col {c}")
            del sub
        del arr, buf, band
        frac = (y0 + bh) / H
        draw_status(frac, f"Uploading... {frac * 100:.0f}%   "
                          f"({(y0 + bh) * W * 4 / 1e9:.1f} GB resident)")
    GL.glFinish()
    print(f"loaded in {time.time() - t_start:.1f}s")

    # ---- camera ---------------------------------------------------------
    def win_size():
        return pygame.display.get_window_size()

    sw, sh = win_size()
    fit = min(sw / W, sh / H)
    s = fit
    cx, cy = W / 2.0, H / 2.0
    nearest = not args.smooth
    min_s = fit * 0.25
    max_s = 64.0

    def clamp_s(v):
        return max(min_s, min(max_s, v))

    def zoom_at(mx, my, factor):
        nonlocal s, cx, cy
        sw, sh = win_size()
        ix = (mx - sw / 2.0) / s + cx
        iy = (my - sh / 2.0) / s + cy
        s = clamp_s(s * factor)
        cx = ix - (mx - sw / 2.0) / s
        cy = iy - (my - sh / 2.0) / s

    def caption():
        pygame.display.set_caption(
            f"NASA {W}x{H}  |  {s * 100:.1f}%  |  center {cx:.0f},{cy:.0f}  |  "
            f"{'nearest (raw pixels)' if nearest else 'smooth'}"
        )

    def render(flip=True):
        sw, sh = win_size()
        GL.glViewport(0, 0, sw, sh)
        GL.glClearColor(0.06, 0.06, 0.07, 1.0)
        GL.glClear(GL.GL_COLOR_BUFFER_BIT)
        GL.glMatrixMode(GL.GL_PROJECTION)
        GL.glLoadIdentity()
        GL.glOrtho(0, sw, sh, 0, -1, 1)   # y down, image-style
        GL.glMatrixMode(GL.GL_MODELVIEW)
        GL.glLoadIdentity()
        GL.glDisable(GL.GL_DEPTH_TEST)
        GL.glDisable(GL.GL_BLEND)
        GL.glEnable(GL.GL_TEXTURE_2D)
        GL.glTexEnvf(GL.GL_TEXTURE_ENV, GL.GL_TEXTURE_ENV_MODE, GL.GL_REPLACE)
        filt = GL.GL_NEAREST if nearest else GL.GL_LINEAR
        for r in range(rows):
            for c in range(cols):
                tex, tw, th, x0, y0 = textures[r][c]
                sx0 = (x0 - cx) * s + sw / 2.0
                sy0 = (y0 - cy) * s + sh / 2.0
                sx1 = (x0 + tw - cx) * s + sw / 2.0
                sy1 = (y0 + th - cy) * s + sh / 2.0
                if sx1 < 0 or sy1 < 0 or sx0 > sw or sy0 > sh:
                    continue
                GL.glBindTexture(GL.GL_TEXTURE_2D, tex)
                GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, filt)
                GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MAG_FILTER, filt)
                GL.glBegin(GL.GL_QUADS)
                GL.glTexCoord2f(0.0, 0.0); GL.glVertex2f(sx0, sy0)
                GL.glTexCoord2f(1.0, 0.0); GL.glVertex2f(sx1, sy0)
                GL.glTexCoord2f(1.0, 1.0); GL.glVertex2f(sx1, sy1)
                GL.glTexCoord2f(0.0, 1.0); GL.glVertex2f(sx0, sy1)
                GL.glEnd()
        if flip:
            pygame.display.flip()

    # ---- self test ------------------------------------------------------
    if args.selftest:
        s = 1.0
        cx, cy = W / 2.0, H / 2.0
        render(flip=False)
        sw, sh = win_size()
        GL.glPixelStorei(GL.GL_PACK_ALIGNMENT, 1)
        raw = GL.glReadPixels(0, 0, sw, sh, GL.GL_RGB, GL.GL_UNSIGNED_BYTE)
        shot = np.frombuffer(raw, dtype=np.uint8).reshape(sh, sw, 3)[::-1]
        pyvips.Image.new_from_memory(shot.tobytes(), sw, sh, 3, "uchar") \
              .write_to_file(args.selftest)
        # compare central 200x200 with the source at 1:1
        sx = int(round(cx - sw / 2.0))
        sy = int(round(cy - sh / 2.0))
        bx, by, bs = sw // 2 - 100, sh // 2 - 100, 200
        ref = np.frombuffer(
            src.crop(sx + bx, sy + by, bs, bs).write_to_memory(),
            dtype=np.uint8).reshape(bs, bs, 3)
        got = shot[by:by + bs, bx:bx + bs]
        diff = np.abs(got.astype(np.int16) - ref.astype(np.int16))
        print(f"selftest: mean|diff|={diff.mean():.3f}  max={diff.max()}  "
              f"size={sw}x{sh} -> {args.selftest}")
        pygame.quit()
        return 0

    # ---- main loop ------------------------------------------------------
    caption()
    drag = None
    running = True
    clock = pygame.time.Clock()
    while running:
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                running = False
            elif ev.type == pygame.KEYDOWN:
                sw, sh = win_size()
                if ev.key in (pygame.K_ESCAPE, pygame.K_q):
                    running = False
                elif ev.key == pygame.K_f:
                    s = min(sw / W, sh / H)
                    cx, cy = W / 2.0, H / 2.0
                elif ev.key == pygame.K_1:
                    s = 1.0
                elif ev.key in (pygame.K_PLUS, pygame.K_EQUALS, pygame.K_KP_PLUS):
                    zoom_at(sw / 2.0, sh / 2.0, 1.25)
                elif ev.key in (pygame.K_MINUS, pygame.K_KP_MINUS):
                    zoom_at(sw / 2.0, sh / 2.0, 1 / 1.25)
                elif ev.key == pygame.K_n:
                    nearest = not nearest
                elif ev.key == pygame.K_HOME:
                    cx, cy = W / 2.0, H / 2.0
                elif ev.key in (pygame.K_LEFT, pygame.K_RIGHT,
                                pygame.K_UP, pygame.K_DOWN):
                    step = 0.15 * sh / s
                    if ev.key == pygame.K_LEFT:
                        cx -= step
                    elif ev.key == pygame.K_RIGHT:
                        cx += step
                    elif ev.key == pygame.K_UP:
                        cy -= step
                    else:
                        cy += step
                caption()
            elif ev.type == pygame.MOUSEWHEEL:
                mx, my = pygame.mouse.get_pos()
                zoom_at(mx, my, 1.25 ** ev.y)
                caption()
            elif ev.type == pygame.MOUSEBUTTONDOWN:
                if ev.button in (1, 2, 3):
                    drag = ev.button
                elif ev.button == 4:
                    mx, my = pygame.mouse.get_pos()
                    zoom_at(mx, my, 1.25)
                    caption()
                elif ev.button == 5:
                    mx, my = pygame.mouse.get_pos()
                    zoom_at(mx, my, 1 / 1.25)
                    caption()
            elif ev.type == pygame.MOUSEBUTTONUP:
                if ev.button == drag:
                    drag = None
            elif ev.type == pygame.MOUSEMOTION and drag is not None:
                cx -= ev.rel[0] / s
                cy -= ev.rel[1] / s
                caption()

        render()
        clock.tick(60)

    pygame.quit()
    return 0


if __name__ == "__main__":
    sys.exit(main())
