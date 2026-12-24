"""Isolate the regression suite from the ambient production configuration.

Unittest imports modules alphabetically during discovery, so this module runs its
import-time guard before any application module initializes the project
environment.  The production ``.env`` is neither read nor exposed; tests that
exercise dotenv loading use their own temporary project roots.
"""
import os
import unittest

os.environ["PORTFOLIO_TRACKER_SKIP_DOTENV"] = "1"

from project_environment import PROJECT_ROOT, SKIP_DOTENV_VARIABLE, initialize_project_environment  # noqa: E402


class EnvironmentIsolationTests(unittest.TestCase):
    def test_project_dotenv_is_skipped_for_the_default_root(self):
        initialize_project_environment.cache_clear()
        state = initialize_project_environment(PROJECT_ROOT)
        self.assertFalse(state.dotenv_loaded)
        self.assertEqual(os.environ[SKIP_DOTENV_VARIABLE], "1")

    def test_temporary_project_roots_still_load_their_own_dotenv(self):
        import tempfile
        from pathlib import Path
        initialize_project_environment.cache_clear()
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / ".env").write_text("PT_ISOLATION_PROBE=1\n", encoding="utf-8")
            try:
                self.assertTrue(initialize_project_environment(folder).dotenv_loaded)
            finally:
                os.environ.pop("PT_ISOLATION_PROBE", None)
                initialize_project_environment.cache_clear()


if __name__ == "__main__":
    unittest.main()
