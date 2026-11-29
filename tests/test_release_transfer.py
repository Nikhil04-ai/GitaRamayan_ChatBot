import json
import shutil
import sys
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

import download_index
import upload_index
from config import Config
from services.index_manager import ARTIFACTS, active_directory, build_index, checksum, validate_release
from test_index_releases import FixtureProcessor, FixtureEmbeddings


@pytest.fixture
def published(tmp_path, monkeypatch):
    root = tmp_path / "indexes"
    monkeypatch.setattr(Config, "INDEX_DIR", root)
    build_index(root=root, api_client=FixtureEmbeddings(), processor=FixtureProcessor())
    monkeypatch.setenv("HF_REPO_ID", "test/index")
    monkeypatch.setenv("HF_INDEX_REVISION", "a" * 40)
    return root


def test_download_pins_every_artifact_and_activates_together(published):
    source = active_directory(published)
    observed = []
    def download(**kwargs):
        observed.append(kwargs)
        target = Path(kwargs["local_dir"]) / kwargs["filename"]
        shutil.copyfile(source / kwargs["filename"], target)
        return str(target)
    with patch("huggingface_hub.hf_hub_download", side_effect=download):
        download_index.download()
    assert {call["revision"] for call in observed} == {"a" * 40}
    assert {call["filename"] for call in observed} == set(ARTIFACTS)
    assert active_directory(published).name == "hf-" + "a" * 40
    assert validate_release(active_directory(published))["document_count"] == 4


def test_interrupted_download_keeps_previous_pointer(published):
    previous = active_directory(published)
    with patch("huggingface_hub.hf_hub_download", side_effect=OSError("interrupted")):
        with pytest.raises(OSError):
            download_index.download()
    assert active_directory(published) == previous


def test_upload_is_one_commit_for_the_complete_pair_and_manifest(published, monkeypatch):
    monkeypatch.delenv("HF_TOKEN", raising=False)
    monkeypatch.setattr(sys, "argv", ["upload_index.py", "test/index", "--private"])
    api = Mock()
    api.repo_info.return_value = Mock(private=True)
    api.create_commit.return_value = Mock(oid="b" * 40)
    with (
        patch("huggingface_hub.get_token", return_value="synthetic-test-token"),
        patch("huggingface_hub.HfApi", return_value=api) as api_factory,
    ):
        upload_index.main()
    api_factory.assert_called_once_with(token="synthetic-test-token")
    api.create_repo.assert_called_once_with(repo_id="test/index", repo_type="dataset", private=True, exist_ok=True)
    api.create_commit.assert_called_once()
    operations = api.create_commit.call_args.kwargs["operations"]
    assert {operation.path_in_repo for operation in operations} == set(ARTIFACTS)


def test_private_upload_refuses_existing_public_dataset(published, monkeypatch):
    monkeypatch.setenv("HF_TOKEN", "synthetic-test-token")
    monkeypatch.setattr(sys, "argv", ["upload_index.py", "test/index", "--private"])
    api = Mock()
    api.repo_info.return_value = Mock(private=False)
    with patch("huggingface_hub.HfApi", return_value=api), pytest.raises(SystemExit):
        upload_index.main()
    api.create_commit.assert_not_called()


def test_matching_counts_with_wrong_metadata_ids_are_rejected(published):
    import sqlite3
    source = active_directory(published)
    bad = published / "bad-ids"
    shutil.copytree(source, bad)
    with sqlite3.connect(bad / "metadata.db") as connection:
        connection.execute("UPDATE docs SET id=99 WHERE id=0")
    manifest = json.loads((bad / "manifest.json").read_text(encoding="utf8"))
    manifest["checksums"]["metadata.db"] = checksum(bad / "metadata.db")
    (bad / "manifest.json").write_text(json.dumps(manifest), encoding="utf8")
    with pytest.raises(ValueError, match="IDs"):
        validate_release(bad)
