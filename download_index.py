"""Download and activate artifacts from one immutable Hugging Face revision."""

import os
import re
import uuid
from pathlib import Path

from dotenv import load_dotenv
from filelock import FileLock

from config import Config
from services.index_manager import ARTIFACTS, _activate, active_directory, validate_release

load_dotenv()


def download():
    root = Config.INDEX_DIR
    root.mkdir(parents=True, exist_ok=True)
    revision = os.getenv("HF_INDEX_REVISION", "").strip()
    repo_id = os.getenv("HF_REPO_ID", "").strip()
    with FileLock(str(root / ".release.lock"), timeout=0):
        current = active_directory(root)
        if not revision:
            if current:
                validate_release(current)
                print("Using the validated local index release.")
                return
            raise ValueError("Set HF_REPO_ID and HF_INDEX_REVISION to a complete published build")
        if not re.fullmatch(r"[a-fA-F0-9]{40}", revision):
            raise ValueError("HF_INDEX_REVISION must be a full immutable commit SHA")
        if not repo_id:
            raise ValueError("Set HF_REPO_ID")
        directory = root / ("hf-" + revision.lower())
        if directory.exists():
            validate_release(directory)
            _activate(directory, root)
            return
        from huggingface_hub import hf_hub_download
        staging = root / (".download-" + uuid.uuid4().hex)
        staging.mkdir()
        for filename in ARTIFACTS:
            hf_hub_download(repo_id=repo_id, repo_type="dataset", revision=revision,
                            filename=filename, token=os.getenv("HF_TOKEN") or None,
                            local_dir=str(staging))
        validate_release(staging)
        staging.rename(directory)
        _activate(directory, root)
        print("Validated and activated index revision " + revision)


if __name__ == "__main__":
    try:
        download()
    except Exception as error:
        raise SystemExit(f"Index download failed ({type(error).__name__}). Check the configured build and revision.")
