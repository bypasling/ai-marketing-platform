"""Run integration tests against a disposable local PostgreSQL cluster only."""

import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from local_postgres import cluster

ROOT = Path(__file__).resolve().parents[1]

if __name__ == "__main__":
    with TemporaryDirectory(prefix="amp-tests-") as temp, cluster(Path(temp)) as url:
        env = dict(os.environ, AMP_TEST_DATABASE_URL=url)
        command = [
            sys.executable,
            "-I",
            "-B",
            "-m",
            "unittest",
            "discover",
            "-v",
            "-s",
            "backend/tests/postgres",
        ]
        subprocess.run(command, env=env, cwd=ROOT, check=True)
    print("PostgreSQL verification complete. Disposable cluster stopped.")
