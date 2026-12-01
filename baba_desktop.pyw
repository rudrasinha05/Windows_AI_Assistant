"""Double-click (or Windows sign-in) starter for BABA desktop: tray + top-center indicator, no console window."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.chdir(HERE)
from baba5.desktop import main  # noqa: E402

raise SystemExit(main())
