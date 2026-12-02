"""Build the native sidecar and convert the existing brand mark to OS icon formats."""

import os
import sys
from pathlib import Path

from PIL import Image
from PyInstaller.__main__ import run

DESKTOP = Path(__file__).resolve().parent
APPS = DESKTOP.parent
CONFIG = APPS / "api" / "config"


def main() -> None:
    icons = DESKTOP / "build"
    icons.mkdir(exist_ok=True)
    source = APPS / "web" / "public" / "queflow-mark.png"
    with Image.open(source) as image:
        icon = image.convert("RGBA")
        if sys.platform == "win32":
            icon.resize((256, 256), Image.Resampling.LANCZOS).save(icons / "icon.ico")
        elif sys.platform == "darwin":
            icon.resize((1024, 1024), Image.Resampling.LANCZOS).save(icons / "icon.icns")

    run([
        "--name", "queflow-api", "--onefile", "--noconfirm", "--clean",
        "--distpath", str(DESKTOP / "dist" / "backend"),
        "--workpath", str(icons / "pyinstaller"), "--specpath", str(icons),
        "--paths", str(APPS / "api"),
        "--hidden-import", "sqlalchemy.dialects.sqlite.aiosqlite",
        "--hidden-import", "aiosqlite",
        "--collect-submodules", "fastmcp",
        "--collect-submodules", "burner_redis",
        "--copy-metadata", "fastmcp",
        "--add-data", f"{CONFIG / 'examples'}{os.pathsep}config/examples",
        "--add-data", f"{CONFIG / 'product-structure.schema.json'}"
        f"{os.pathsep}config",
        "--add-data", f"{DESKTOP / 'migrations'}{os.pathsep}migrations",
        str(DESKTOP / "backend.py"),
    ])


if __name__ == "__main__":
    main()
