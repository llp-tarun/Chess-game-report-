[app]

# Chess Review Lab - Android application
title = Chess Review Lab
package.name = chessreviewlab
package.domain = com.chessreviewlab
version = 1.0.0

android.accept_sdk_license = True
android.skip_update = False

# Keep main.py and the project modules in source.dir.
source.dir = .
source.include_exts = py,kv,png,jpg,jpeg,atlas,ttf,otf,pgn,txt,json
source.exclude_dirs = .git,.buildozer,bin,__pycache__,tests

description = Analyze chess games with Stockfish, review every move, inspect the evaluation graph, and view game statistics.
icon.filename = %(source.dir)s/assets/icon/Icon.jpg
presplash.filename = %(source.dir)s/assets/icon/Loading.jpg
orientation = portrait
fullscreen = 0

# Stockfish is downloaded by the app, so internet access is required.
android.permissions = INTERNET, READ_EXTERNAL_STORAGE, WRITE_EXTERNAL_STORAGE

# Android 10 compatibility for the existing external-storage file chooser.
# API 28 retains legacy external-storage behaviour on Android 10.
android.api = 33
android.minapi = 21
android.ndk_api = 21

# Build for the phone's 32-bit ARM userspace.
android.archs = armeabi-v7a

p4a.bootstrap = sdl2
requirements = python3,kivy==2.3.1,kivymd==1.2.0,python-chess

[buildozer]
log_level = 2
warn_on_root = 1
