# vLLM models

|                                                                            | Qwen3-1.7B                                                                  | SmolLM2-1.7B-Instruct                                                                                                                            |
| -------------------------------------------------------------------------- | --------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------ |
| Script                                                                     | `start-qwen3.sh`                                                            | `start-smollm2.sh`                                                                                                                               |
| Hugging Face ID                                                            | `Qwen/Qwen3-1.7B`                                                           | `HuggingFaceTB/SmolLM2-1.7B-Instruct`                                                                                                            |
| API model name                                                             | `qwen3-1.7b`                                                                | `smollm2-1.7b`                                                                                                                                   |
| Port                                                                       | 8001                                                                        | 8002                                                                                                                                             |
| License                                                                    | Apache 2.0                                                                  | Apache 2.0                                                                                                                                       |
| Quantization                                                               | NVFP4                                                                       | NVFP4                                                                                                                                            |
| Original dtype                                                             | bfloat16                                                                    | bfloat16                                                                                                                                         |
| Max context                                                                | 40,960                                                                      | 8,192                                                                                                                                            |
| Vocabulary                                                                 | 151,936                                                                     | 49,152                                                                                                                                           |
| Layers                                                                     | 28                                                                          | 24                                                                                                                                               |
| Attention heads                                                            | 16                                                                          | 32                                                                                                                                               |
| KV heads                                                                   | 8 (GQA)                                                                     | 32 (no GQA)                                                                                                                                      |
| Head dim                                                                   | 128                                                                         | 64                                                                                                                                               |
| KV cache per token (16-bit / fp8)                                          | 112 KiB / 56 KiB                                                            | 192 KiB / 96 KiB                                                                                                                                 |
| KV cache, 1 × 4K request (16-bit)                                          | ~448 MiB                                                                    | ~768 MiB                                                                                                                                         |
| NVIDIA pre-quantized ([checked 2026-12-09](https://huggingface.co/nvidia)) | None                                                                        | None                                                                                                                                             |
| Model card                                                                 | [Qwen/Qwen3-1.7B](https://huggingface.co/Qwen/Qwen3-1.7B)                   | [HuggingFaceTB/SmolLM2-1.7B-Instruct](https://huggingface.co/HuggingFaceTB/SmolLM2-1.7B-Instruct)                                                |
| Architecture numbers (dtype → head dim)                                    | [config.json](https://huggingface.co/Qwen/Qwen3-1.7B/blob/main/config.json) | [config.json](https://huggingface.co/HuggingFaceTB/SmolLM2-1.7B-Instruct/blob/main/config.json) (head dim = `hidden_size / num_attention_heads`) |
| KV cache rows                                                              | Calculated: 2 × layers × KV heads × head dim × bytes                        | Calculated: 2 × layers × KV heads × head dim × bytes                                                                                             |

# GPU Memory Needs

Goal: run both models at the same time on one 4 GiB GPU, using at most 3.5 GB (3,584 MiB) and leaving the rest for vLLM's runtime overhead.

Time slicing shares the GPU's compute, not its memory. Both models stay loaded all the time, so their memory has to add up to less than the GPU's.

All figures below are calculated, not measured.

## Model weights

The checkpoints are 4-bit (NVFP4). This GPU is not Blackwell, so it has no native FP4 compute and vLLM only uses the 4-bit format for the weights, but they still take 4-bit space in memory. `lm_head` and `embed_tokens` are not quantized and stay 16-bit.

|                                | Qwen3-1.7B    | SmolLM2-1.7B-Instruct | Both          |
| ------------------------------ | ------------- | --------------------- | ------------- |
| Quantized weights (with scales) | 756 MiB       | 864 MiB               | 1,620 MiB     |
| Embeddings (16-bit)            | 594 MiB       | 192 MiB               | 786 MiB       |
| **Total, NVFP4 (used)**        | **1,350 MiB** | **1,056 MiB**         | **2,406 MiB** |
| Total, FP8 (for comparison)    | 1,938 MiB     | 1,728 MiB             | 3,666 MiB     |

At FP8 the weights alone are over 3,584 MiB, so both models only fit with the 4-bit checkpoints.

## Maximum context

KV cache = KV cache per token × tokens. It stays 16-bit: quantizing the weights does not quantize the cache.

|                                        | MiB       |
| -------------------------------------- | --------- |
| Usable GPU memory                      | 3,584     |
| Weights, both models                   | −2,406    |
| Extra `lm_head` copy vLLM makes for Qwen3 | −594   |
| **Left for both KV caches**            | **584**   |

With the same context for both models, one token costs 112 + 192 = 304 KiB:

584 MiB / 304 KiB = 1,967 tokens, rounded down to a multiple of 256 = **1,792 tokens**

## Settings

|                              | Qwen3-1.7B    | SmolLM2-1.7B-Instruct | Both          |
| ---------------------------- | ------------- | --------------------- | ------------- |
| Maximum context              | 1,792 tokens  | 1,792 tokens          |               |
| Max concurrent requests      | 2             | 2                     |               |
| KV cache for 1,792 tokens    | 196 MiB       | 336 MiB               | 532 MiB       |
| KV cache reserved            | 203 MiB       | 348 MiB               | 551 MiB       |
| Weights + `lm_head` copy     | 1,944 MiB     | 1,056 MiB             | 3,000 MiB     |
| **Total**                    | **2,147 MiB** | **1,404 MiB**         | **3,551 MiB** |

- The reserved KV cache is slightly larger than 1,792 tokens need, because vLLM keeps one cache block for itself: 64 tokens, so 7 MiB for qwen3 and 12 MiB for smollm2. With less, it refuses to start.
- Each model's requests share its KV cache. Two run at once if together they need no more than about 1,792 tokens (prompt + output); otherwise one waits.
- Start Qwen3 first and SmolLM2 once Qwen3 is healthy: Qwen3 briefly needs extra memory while loading. In k8s, SmolLM2 waits by itself.
- The same values are set in `Dockerfile.*` and `k8s/vllm/*.yml`.
