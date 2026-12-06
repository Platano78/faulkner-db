"""Starting the server without its Python dependencies prints a plain sentence, not a traceback."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_missing_fastmcp_is_a_plain_message():
    code = ("import runpy, sys; sys.modules['fastmcp'] = None; "
            "runpy.run_path('mcp_server/server_fastmcp.py', run_name='__main__')")
    r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True,
                       timeout=120, stdin=subprocess.DEVNULL)
    assert r.returncode == 1
    assert "Traceback" not in r.stderr
    assert "'fastmcp' is not installed" in r.stderr
    assert "venv/bin/pip install -r requirements.txt" in r.stderr
