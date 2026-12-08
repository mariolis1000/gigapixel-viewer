#!/usr/bin/env bash
# SPDX-License-Identifier: BSD-3-Clause
# Install/refresh the "Gigapixel Viewer" application entry and icon for the
# current user, so it appears in file managers' "Open With" menus.
set -euo pipefail

DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
APPS="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
ICONS="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps"

mkdir -p "$APPS" "$ICONS"

cat > "$APPS/gigapixel-viewer.desktop" <<EOF
[Desktop Entry]
Type=Application
Version=1.0
Name=Gigapixel Viewer
GenericName=Gigapixel Image Viewer
Comment=Pan and zoom huge images at full resolution on the GPU
Exec=$DIR/view-gigapixel.sh %f
TryExec=$DIR/view-gigapixel.sh
Icon=gigapixel-viewer
Terminal=false
Categories=Graphics;Viewer;
MimeType=image/tiff;image/png;image/jpeg;image/webp;image/bmp;image/gif;image/avif;image/heif;image/x-portable-pixmap;image/x-portable-anymap;
StartupNotify=true
StartupWMClass=view_gigapixel.py
EOF

chmod +x "$APPS/gigapixel-viewer.desktop"
cp -f "$DIR/assets/gigapixel-viewer.svg" "$ICONS/gigapixel-viewer.svg"

update-desktop-database "$APPS" >/dev/null 2>&1 || true
gtk-update-icon-cache -f -t "$(dirname "$(dirname "$ICONS")")" >/dev/null 2>&1 || true
if command -v kbuildsycoca6 >/dev/null 2>&1; then
    kbuildsycoca6 >/dev/null 2>&1 || true
elif command -v kbuildsycoca5 >/dev/null 2>&1; then
    kbuildsycoca5 >/dev/null 2>&1 || true
fi

echo "Installed Gigapixel Viewer:"
echo "  $APPS/gigapixel-viewer.desktop"
echo "  $ICONS/gigapixel-viewer.svg"
echo
echo "Optional, make it the default for TIFFs:"
echo "  xdg-mime default gigapixel-viewer.desktop image/tiff"
