"""Voice service: `python -m antik_remote.voice` or the antik-voice command."""

import sys

from antik_remote.voice.service import main as service_main


def main(argv=None) -> int:
    return service_main(argv)


if __name__ == "__main__":
    sys.exit(main())
