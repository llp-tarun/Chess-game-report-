# Stockfish integration status

- The app uses `python-chess` UCI support and runs analysis on a background thread.
- No Stockfish executable is included yet.
- The user's tested Pydroid runtime is 32-bit ARM (`armeabi-v7a`); the previously tested engine is 64-bit AArch64 and incompatible.
- Before enabling bundled Android analysis, obtain/build an ARMv7-compatible executable, verify its licence and source, package it in the app's private executable area, set executable permissions where Android permits, and test `uci`/`isready` on the actual phone.
- Do not use the existing ARM64 file as the engine on this phone.
