# Demo production

Run these tools from `src/`, not from this directory. The assistant and unit tests do not need them. Read the script headers for commands and prerequisites. Recording requires a separate nested Hyprland session (`tests/nest.sh`), real Claude usage and the scenes' desktop apps. Use a dedicated test account and keep raw takes outside Git.

- `record.py` records sample scenes using the files here and the helpers under `tests/`.
- `wallpaper.py` generates an original blue and violet gradient from coordinates in each output directory. No wallpaper download is needed.
- `voices.py` creates synthetic narration; `render.py` assembles the clips. These scripts declare their own Python dependencies for `uv run`.

The existing README video and preview predate the new gradient. The original background image is not required for new recordings.
