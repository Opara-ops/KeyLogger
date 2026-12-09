"""Application entry point; --self-test never opens a real listener."""

import argparse


def main(argv=None):
    parser = argparse.ArgumentParser(description="Visible keyboard recording sessions")
    parser.add_argument("--self-test", action="store_true", help="Run a synthetic smoke test without monitoring the keyboard")
    parser.add_argument("--version", action="store_true", help="Show app version")
    args = parser.parse_args(argv)
    if args.version:
        from . import __version__
        print(__version__)
        return 0
    if args.self_test:
        from .selftest import run
        run()
        print("Synthetic self-test passed. No keyboard listener was started.")
        return 0
    from .app import run
    run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
