"""Fresh-display directory handler. Accept just one user-selected Boltex folder."""
from pathlib import Path
import os
import sys
from urllib.parse import unquote, urlsplit


def checked_folder(arg, home):
    uri = urlsplit(arg)
    if uri.scheme not in ('', 'file') or uri.netloc or uri.query or uri.fragment:
        raise ValueError("local folder required")
    path = Path(unquote(uri.path) if uri.scheme else arg)
    if (not path.is_absolute() or path.resolve(strict=True) != path or
            not path.is_relative_to(home) or not path.is_dir() or
            not any('bolt' in part.lower() for part in path.relative_to(home).parts) or
            path.stat().st_uid != os.getuid()):
        raise ValueError("unexpected directory")
    return path


if __name__ == '__main__':
    root = Path('/tmp/window')
    if (os.getuid() != 1000 or Path.home() != root/'home' or not Path('/.dockerenv').exists()
            or len(sys.argv) != 2 or not (root/'await-folder').is_file()):
        sys.exit(1)
    path = checked_folder(sys.argv[1], root/'home')
    with (root/'chosen').open('x') as f:
        f.write(str(path))
