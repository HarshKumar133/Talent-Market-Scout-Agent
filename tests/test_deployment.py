"""Keep Vercel and the local/Docker runtime aligned."""

import tomllib
from importlib import import_module
from pathlib import Path

from fastapi import FastAPI

ROOT = Path(__file__).resolve().parents[1]


def test_vercel_runtime():
    config = tomllib.loads((ROOT / "pyproject.toml").read_text())
    requirements = (ROOT / "requirements.txt").read_text().splitlines()
    assert set(config["project"]["dependencies"]) == set(requirements)

    module, name = config["tool"]["vercel"]["entrypoint"].split(":")
    assert isinstance(getattr(import_module(module), name), FastAPI)
