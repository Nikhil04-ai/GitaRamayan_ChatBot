"""Pinned multilingual E5 inference on CPU with bounded memory use."""

import threading
from functools import lru_cache

import numpy as np

from config import Config

_model_lock = threading.Lock()


def download_model():
    from huggingface_hub import snapshot_download

    return snapshot_download(
        repo_id="intfloat/multilingual-e5-small", revision=Config.LOCAL_MODEL_REVISION,
        allow_patterns=[Config.LOCAL_MODEL_FILE, "tokenizer.json"],
        local_dir=str(Config.LOCAL_MODEL_DIR), token=False,
    )


@lru_cache(maxsize=1)
def _load_model():
    import onnxruntime as ort
    from tokenizers import Tokenizer

    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    options.inter_op_num_threads = 1
    options.enable_mem_pattern = False
    session = ort.InferenceSession(
        str(Config.LOCAL_MODEL_DIR / Config.LOCAL_MODEL_FILE),
        sess_options=options, providers=["CPUExecutionProvider"],
    )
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
