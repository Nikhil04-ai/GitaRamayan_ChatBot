"""Pinned multilingual E5 inference on CPU with bounded memory use."""

import sys
import threading
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from config import Config

_model_lock = threading.Lock()


def download_model():
    from huggingface_hub import snapshot_download

    model_dir = snapshot_download(
        repo_id="intfloat/multilingual-e5-small", revision=Config.LOCAL_MODEL_REVISION,
        allow_patterns=[Config.LOCAL_MODEL_FILE, "tokenizer.json"],
        local_dir=str(Config.LOCAL_MODEL_DIR), token=False,
    )
    if sys.platform == "linux":
        _prepare_serving_model(Path(model_dir) / Config.LOCAL_MODEL_FILE)
    return model_dir


def _serving_model_path(model_file, runtime_version):
    return model_file.with_suffix(f".{Config.LOCAL_MODEL_REVISION}.{runtime_version}.ort")


def _prepare_serving_model(model_file):
    import onnxruntime as ort
    from filelock import FileLock

    serving_file = _serving_model_path(model_file, ort.__version__)
    with FileLock(str(serving_file) + ".lock"):
        if serving_file.is_file():
            return serving_file
        with TemporaryDirectory(prefix=".compile-ort-", dir=serving_file.parent) as build_dir:
            temporary = Path(build_dir) / serving_file.name
            options = ort.SessionOptions()
            options.intra_op_num_threads = 2
            options.inter_op_num_threads = 1
            options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_EXTENDED
            options.optimized_model_filepath = str(temporary)
            ort.InferenceSession(str(model_file), sess_options=options, providers=["CPUExecutionProvider"])
            temporary.replace(serving_file)
    return serving_file


@lru_cache(maxsize=1)
def _load_model():
    import onnxruntime as ort
    from tokenizers import Tokenizer

    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    options.inter_op_num_threads = 1
    options.enable_mem_pattern = False
    model_file = Config.LOCAL_MODEL_DIR / Config.LOCAL_MODEL_FILE
    serving_file = _serving_model_path(model_file, ort.__version__)
    if sys.platform == "linux" and serving_file.is_file():
        # Use the mapped weights directly so loading the model fits a small web instance.
        options.add_session_config_entry("session.use_memory_mapped_ort_model", "1")
        options.add_session_config_entry("session.use_ort_model_bytes_for_initializers", "1")
        options.add_session_config_entry("session.disable_prepacking", "1")
        model_file = serving_file
    session = ort.InferenceSession(str(model_file), sess_options=options, providers=["CPUExecutionProvider"])
    tokenizer = Tokenizer.from_file(str(Config.LOCAL_MODEL_DIR / "tokenizer.json"))
    tokenizer.enable_truncation(max_length=512)
    tokenizer.enable_padding(pad_id=1, pad_token="<pad>")
    return session, tokenizer


def embed_texts(texts, task_type):
    # Serialize inference to keep concurrent web requests within the memory budget.
    with _model_lock:
        session, tokenizer = _load_model()
        prefix = "query: " if task_type == "RETRIEVAL_QUERY" else "passage: "
        vectors = []
        for start in range(0, len(texts), 8):
            encoded = tokenizer.encode_batch([prefix + text for text in texts[start:start + 8]])
            inputs = {
                "input_ids": np.asarray([item.ids for item in encoded], dtype=np.int64),
                "attention_mask": np.asarray([item.attention_mask for item in encoded], dtype=np.int64),
                "token_type_ids": np.asarray([item.type_ids for item in encoded], dtype=np.int64),
            }
            feed = {item.name: inputs[item.name] for item in session.get_inputs()}
            hidden = session.run(None, feed)[0]
            mask = inputs["attention_mask"][..., None]
            pooled = (hidden * mask).sum(axis=1) / mask.sum(axis=1)
            normalized = pooled / np.linalg.norm(pooled, axis=1, keepdims=True)
            vectors.extend(normalized.tolist())
        return vectors
