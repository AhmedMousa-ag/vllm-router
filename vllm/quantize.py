"""Download a Hugging Face model and quantize it with NVIDIA TensorRT Model
Optimizer (nvidia-modelopt, the quantizer behind TensorRT-LLM), then export a
Hugging Face checkpoint that vLLM loads directly (it reads the modelopt
quantization config, so no --quantization flag is needed).

Usage: python quantize.py MODEL_ID OUT_DIR [--qformat nvfp4|fp8]
"""

import argparse
import os

import modelopt.torch.quantization as mtq
import torch
from datasets import load_dataset
from huggingface_hub import snapshot_download
from modelopt.torch.export import export_hf_checkpoint
from transformers import AutoModelForCausalLM, AutoTokenizer

QFORMATS = {"fp8": mtq.FP8_DEFAULT_CFG, "nvfp4": mtq.NVFP4_DEFAULT_CFG}


def calib_texts(n):
    # Same calibration set TensorRT-LLM's examples use; streamed, not downloaded whole.
    ds = load_dataset("abisee/cnn_dailymail", "3.0.0", split="train", streaming=True)
    return [row["article"] for _, row in zip(range(n), ds)]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("model_id")
    p.add_argument("out_dir")
    p.add_argument("--qformat", choices=QFORMATS, default="nvfp4")
    p.add_argument(
        "--calib-size", type=int, default=int(os.getenv("CALIB_SIZE", "128"))
    )
    p.add_argument("--calib-len", type=int, default=int(os.getenv("CALIB_LEN", "512")))
    p.add_argument(
        "--device",
        default=os.getenv("DEVICE", "cuda" if torch.cuda.is_available() else "cpu"),
    )
    a = p.parse_args()

    # Load from a local snapshot (in HF_HOME, so reruns don't re-download) so the
    # export can also copy the non-model files (tokenizer, chat template, ...).
    src = snapshot_download(
        a.model_id,
        allow_patterns=[
            "*.json",
            "*.safetensors",
            "*.jinja",
            "*.txt",
            "*.model",
            "*.py",
        ],
    )
    tok = AutoTokenizer.from_pretrained(src)
    model = (
        AutoModelForCausalLM.from_pretrained(src, torch_dtype=torch.bfloat16)
        .to(a.device)
        .eval()
    )

    texts = calib_texts(a.calib_size)

    def forward_loop(m):
        for i, text in enumerate(texts, 1):
            ids = tok(
                text, return_tensors="pt", truncation=True, max_length=a.calib_len
            ).input_ids
            m(ids.to(a.device))
            if i % 16 == 0:
                print(f"   calibrated {i}/{len(texts)}", flush=True)

    print(f">> quantizing {a.model_id} to {a.qformat} on {a.device}", flush=True)
    with torch.inference_mode():
        model = mtq.quantize(model, QFORMATS[a.qformat], forward_loop)
        mtq.print_quant_summary(model)
        export_hf_checkpoint(model, export_dir=a.out_dir)
    tok.save_pretrained(a.out_dir)
    print(f">> saved to {a.out_dir}")


if __name__ == "__main__":
    main()
