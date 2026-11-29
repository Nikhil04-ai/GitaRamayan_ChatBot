"""Publish all artifacts in one commit and print the deployment revision."""

import argparse
import os

from dotenv import load_dotenv

from services.index_manager import ARTIFACTS, active_directory, validate_release

load_dotenv()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo_id", nargs="?", default=os.getenv("HF_REPO_ID", ""))
    args = parser.parse_args()
    token = os.getenv("HF_TOKEN", "")
    if not args.repo_id or not token:
        parser.error("Set HF_REPO_ID and a write-enabled HF_TOKEN")
    directory = active_directory()
    if directory is None:
        parser.error("Build and validate an index with data_loader.py first")
    validate_release(directory)
    from huggingface_hub import CommitOperationAdd, HfApi
    api = HfApi(token=token)
    api.create_repo(repo_id=args.repo_id, repo_type="dataset", exist_ok=True)
    commit = api.create_commit(
        repo_id=args.repo_id, repo_type="dataset",
        operations=[CommitOperationAdd(path_in_repo=name, path_or_fileobj=str(directory / name))
                    for name in ARTIFACTS],
        commit_message="Publish validated index build " + directory.name,
    )
    print("Set HF_INDEX_REVISION=" + commit.oid + " when deploying this build.")


if __name__ == "__main__":
    main()
