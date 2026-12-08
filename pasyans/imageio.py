
def iter_frames(path: str | pathlib.Path) -> Iterator[tuple[Image.Image, int]]:
    \"\"\"Yield (frame, duration_ms) tuples from *path*; handle GIF/PNG/APNG uniformly.
    \"\"\"
    path = pathlib.Path(path)
    try:
        with Image.open(path) as im:
            if im.is_animated:
                for frame in range(im.n_frames):
                    im.seek(frame)
                    yield (im.copy(), im.info.get('duration', 0))
            else:
                yield (im.copy(), 0)
    except Exception as exc:
        raise ImageReadError(f'{path}: {exc}') from exc
