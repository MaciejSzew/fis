"""Przywraca ustawienia procesora po twardym zabiciu sterownika (np. kill -9)."""
import argparse
import sys
from pathlib import Path

from fuzzy_cpu import sysfs
from fuzzy_cpu.controller import DEFAULT_STATE_PATH, load_state


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default="/")
    parser.add_argument("--state", default=str(DEFAULT_STATE_PATH))
    args = parser.parse_args(argv)
    state_path = Path(args.state)
    if not state_path.exists():
        print(f"Brak pliku stanu {state_path}: nie ma czego przywracać.")
        return 1
    sysfs.restore_state(Path(args.root), load_state(state_path))
    state_path.unlink()
    print("Przywrócono ustawienia procesora.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
