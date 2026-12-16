"""Lets `python -m headroom` work where a launcher is blocked."""

from headroom.cli import main

raise SystemExit(main())
