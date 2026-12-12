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

Goal: run both models at the same time on one 4 GiB GPU, using at most 3.5 GB (3,584 MiB), vLLM's own overhead included.

Time slicing shares the GPU's compute, not its memory. Both models stay loaded all the time, so their memory has to add up to less than the GPU's.

Weights and KV cache are calculated. vLLM's overhead is measured on the RTX 3050 (2026-12-12): GPU memory used by each process minus its weights and KV cache. It covers the CUDA context, activations, CUDA graphs and PyTorch's allocator reserve.

## Model weights

The checkpoints are 4-bit (NVFP4). This GPU is not Blackwell, so it has no native FP4 compute and vLLM only uses the 4-bit format for the weights, but they still take 4-bit space in memory. `lm_head` and `embed_tokens` are not quantized and stay 16-bit.

|                                 | Qwen3-1.7B    | SmolLM2-1.7B-Instruct | Both          |
| ------------------------------- | ------------- | --------------------- | ------------- |
| Quantized weights (with scales) | 756 MiB       | 864 MiB               | 1,620 MiB     |
| Embeddings (16-bit)             | 594 MiB       | 192 MiB               | 786 MiB       |
| **Total, NVFP4 (used)**         | **1,350 MiB** | **1,056 MiB**         | **2,406 MiB** |
| Total, FP8 (for comparison)     | 1,938 MiB     | 1,728 MiB             | 3,666 MiB     |

At FP8 the weights alone are over 3,584 MiB, so both models only fit with the 4-bit checkpoints.

## Maximum context

### Qwen3-1.7B

KV Cache per token: 2 x 28 layers x 8 KV heads x 128 head dim x 2 bytes (the KV cache stays 16-bit, NVFP4 only quantizes the weights) = 114,688 bytes

KV Cache per token: 112 KiB = 0.109375 MiB

Total model consumption to memory: 756 + 594 = 1,350 MiB

vLLM overhead (measured): 235 MiB

Available space for KV Cache for 2 concurrent requests: 1,788 - 1,350 - 235 - 7 (one block vLLM keeps for itself) = 196 MiB

Available KV Cache for one request: 98 MiB

Context Length: 98 / 0.109375 = 896 tokens per request with 2 running, or 196 / 0.109375 = **1,792 tokens** for one request alone

### SmolLM2-1.7B-Instruct

KV Cache per token: 2 x 24 layers x 32 KV heads x 64 head dim x 2 bytes (the KV cache stays 16-bit, NVFP4 only quantizes the weights) = 196,608 bytes

KV Cache per token: 192 KiB = 0.1875 MiB

Total model consumption to memory: 864 + 192 = 1,056 MiB

vLLM overhead (measured): 222 MiB

Available space for KV Cache for 2 concurrent requests: 1,626 - 1,056 - 222 - 12 (one block vLLM keeps for itself) = 336 MiB

Available KV Cache for one request: 168 MiB

Context Length: 168 / 0.1875 = 896 tokens per request with 2 running, or 336 / 0.1875 = **1,792 tokens** for one request alone

## Settings

|                           | Qwen3-1.7B    | SmolLM2-1.7B-Instruct | Both          |
| ------------------------- | ------------- | --------------------- | ------------- |
| Maximum context           | 1,792 tokens  | 1,792 tokens          |               |
| Max concurrent requests   | 2             | 2                     |               |
| KV cache for 1,792 tokens | 196 MiB       | 336 MiB               | 532 MiB       |
| KV cache reserved         | 203 MiB       | 348 MiB               | 551 MiB       |
| Weights                   | 1,350 MiB     | 1,056 MiB             | 2,406 MiB     |
| vLLM overhead (measured)  | 235 MiB       | 222 MiB               | 457 MiB       |
| **Total**                 | **1,788 MiB** | **1,626 MiB**         | **3,414 MiB** |

- The reserved KV cache is slightly larger than 1,792 tokens need, because vLLM keeps one cache block for itself: 64 tokens, so 7 MiB for qwen3 and 12 MiB for smollm2. With less, it refuses to start.
- Each model's requests share its KV cache. Two run at once if together they need no more than about 1,792 tokens (prompt + output); otherwise one waits.
