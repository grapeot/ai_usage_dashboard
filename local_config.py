"""Read the dashboard's private, optional .env file."""

from pathlib import Path


def env_file_values(path: Path = Path(__file__).resolve().with_name('.env')):
    try:
        with path.open() as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith('#') and '=' in line:
                    yield tuple(line.split('=', 1))
    except FileNotFoundError:
        return
