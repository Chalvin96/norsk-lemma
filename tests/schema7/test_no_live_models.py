import subprocess

import pytest


@pytest.mark.parametrize("command", ["claude", "codex", "pi", "opencode", "droid"])
def test_suite_blocks_live_model_executables_before_process_creation(command):
    with pytest.raises(AssertionError, match="live translation harness"):
        subprocess.run([command, "--version"], check=True)
