"""Download the embedding model ahead of time and check that it loads.

The Dockerfile runs this so the model is part of the image (free hosts wipe the disk on
every wake). Locally it is optional: the model also downloads on first use.

    python scripts/prepare_model.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings  # noqa: E402
from app.embeddings.onnx_embedder import OnnxEmbedder  # noqa: E402


def main() -> None:
    s = get_settings()
    embedder = OnnxEmbedder(
        s.embedding_model,
        s.embedding_onnx_file,
        s.embedding_batch_size,
        s.effective_embedding_threads,
    )
    vectors = embedder.embed(["DocuMind is ready.", "A second sentence."])
    print(f"{s.embedding_model} ({embedder.onnx_file}): {vectors.shape[1]} dimensions, ready")


if __name__ == "__main__":
    main()
