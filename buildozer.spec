[app]
title = Chess Review Lab
package.name = chessreviewlab
package.domain = org.chessreview
source.dir = .
source.include_exts = py,png,jpg,kv,atlas,ttf,txt,md
version = 1.0.0
orientation = portrait
fullscreen = 0

# Target phone userspace is 32-bit ARM; this does not bundle Stockfish.
requirements = python3,kivy,kivymd,python-chess
android.api = 35
android.minapi = 24
android.ndk = 28c
android.archs = armeabi-v7a
android.accept_sdk_license = True

[buildozer]
log_level = 2
warn_on_root = 1
