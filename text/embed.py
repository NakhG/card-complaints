"""Turn each complaint into 1,024 numbers once, on this computer. Restartable.

python text/embed.py [how many]     a number runs a timing test on that many and saves nothing
Writes CC_DATA_DIR/text/embeddings.npy (half precision, unit length, same order as complaints.parquet).
"""
import os
import pathlib
import sys
import time

import numpy as np
import pandas as pd
import torch
from sentence_transformers import SentenceTransformer

DATA = pathlib.Path(os.environ["CC_DATA_DIR"]) / "text"
# A small open model, run locally: free to rerun, complaint text stays on this computer, and a pinned
# revision gives the same model each time. A hosted model might read a little better, but would cost
# money on every rerun.
MODEL, REVISION = "Qwen/Qwen3-Embedding-0.6B", "97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3"
MAX_TOKENS, TOKENS_PER_BATCH, CHUNK = 512, int(os.environ.get("BATCH_TOKENS", 5000)), 4096

d = pd.read_parquet(DATA / "complaints.parquet", columns=["clean", "words"])
test = int(sys.argv[1]) if len(sys.argv) > 1 else 0
if test:
    d = d.sample(test, random_state=0)
text = d.clean.str.slice(0, 6000).tolist()
order = np.argsort(d.words.to_numpy())  # similar lengths together, so little padding

model = SentenceTransformer(MODEL, revision=REVISION, device="cuda", model_kwargs={"torch_dtype": torch.float16})
model.max_seq_length = MAX_TOKENS
parts = DATA / "parts"
parts.mkdir(exist_ok=True)
start, done, out = time.time(), 0, np.zeros((len(text), 1024), dtype=np.float16)
# Work in saved chunks, so a crash costs one chunk and not the whole run. The batch size shrinks as
# texts get longer, which keeps memory level on a small graphics card.
for c in range(0, len(order), CHUNK):
    part, idx = parts / f"{c}.npy", order[c:c + CHUNK]
    if not test and part.exists():
        out[idx] = np.load(part)
        continue
    longest = min(MAX_TOKENS, int(d.words.iloc[idx].max() * 1.5) + 8)
    got = model.encode([text[i] for i in idx], batch_size=max(4, min(128, TOKENS_PER_BATCH // longest)), normalize_embeddings=True, show_progress_bar=False)
    out[idx] = got.astype(np.float16)
    done += len(idx)
    if not test:
        np.save(part, out[idx])
    print(f"{c + len(idx):,} of {len(order):,}  {done / (time.time() - start):.0f} a second", flush=True)
if test:
    print(f"{test} took {time.time() - start:.0f} s, peak memory {torch.cuda.max_memory_allocated() / 1e9:.1f} GB, any bad values: {np.isnan(out).any()}")
else:
    np.save(DATA / "embeddings.npy", out)
