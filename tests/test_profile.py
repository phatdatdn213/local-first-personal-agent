"""Tests for profile store."""

import tempfile
from pathlib import Path

from src.memory.profile import ProfileStore
from src.memory.store import DataStore


def test_profile_update():
    with tempfile.TemporaryDirectory() as tmp:
        store = DataStore(Path(tmp))
        store.initialize()
        profile_store = ProfileStore(store)

        profile = profile_store.update(name="Lan", timezone="Asia/Ho_Chi_Minh")
        assert profile.name == "Lan"

        loaded = profile_store.load()
        assert loaded.name == "Lan"
        assert "Lan" in loaded.to_context()


def test_profile_preferences():
    with tempfile.TemporaryDirectory() as tmp:
        store = DataStore(Path(tmp))
        store.initialize()
        profile_store = ProfileStore(store)
        profile_store.update(preferences={"coffee": "đen không đường"})
        loaded = profile_store.load()
        assert loaded.preferences["coffee"] == "đen không đường"
