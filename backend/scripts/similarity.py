"""Cosine similarity of two texts, embedded through the gateway alias EMBEDDING_MODEL.

From backend/:  uv run python scripts/similarity.py "protect your lungs" "respirator filter cartridge" [--debug]
"""

import argparse
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # so `app` imports when run as a script

from app.config import get_settings  # noqa: E402
from app.services.embeddings import cosine_similarity, embed_texts  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("text_a")
    parser.add_argument("text_b")
    parser.add_argument("--debug", action="store_true", help="log the HTTP calls and print the vector lengths")
    args = parser.parse_args()
    if args.debug:
        logging.basicConfig(level=logging.DEBUG)

    settings = get_settings()
    vec_a, vec_b = embed_texts([args.text_a, args.text_b])
    if args.debug:
        print(f"vector lengths: {len(vec_a)}, {len(vec_b)}")
    similarity = cosine_similarity(vec_a, vec_b)
    print(f"A: {args.text_a}")
    print(f"B: {args.text_b}")
    print(
        f"cosine similarity: {similarity:.2f}   cosine distance: {1 - similarity:.2f}   "
        f"(model alias: {settings.embedding_model}, dim {settings.embedding_dim})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
