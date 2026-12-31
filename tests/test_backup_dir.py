"""Backups of your own data file go to Backup/Data; any other file's beside it."""
from __future__ import annotations

from tv_calendar import settings
from tv_calendar.excel import yaml_backend


def _setup(tmp_path, monkeypatch):
    data = tmp_path / "app" / "data" / "tv_shows.yaml"
    data.parent.mkdir(parents=True)
    data.write_text("shows: []\ncountdowns: []\n", "utf-8")
    backups = tmp_path / "Backup" / "Data"
    monkeypatch.setattr(settings, "DATA_FILE", str(data))
    monkeypatch.setattr(settings, "BACKUP_DIR", str(backups))
    return data, backups


def test_own_data_file_backs_up_into_backup_dir(tmp_path, monkeypatch):
    data, backups = _setup(tmp_path, monkeypatch)
    for _ in range(4):
        yaml_backend.rotating_backup(path=str(data))
    assert sorted(p.name for p in backups.iterdir()) == [
        "tv_shows.yaml.bak1", "tv_shows.yaml.bak2", "tv_shows.yaml.bak3"]
    assert not list(data.parent.glob("*.bak*"))
    assert yaml_backend.backup(".pre-showid.bak", str(data)) == str(backups / "tv_shows.yaml.pre-showid.bak")


def test_other_files_back_up_beside_themselves(tmp_path, monkeypatch):
    _, backups = _setup(tmp_path, monkeypatch)
    other = tmp_path / "copy.yaml"
    other.write_text("shows: []\n", "utf-8")
    yaml_backend.rotating_backup(path=str(other))
    assert (tmp_path / "copy.yaml.bak1").is_file()
    assert not backups.exists()


def test_empty_backup_dir_means_beside(tmp_path, monkeypatch):
    data, _ = _setup(tmp_path, monkeypatch)
    monkeypatch.setattr(settings, "BACKUP_DIR", "")
    yaml_backend.rotating_backup(path=str(data))
    assert (data.parent / "tv_shows.yaml.bak1").is_file()


def test_real_layout_defaults():
    """PC App/data/tv_shows.yaml, backups in <TV Calendar>/Backup/Data."""
    from pathlib import Path
    root = Path(settings.__file__).resolve().parent.parent
    if Path(settings.DATA_FILE) == root / "data" / "tv_shows.yaml" and (root.parent / "Backup").is_dir():
        assert Path(settings.BACKUP_DIR) == root.parent / "Backup" / "Data"
