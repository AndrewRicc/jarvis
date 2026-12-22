#!/bin/sh
# Turns dist/Jarvis into a .deb and a .tar.gz. Usage: packaging/linux.sh 1.0.0
set -eu
version=$1
root=build/deb
rm -rf "$root"
mkdir -p "$root/DEBIAN" "$root/opt" "$root/usr/bin" "$root/usr/share/applications" "$root/usr/share/pixmaps"
cp -a dist/Jarvis "$root/opt/jarvis"
ln -s /opt/jarvis/Jarvis "$root/usr/bin/jarvis"
cp build/jarvis.png "$root/usr/share/pixmaps/jarvis.png"
cat > "$root/usr/share/applications/jarvis.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Jarvis
Exec=/usr/bin/jarvis
Icon=jarvis
Categories=Utility;
EOF
cat > "$root/DEBIAN/control" <<EOF
Package: jarvis
Version: $version
Architecture: amd64
Maintainer: AndrewRicc <noreply@github.com>
Depends: libportaudio2, libxcb-cursor0, libnss3, xdg-utils
Description: Voice assistant connected to Claude Code
EOF
dpkg-deb --build --root-owner-group "$root" "dist/Jarvis-$version-linux-amd64.deb"
tar -C dist -czf "dist/Jarvis-$version-linux-x86_64.tar.gz" Jarvis
