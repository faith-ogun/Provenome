# The census: what Provenome finds across 93 papers

Written by `census/report.py` from the Relate stores `census/run.py` built (git-ignored, about 100 MB; rebuild
them with `GITHUB_TOKEN=... .venv/bin/python census/run.py`). Every count is a Cypher query in `report.py`.

**The papers.** ICLR 2024's oral papers that have an arXiv copy (71 of 86) and 22 DNA language models, the
benchmarks that compare them and the architectures they build on (`census/papers.json`). All 93 were read; none failed.

## What changed between versions

- 71 of 93 papers have two or more arXiv versions; 65 have LaTeX tables in at least two, so their numbers can be compared.
- **27 of those 65 (42%) changed at least one printed number between versions: 833 numbers in all.** ICLR orals: 18 of 49. DNA models: 9 of 16.
- For none of them does arXiv's comment line mention a correction (the check looks for words such as erratum, correction, fix). Some versions extend the paper; Provenome shows what changed and what happened in between, never why.
- 6 papers keep a commented-out draft in their LaTeX source that disagrees with the printed value (37 numbers).
- 3 papers fail a check on their own arithmetic: 2 claim, 2 margin.

| Paper | arXiv | Versions | Numbers changed |
|---|---|---|---|
| BEND: Benchmarking DNA Language Models on biologically meaningful tasks | 2311.12570 | 4 | 140 |
| DART-Eval: A Comprehensive DNA Language Model Evaluation Benchmark on Regulatory | 2412.05430 | 3 | 84 |
| Diffusion Model for Dense Matching | 2305.19094 | 2 | 80 |
| InfoBatch: Lossless Training Speed Up by Unbiased Dynamic Data Pruning | 2303.04947 | 2 | 76 |
| Phenomenal Yet Puzzling: Testing Inductive Reasoning Capabilities of Language Mo | 2310.08559 | 4 | 76 |
| Multisize Dataset Condensation | 2403.06075 | 2 | 73 |
| HyenaDNA: Long-Range Genomic Sequence Modeling at Single Nucleotide Resolution | 2306.15794 | 2 | 70 |
| SWE-bench: Can Language Models Resolve Real-World GitHub Issues? | 2310.06770 | 3 | 57 |
| A Real-World WebAgent with Planning, Long Context Understanding, and Program Syn | 2307.12856 | 4 | 34 |
| Hyena Hierarchy: Towards Larger Convolutional Language Models | 2302.10866 | 3 | 28 |
| JanusDNA: A Powerful Bi-directional Hybrid DNA Foundation Model | 2505.17257 | 4 | 24 |
| MetaGPT: Meta Programming for A Multi-Agent Collaborative Framework | 2308.00352 | 7 | 21 |
| One-shot Empirical Privacy Estimation for Federated Learning | 2302.03098 | 5 | 16 |
| BarcodeBERT: Transformers for Biodiversity Analysis | 2311.02401 | 3 | 10 |
| Understanding the Natural Language of DNA using Encoder-Decoder Foundation Model | 2311.02333 | 3 | 9 |
| DreamGaussian: Generative Gaussian Splatting for Efficient 3D Content Creation | 2309.16653 | 2 | 8 |
| Self-Alignment with Instruction Backtranslation | 2308.06259 | 3 | 7 |
| Statistically Optimal K-means Clustering via Nonnegative Low-rank Semidefinite P | 2305.18436 | 5 | 5 |
| Generative Modeling with Phase Stochastic Bridges | 2310.07805 | 4 | 3 |
| DNABERT-S: Pioneering Species Differentiation with Species-Aware DNA Embeddings | 2402.08777 | 3 | 3 |
| LongLoRA: Efficient Fine-tuning of Long-Context Large Language Models | 2309.12307 | 3 | 2 |
| GENERator: A Long-Context Generative Genomic Foundation Model | 2502.07272 | 5 | 2 |
| Quick-Tune: Quickly Learning Which Pretrained Model to Finetune and How | 2306.03828 | 4 | 1 |
| LEGO-Prover: Neural Theorem Proving with Growing Libraries | 2310.00656 | 3 | 1 |
| Is ImageNet worth 1 video? Learning strong image encoders from 1 long unlabelled | 2310.08584 | 2 | 1 |
| LoftQ: LoRA-Fine-Tuning-Aware Quantization for Large Language Models | 2310.08659 | 4 | 1 |
| Graph Neural Networks for Learning Equivariant Representations of Neural Network | 2403.12143 | 3 | 1 |

## The same result across papers

The library store (`census/store/library.rl`) links a result wherever a paper reports it. **476 results appear in two or more of the 93 papers.** When a paper reports a method that another paper in the census introduced, its value is compared with every version of that paper; a value counts as the source's only at the source's precision (0.6360 against 63.6 is a run of its own).

| Method (its own paper) | Other papers reporting it | Values | Match the source's latest | Match an earlier version | Their own values |
|---|---|---|---|---|---|
| HyenaDNA (2306.15794) | 12 | 182 | 6 | 0 | 176 |
| DNABERT-2 (2306.15006) | 12 | 141 | 16 | 0 | 125 |

Papers that share the most results:

- Caduceus: Bi-Directional Equivariant Long-Range DNA Sequence Modeling and JanusDNA: A Powerful Bi-directional Hybrid DNA Foundation Model: 145
- Caduceus: Bi-Directional Equivariant Long-Range DNA Sequence Modeling and GENERator: A Long-Context Generative Genomic Foundation Model: 109
- Revisiting Convolution Architecture in the Realm of DNA Foundation Mod and JanusDNA: A Powerful Bi-directional Hybrid DNA Foundation Model: 87
- DNABERT-2: Efficient Foundation Model and Benchmark For Multi-Species  and VQDNA: Unleashing the Power of Vector Quantization for Multi-Species G: 85
- Caduceus: Bi-Directional Equivariant Long-Range DNA Sequence Modeling and Bio-xLSTM: Generative modeling, representation and in-context learning: 79
- Bio-xLSTM: Generative modeling, representation and in-context learning and JanusDNA: A Powerful Bi-directional Hybrid DNA Foundation Model: 75
- Omni-DNA: A Unified Genomic Foundation Model for Cross-Modal and Multi and GENERator: A Long-Context Generative Genomic Foundation Model: 73
- Omni-DNA: A Unified Genomic Foundation Model for Cross-Modal and Multi and Revisiting Convolution Architecture in the Realm of DNA Foundation Mod: 72

Code: 62 of 93 papers link a repository; 23 link checkpoints on Hugging Face.
