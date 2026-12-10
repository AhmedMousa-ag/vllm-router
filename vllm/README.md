# vLLM models

| | Qwen3-1.7B | SmolLM2-1.7B-Instruct |
| --- | --- | --- |
| Script | `start-qwen3.sh` | `start-smollm2.sh` |
| Hugging Face ID | `Qwen/Qwen3-1.7B` | `HuggingFaceTB/SmolLM2-1.7B-Instruct` |
| API model name | `qwen3-1.7b` | `smollm2-1.7b` |
| Port | 8001 | 8002 |
| License | Apache 2.0 | Apache 2.0 |
| Quantization | FP8 | FP8 |
| Original dtype | bfloat16 | bfloat16 |
| Max context | 40,960 | 8,192 |
| Vocabulary | 151,936 | 49,152 |
| Layers | 28 | 24 |
| Attention heads | 16 | 32 |
| KV heads | 8 (GQA) | 32 (no GQA) |
| Head dim | 128 | 64 |
| KV cache per token (16-bit / fp8) | 112 KiB / 56 KiB | 192 KiB / 96 KiB |
| KV cache, 1 × 4K request (16-bit) | ~448 MiB | ~768 MiB |
| NVIDIA pre-quantized ([checked 2026-12-09](https://huggingface.co/nvidia)) | None | None |
| Model card | [Qwen/Qwen3-1.7B](https://huggingface.co/Qwen/Qwen3-1.7B) | [HuggingFaceTB/SmolLM2-1.7B-Instruct](https://huggingface.co/HuggingFaceTB/SmolLM2-1.7B-Instruct) |
| Architecture numbers (dtype → head dim) | [config.json](https://huggingface.co/Qwen/Qwen3-1.7B/blob/main/config.json) | [config.json](https://huggingface.co/HuggingFaceTB/SmolLM2-1.7B-Instruct/blob/main/config.json) (head dim = `hidden_size / num_attention_heads`) |
| KV cache rows | Calculated: 2 × layers × KV heads × head dim × bytes | Calculated: 2 × layers × KV heads × head dim × bytes |
