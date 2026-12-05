#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
version="$1"
package_root="$2"
test -x "$package_root/opt/ai-arcade/runtime/bin/python3"
install -d "$package_root/DEBIAN" "$package_root/usr/bin" "$package_root/usr/share/applications"
cat > "$package_root/DEBIAN/control" <<EOF
Package: ai-arcade
Version: $version
Section: games
Priority: optional
Architecture: amd64
Depends: libc6 (>= 2.39), libstdc++6, libgcc-s1, ca-certificates, xdg-utils
Maintainer: AI Arcade maintainers
Description: AI Arcade with three local model-powered games
EOF
cat > "$package_root/usr/bin/ai-arcade" <<'EOF'
#!/bin/sh
exec /opt/ai-arcade/runtime/bin/python3 -B /opt/ai-arcade/launcher.py "$@"
EOF
chmod 755 "$package_root/usr/bin/ai-arcade"
cat > "$package_root/usr/share/applications/ai-arcade.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=AI Arcade
Exec=ai-arcade
Terminal=true
Categories=Game;
Actions=Settings;

[Desktop Action Settings]
Name=AI Arcade Settings
Exec=ai-arcade --setup
EOF
dpkg-deb --root-owner-group --build "$package_root" "dist/AI-Arcade-Linux-amd64.deb"

