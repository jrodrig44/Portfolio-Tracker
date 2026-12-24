"""Test package. Importing any ``tests.*`` module isolates the suite from the ambient production ``.env``."""
import os

os.environ.setdefault("PORTFOLIO_TRACKER_SKIP_DOTENV", "1")
