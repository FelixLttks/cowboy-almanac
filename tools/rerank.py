"""Second look at the best hits: a model that reads question and fact together and says how well they fit.

Optional. `kb.py setup --reranker` downloads it: BAAI/bge-reranker-v2-m3, 2.3 GB.
Without it the search keeps its first order. The first use makes a smaller copy, small.pt, which loads in seconds.
"""
import os
import warnings
from pathlib import Path

FOLDER = Path(__file__).resolve().parent.parent / "models" / "bge-reranker-v2-m3"
_loaded = None


def available():
    return (FOLDER / "model.safetensors").exists() or (FOLDER / "small.pt").exists()


def shrink():
    """The model with 8-bit weights: four times smaller and twice as fast, with nearly the same scores."""
    import torch
    from torch.ao.quantization import default_dynamic_qconfig, float_qparams_weight_only_qconfig, quantize_dynamic
    from transformers import AutoModelForSequenceClassification
    model = AutoModelForSequenceClassification.from_pretrained(FOLDER, dtype=torch.float32).eval()
    return quantize_dynamic(model, {torch.nn.Linear: default_dynamic_qconfig, torch.nn.Embedding: float_qparams_weight_only_qconfig},
                            inplace=True)


def load():
    global _loaded
    if not _loaded:
        os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false")
        import torch
        from transformers import AutoTokenizer
        from transformers.utils import logging
        logging.set_verbosity_error()
        logging.disable_progress_bar()
        small = FOLDER / "small.pt"
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            try:
                model = torch.load(small, weights_only=False)          # made by shrink() below, never downloaded
            except Exception:                                          # not there yet, or from another version of torch
                model = shrink()
                part = small.with_suffix(f".{os.getpid()}")
                torch.save(model, part)
                part.replace(small)
        _loaded = AutoTokenizer.from_pretrained(FOLDER), model
    return _loaded


def scores(question, texts, batch=8):
    """How well each text answers the question; higher is better."""
    import torch
    tokenizer, model = load()
    out, order = [0.0] * len(texts), sorted(range(len(texts)), key=lambda n: len(texts[n]))      # like lengths together
    with torch.inference_mode():
        for start in range(0, len(order), batch):
            part = order[start:start + batch]
            x = tokenizer([question] * len(part), [texts[n] for n in part], padding=True, truncation=True, max_length=192,
                          return_tensors="pt")
            for n, s in zip(part, model(**x).logits[:, 0].tolist()):
                out[n] = s
    return out
