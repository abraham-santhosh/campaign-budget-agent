# Scored inference usage

500 requests. Local ONNX Runtime CPU inference with OpenAI CLIP ViT-B/32, Xenova quantized ONNX distribution.

| Encoder | Calls | Text input tokens | Generated tokens |
|---|---:|---:|---:|
| Text | 175 | 5079 | 0 |
| Image | 86 | 0 | 0 |

Total model calls: 261. Total language tokens: 5079, or 10.158 per request. The image encoder processed 86 frames. Both encoders return vectors. In-process caching counts each actual inference once. Estimated API charges: USD 0 total and USD 0 per request. Hardware and electricity costs are unmetered. Development-chat inference is outside the scored run.
