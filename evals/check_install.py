"""Offline smoke test of an installed distribution, run outside the source tree."""

import json
import os
import subprocess
import sys
import sysconfig
import tempfile
from pathlib import Path


def main():
    scripts = Path(sysconfig.get_path("scripts"))
    suffix = ".exe" if os.name == "nt" else ""
    cli = scripts / ("goldbach-cli" + suffix)
    source = Path(__file__).resolve().parents[1] / ".agents" / "skills"
    with tempfile.TemporaryDirectory(prefix="Goldbach 技能 ") as tmp:
        env = {k: v for k, v in os.environ.items() if not k.startswith(("GB_", "GOLDBACH_", "PYTHON", "XDG_"))}
        env.update(PYTHONUTF8="1", XDG_CONFIG_HOME=tmp, XDG_STATE_HOME=tmp, XDG_CACHE_HOME=tmp)

        def run(*args):
            return subprocess.run(args, cwd=tmp, env=env, stdout=subprocess.PIPE, check=True,
                                  encoding="utf-8", timeout=30).stdout

        assert run(sys.executable, "-m", "goldbach_cli", "--version") == run(cli, "--version")
        run(scripts / ("gb" + suffix), "--help")
        schemas = json.loads(run(scripts / ("goldbach-mcp" + suffix), "--list-tools"))
        assert schemas["tools"] and schemas == json.loads(run(cli, "mcp", "--list-tools"))
        assert json.loads(run(cli, "models", "--offline", "--json"))["models_total"] > 0
        assert all(json.loads(run(cli, "doctor", "--json"))["bundled_skills"].values())
        target = Path(tmp) / ".agents" / "skills"
        for row in json.loads(run(cli, "skills", "list", "--json")):
            assert row["available"]
            run(cli, "skills", "install", row["name"], "--dest", target)
        files = [p for p in source.rglob("*") if p.is_file() and p.suffix in {".md", ".json", ".py"}]
        for resource in files:
            assert (target / resource.relative_to(source)).read_bytes() == resource.read_bytes(), resource
        run(sys.executable, target / "goldbach-research-loop" / "scripts" / "desk_api.py", "--help")
        print(f"All entry points and {len(files)} installed skill resources passed.")


if __name__ == "__main__":
    main()
