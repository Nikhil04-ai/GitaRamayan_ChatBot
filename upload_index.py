"""Publish all artifacts in one commit and print the deployment revision."""

import argparse
import os

from dotenv import load_dotenv

from services.index_manager import ARTIFACTS, active_directory, validate_release

load_dotenv()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo_id", nargs="?", default=os.getenv("HF_REPO_ID", ""))
    parser.add_argument("--private", action="store_true", help="Require a private dataset repository")
    args = parser.parse_args()
    if not args.repo_id:
        parser.error("Set HF_REPO_ID or pass the dataset repository name")
    from huggingface_hub import CommitOperationAdd, HfApi, get_token

    token = os.getenv("HF_TOKEN") or get_token()
    if not token:
        parser.error("Authenticate with hf auth login or a write-enabled HF_TOKEN")
    directory = active_directory()
    if directory is None:
        parser.error("Build and validate an index with data_loader.py first")
    validate_release(directory)
    api = HfApi(token=token)
    api.create_repo(repo_id=args.repo_id, repo_type="dataset", private=True if args.private else None,
                    exist_ok=True)
    if args.private and not api.repo_info(repo_id=args.repo_id, repo_type="dataset").private:
        parser.error("Choose a private dataset repository")
    commit = api.create_commit(
        repo_id=args.repo_id, repo_type="dataset",
        operations=[CommitOperationAdd(path_in_repo=name, path_or_fileobj=str(directory / name))
                    for name in ARTIFACTS],
        commit_message="Publish validated index build " + directory.name,
    )
    print("Set HF_INDEX_REVISION=" + commit.oid + " when deploying this build.")


if __name__ == "__main__":
    main()
