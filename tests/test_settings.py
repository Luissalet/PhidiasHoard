import errno

import pytest

from phidias_hoard import config


def test_settings_write_failure_leaves_previous_values_active(tmp_path, monkeypatch):
    settings = config.Settings(tmp_path / "settings.json")
    saved = settings.update({"size_mm": 80})

    def disk_full(path, value):
        raise OSError(errno.ENOSPC, "disk full")

    with monkeypatch.context() as patch:
        patch.setattr(config, "write_json_atomic", disk_full)
        with pytest.raises(OSError, match="disk full"):
            settings.update({"size_mm": 100})
    assert settings.get() == saved
    assert config.Settings(settings.path).get() == saved
    assert settings.update({"size_mm": 100})["size_mm"] == 100
