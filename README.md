# Gigapixel Viewer

[![License: BSD-3-Clause](https://img.shields.io/badge/License-BSD_3--Clause-blue.svg)](LICENSE)

A GPU-powered pan/zoom viewer for **gigapixel images** that keeps the entire
image at **full resolution in VRAM**. No tile pyramid, no mipmaps, no
level-of-detail switching: every view is sampled from the same full-resolution
texels.

Built for images that normal viewers choke on — e.g. `45680 x 28406` (~1.3 GP,
~3.9 GB as 8-bit RGB). At 100% zoom, one image pixel maps to exactly one screen
pixel (verified pixel-exact against the source).

## Why

Pyramid/LOD viewers (QGIS, map tilers, most image viewers) swap in lower-resolution
levels as you zoom out or move around. This viewer instead uploads the whole
image once as full-resolution textures and treats pan/zoom as a camera transform.
The trade-off is memory (~4 bytes per pixel of VRAM) and aliasing when zoomed out
(no mipmaps).

## Requirements

- Linux with OpenGL 2.1+ (tested on an AMD RX 6800 / Mesa, 16 GB VRAM)
- Python 3.10+
- VRAM: about `width * height * 4` bytes (1.3 GP -> ~5.2 GB)
- Python packages: `pyvips[binary]`, `pygame`, `PyOpenGL`, `numpy`

`pyvips[binary]` bundles libvips. On platforms without that wheel, install
libvips through your package manager and use plain `pyvips`.

## Install

```bash
git clone git@github.com:mariolis1000/gigapixel-viewer.git
cd gigapixel-viewer

python3 -m venv "$HOME/.local/share/gigapixel-viewer/venv"
"$HOME/.local/share/gigapixel-viewer/venv/bin/pip" install -r requirements.txt

# optional: add "Gigapixel Viewer" to your file manager's Open With menu
./install-desktop.sh
```

## Run

```bash
./view-gigapixel.sh /path/to/huge-image.tif
./view-gigapixel.sh image.tif --size 2000x1200
./view-gigapixel.sh image.tif --fullscreen
```

Set `GIGAPIXEL_VENV=/path/to/venv` to use a different Python environment.

## Controls

| Input | Action |
| --- | --- |
| Drag (left/middle/right mouse) | Pan |
| Mouse wheel | Zoom under the cursor |
| `1` | Zoom to 100% (exact 1:1 pixels) |
| `f` | Fit the whole image |
| `n` | Toggle nearest (raw) / smooth filtering |
| `+` / `-` | Zoom in / out |
| Arrow keys | Pan |
| `Home` | Recenter |
| `Esc` / `q` | Quit |

## How it works

1. libvips decodes the source in horizontal bands.
2. Each band is uploaded into a grid of full-resolution textures, each no larger
   than `GL_MAX_TEXTURE_SIZE` (16384 on most modern GPUs). This is a grid of
   full-resolution tiles, **not** a pyramid.
3. Rendering is one orthographic camera; each tile is a textured quad.
4. Filtering defaults to `GL_NEAREST` everywhere, so zooming in enlarges pixels
   without interpolation. `n` switches to linear filtering.

Because there are no mipmaps, zoomed-out views alias on fine detail. That is the
deliberate cost of refusing level-of-detail.

## Notes

- Load time is dominated by decompressing the source file (~20 s for a 2.2 GB
  Deflate-compressed TIFF on the test machine).
- Each running instance uses roughly 4 bytes/pixel of VRAM. Opening several huge
  images at once can exhaust VRAM.
- The source image is opened read-only and is never modified.
- Input formats are whatever libvips supports (TIFF/BigTIFF, PNG, JPEG, WebP,
  GIF, AVIF, ...).

## License

BSD 3-Clause. See [LICENSE](LICENSE).

You may use, modify, and redistribute this software, including commercially and
in closed-source projects. Redistributions must keep the copyright notice, and
you may not use the author's name to endorse a derivative without permission.
