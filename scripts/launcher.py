"""PyInstaller entry point. The command line uses the same main function."""

from imaster.__main__ import main

if __name__ == "__main__":
    raise SystemExit(main())
