import asyncio
import os
import sys
from pathlib import Path

from .contracts import AppError, ROOT
from .server import serve


async def main():
    configured_root = os.environ.get("CHRONOSCRIBBLE_DATA_DIR") or os.environ.get("OMNISCRIBE_DATA_DIR")
    root = Path(configured_root or ".chronoscribble-python")
    if not configured_root and not (root.exists() or Path(f"{root}.restore-switch.json").exists()):
        legacy_root = Path(".omniscribe-python")
        if legacy_root.exists() or Path(f"{legacy_root}.restore-switch.json").exists():
            root = legacy_root
    port = int(os.environ.get("CHRONOSCRIBBLE_PORT") or os.environ.get("OMNISCRIBE_PORT") or "32141")
    async with serve(root, port) as app:
        if (ROOT / "dist" / "web" / "index.html").is_file():
            print(f"Chronoscribble is running at {app.origin}. Open {root / 'launch.html'}.", flush=True)
        else:
            print(f"Chronoscribble API is running at {app.origin}. Run npm run build to add the browser UI and fonts.", flush=True)
        await asyncio.Event().wait()


try:
    asyncio.run(main())
except KeyboardInterrupt:
    pass
except (AppError, OSError, ValueError) as error:
    print(f"Chronoscribble could not start: {error}", file=sys.stderr)
    raise SystemExit(1) from None
