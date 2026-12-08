# HyenaDNA, checked by hand: what changed, what the code says, and a laptop rebuild

Written on 24 November 2026, before Provenome's pipeline existed (section 9 was added on 25 November). Provenome's HyenaDNA test (`tests/test_hyenadna.py`) requires the pipeline to find by itself what this check found by hand. The rebuilds in section 6 and the notes checked against the code are stored as `Rebuild` and `Note` nodes in HyenaDNA's store, from [`store/attachments/2306.15794.json`](../../store/attachments/2306.15794.json), and each names its source in this folder.

**How to read this.** "VERIFIED" means checked against a primary source: the two arXiv PDFs (re-extracted with `pdftotext -layout`), the git history of the repository, the GitHub API (issues), the Hugging Face API (checkpoint and dataset histories), or the laptop runs in [`rebuild/runs/`](./rebuild/runs/). "UNVERIFIED" means plausible but not stated by any primary source. Nothing here claims that a commit caused a number to change; where a commit sits between two versions, it is a candidate and is labelled so.

| In this folder | What it is |
|---|---|
| `README.md` | this check |
| `rebuild/finetune.py` | the fine-tuning script the runs came from |
| `rebuild/fetch.py` | fetches the repository, checkpoint and datasets at the exact revisions and checks each file's SHA-256 |
| `rebuild/run_all.sh` | the six runs: two datasets, three seeds each |
| `rebuild/runs/*.jsonl` | the runs' logs: settings on the first line, then test accuracy and loss for every epoch |
| `rebuild/summarise.py` | the tables in section 6, from the logs |
| `rebuild/mcc_sim.py` | the simulation in section 5 |
| `rebuild/sources.json` | the Hugging Face revisions and licences used |

---

## Summary

- **Table 4.2 (Nucleotide Transformer benchmarks): 14 of 17 HyenaDNA cells changed between v1 and v2, and one row was added.** VERIFIED. Nine went up and five went down. All three baseline columns changed from whole numbers to decimals, and the lead on H3 shrank from 3.3 points to 0.3.
- **Table 4.1 (GenomicBenchmarks): 4 of 8 HyenaDNA cells changed.** VERIFIED. The headline claim went from "SotA on all 8 datasets" to "7 of 8". v1's own table already contradicted "all 8": on Coding vs Intergenomic, HyenaDNA's 87.6 equalled the CNN and was below the Transformer's 88.8.
- **v2 is inconsistent with itself.** VERIFIED. The pretrained GPT baseline has different numbers in Table 4.1 and Table A.4 on all 8 datasets (Coding vs Intergenomic: 88.8 in one, 91.2 in the other).
- **The evaluation code reports on the test set and picks the checkpoint on it.** VERIFIED. For both benchmarks, the dataset classes rewrite the "val" split to "test", and the checkpoint callback keeps the epoch with the best "val" score.
- **The recipe for these tables is not public in plain form.** VERIFIED. v2 swapped v1's exact per-task hyperparameters for ranges and points to the code repository; the repository keeps them only inside a Docker image. For Table 4.1 the maintainer said in 2023 that they "don't have those readily available" (issue #37).
- **Rebuilt on a laptop, Coding vs Intergenomic comes out at 90.46 ± 0.06 (final epoch) and 90.72 ± 0.11 (best epoch), three seeds, 15 minutes each.** VERIFIED. That is about 3 points above v1's 87.6 and 0.6 to 0.8 below v2's 91.3, from the public checkpoint, public data and the repository's own model code and default settings. A second number, Human Enhancers Cohn, comes out at 68.67 ± 0.22 (final) and 72.55 ± 0.22 (best epoch), short of both v1's 73.8 and v2's 74.2; there, choosing the epoch on the test set is worth 3.9 points, about ten times the v1 to v2 change. VERIFIED. See section 6.

---

## 1. Sources and versions

All VERIFIED.

| Thing | Identifier | Date | Licence |
|---|---|---|---|
| Paper v1 | arXiv 2306.15794v1 | 27 Jun 2023 | arXiv |
| Paper v2 | arXiv 2306.15794v2 | 14 Nov 2023 | arXiv |
| Code | `HazyResearch/hyena-dna` on GitHub, HEAD `d553021`; 44 commits, 26 Jun to 3 Dec 2023 | | Apache-2.0 |
| Checkpoint | `LongSafari/hyenadna-tiny-1k-seqlen` on Hugging Face, revision `eed1f67378` | 22 Jun 2023 | BSD-3-Clause |
| Data | `katarinagresova/Genomic_Benchmarks_demo_coding_vs_intergenomic_seqs` on Hugging Face, revision `85458172ca` | 4 Oct 2023 | none on the card; GenomicBenchmarks is Apache-2.0 |
| Data | `katarinagresova/Genomic_Benchmarks_human_enhancers_cohn` on Hugging Face, revision `49ef8d0d80` | 13 Mar 2023 | as above |

**The checkpoint predates v1 and has not changed since.** VERIFIED. `weights.ckpt` has the same SHA-256 (`1aab9cfb…b764b0ad`) at every Hugging Face revision from 22 Jun 2023 to the current one (13 Aug 2023, a README edit). Its saved Lightning state records its own pretraining: hg38, sequence length 1,024, 100 epochs, 13,300 steps, bf16, seed 2222, Lightning 1.8.6, Weights & Biases group `23-03-23-00-00-35--hg38--hg_lay2` (a run from 23 March 2023).

**Whether this is the checkpoint behind Table 4.1 is UNVERIFIED.** The repository's `configs/experiment/hg38/genomic_benchmark.yaml` (line 91) points at a file on a researcher's cluster, `/local-scratch/.../outputs/2023-04-14/2_128_1024.ckpt`. The name matches the shape (2 layers, width 128, length 1,024), but the date in the path is 14 April, not 23 March.

---

## 2. Table 4.2, Nucleotide Transformer benchmarks: v1 against v2

The metric is MCC for enhancers and histone marks and F1 for promoters and splice sites (both versions say so in the caption). HyenaDNA column, 1.6M parameters. VERIFIED by diffing the two PDFs.

| Task | v1 | v2 | Change |
|---|---|---|---|
| Enhancer | 59.7 | 62.6 | +2.9 |
| Enhancer types | 56.7 | 55.7 | −1.0 |
| H3 | 82.3 | 81.7 | −0.6 |
| H3K4me1 | 56.7 | 57.1 | +0.4 |
| H3K4me2 | 51.8 | 53.9 | +2.1 |
| H3K4me3 | 61.2 | 61.2 | none |
| H3K9ac | 63.6 | 65.1 | +1.5 |
| H3K14ac | 65.5 | 66.3 | +0.8 |
| H3K36me3 | 65.7 | 65.3 | −0.4 |
| H3K79me3 | 71.4 | 71.6 | +0.2 |
| H4 | 79.8 | 79.6 | −0.2 |
| H4ac | 63.3 | 63.7 | +0.4 |
| Promoter all | 96.5 | 96.5 | none |
| Promoter non-TATA | 96.7 | 96.6 | −0.1 |
| Promoter TATA | 96.4 | 96.7 | +0.3 |
| Splice acceptor | 96.6 | 96.6 | none |
| Splice donor | 96.8 | 97.3 | +0.5 |
| Splice all | (absent) | 97.9 | new row |

- **14 of 17 cells changed; 3 did not; 1 row was added.** VERIFIED. Nine went up and five went down.
- **The baselines changed form.** VERIFIED. In v1 every NT baseline is a whole number (for example Enhancer 50.0, 55.0, 55.0); in v2 they are decimals (53.5, 59.3, 58.0). Why is UNVERIFIED; one possibility is that v1 read them off the NT preprint's figures.
- **The H3 lead shrank from 3.3 to 0.3 points.** VERIFIED arithmetic: v1 82.3 against NT 79.0; v2 81.7 against NT 81.4.
- **"SotA on 12 of 17" became "12 of 18".** VERIFIED by recounting both tables; both counts are right. In v2, HyenaDNA wins 11 of the 12 MCC tasks (not H4) and 1 of the 6 F1 tasks (Promoter TATA).
- **The test sets are not the NT test sets.** VERIFIED in both versions' appendix: "The Nucleotide Transformer study did not provide their exact train-test splits, except for the enhancer dataset. Therefore, we generated our own train-test splits using a 90:10 ratio." So for 17 of the 18 rows, the HyenaDNA column and the NT columns were scored on different test data. v1 added "We plan to provide a Python script to download the data, generate splits and preprocess"; v2 drops that sentence.

---

## 3. Table 4.1, GenomicBenchmarks: v1 against v2

Top-1 accuracy (%). VERIFIED by diffing the two PDFs.

| Dataset | CNN | v1 Transformer (v2 "GPT") | v2 DNABERT (new) | HyenaDNA v1 | HyenaDNA v2 |
|---|---|---|---|---|---|
| Mouse Enhancers | 69.0 | 80.1 | 66.9 | 84.3 (+15.3) | 85.1 |
| Coding vs Intergenomic | 87.6 | 88.8 | 92.5 | 87.6 (+3.5) | 91.3 |
| Human vs Worm | 93.0 | 95.6 | 96.5 | 96.5 (+3.5) | 96.6 |
| Human Enhancers Cohn | 69.5 | 70.5 | 74.0 | 73.8 (+4.3) | 74.2 |
| Human Enhancers Ensembl | 68.9 | 83.5 | 85.7 | 89.2 (+20.3) | 89.2 |
| Human Regulatory | 93.3 | 91.5 | 88.1 | 93.8 (+0.5) | 93.8 |
| Human Nontata Promoters | 84.6 | 87.7 | 85.6 | 96.6 (+12) | 96.6 |
| Human OCR Ensembl | 68.0 | 73.0 | 75.1 | 80.9 (+12.9) | 80.9 |

- **4 of 8 HyenaDNA cells changed** (Mouse Enhancers, Coding vs Intergenomic, Human vs Worm, Cohn). VERIFIED. The CNN and Transformer columns did not change.
- **v2 adds DNABERT, which beats HyenaDNA on Coding vs Intergenomic (92.5 against 91.3).** VERIFIED. In v2, HyenaDNA's lead over the best baseline is 0.1 on Human vs Worm and 0.2 on Cohn.
- **The claim changed.** VERIFIED. Abstract and introduction: v1 "surpasses SotA on all 8 datasets on average by +9 accuracy points"; v2 "on 7 of 8 datasets on average by +10 accuracy points".
- **Where +9 and +10 come from.** v1's +9 equals the mean of the eight printed margins (72.3 / 8 = 9.04), which are all margins over the CNN. VERIFIED arithmetic. v2's +10 matches the mean margin over the CNN on the 7 datasets HyenaDNA wins (70.1 / 7 = 10.01); over all 8 it would be 9.2. That this is how +10 was computed is UNVERIFIED (inference from the arithmetic).
- **v1's own table contradicted "all 8".** VERIFIED. On Coding vs Intergenomic, v1 printed HyenaDNA 87.6, equal to the CNN (87.6) and below the Transformer (88.8), yet the text says SotA on all 8.
- **v1's "87.6 (+3.5)" does not add up.** VERIFIED: 87.6 minus the CNN's 87.6 is 0, not 3.5. 87.6 + 3.5 = 91.1, close to v2's 91.3. The hypothesis that v1 copied the CNN's value into the HyenaDNA cell is UNVERIFIED. A check on derived numbers (a margin must equal its two inputs' difference) catches this cell automatically.

### v2 disagrees with itself on the GPT baseline

VERIFIED. Table 4.1 in v2 calls its third column "GPT from 4.1" (pretrained). Appendix Table A.4 in the same PDF has a "GPT, pretrained: yes" column. They differ on all 8 datasets:

| Dataset | GPT in Table 4.1 | GPT (pretrained) in Table A.4 |
|---|---|---|
| Mouse Enhancers | 80.1 | 79.3 |
| Coding vs Intergenomic | 88.8 | 91.2 |
| Human vs Worm | 95.6 | 96.6 |
| Human Enhancers Cohn | 70.5 | 72.9 |
| Human Enhancers Ensembl | 83.5 | 88.3 |
| Human Regulatory | 91.5 | 91.8 |
| Human Nontata Promoters | 87.7 | 90.1 |
| Human OCR Ensembl | 73.0 | 79.9 |

The HyenaDNA and DNABERT columns of Table A.4 match Table 4.1 exactly; only GPT differs. With Table A.4's GPT number, Human vs Worm is a tie (96.6 against 96.6), so "7 of 8" would become 6 wins and a tie. Which GPT column is right, and why there are two, is UNVERIFIED.

---

## 4. Methods text: what v2 took out

- **Exact hyperparameters became ranges.** VERIFIED. v1 Table A.3 gave per-task NT settings (batch 256, learning rates 6e-4 or 7e-4, task-specific weight decay and dropout, with footnotes per histone mark). v2 replaces it with Table A.5, ranges only (learning rate 2e-4 to 1e-3, batch 256 to 1024, and so on), and the line "Exact hyperparameters per dataset can be found in our code repository."
- **In the repository they are only inside a Docker image.** VERIFIED. README line 125 (`docker pull hyenadna/hyena-dna-nt6:latest`) says the image holds "the exact Nucleotide Transformer datasets/splits, pretrained weights, and hyperparameters"; a file named `launch_commands_nucleotide_transformer` inside it has the launch commands. No such file is in the git history.
- **For Table 4.1 there is no recipe at all.** VERIFIED. Both versions give only ranges for GenomicBenchmarks (v1 Table A.2, v2 Table A.3). Issue #37 asked which settings produced each number; the maintainer replied that they "don't have those readily available".
- **The NT width was 256 in the paper before it was 256 in the code.** VERIFIED. Both versions say the NT model is 2 layers, width 256. The repository's NT experiment config had `d_model: 128` until commit `2cd788b` on 11 Aug 2023.

---

## 5. What the code does

### Timeline of the evaluation commits (all times UTC, from `git log`)

| Commit | When | Message | What it changes |
|---|---|---|---|
| `372625a` | 26 Jun 2023 | first commit | One day before v1. |
| `0a3d1c9` | 11 Aug 2023 21:43:59 | "correct nuc trans val/test dataloader, requires eval shuffle for correct mcc calc" | Adds `shuffle=self.shuffle_eval` to the NT val and test loaders; adds the comment "we're combining val/test into one" (`src/dataloaders/genomics.py` lines 382 to 387 at HEAD). Before it, both loaders used `shuffle=False`. |
| `7a65a1e` | 11 Aug 2023 22:16:52 | "change default config setting on nuc trans, load backbone" | Turns on loading the pretrained backbone for NT by default. |
| `2cd788b` | 11 Aug 2023 22:19:33 | "update default config settings species, nuc trans" | NT `d_model` 128 to 256. |
| (Hugging Face) | 11 Aug 2023 22:26:31 | `LongSafari/hyenadna-tiny-1k-seqlen-d256` created | The width-256 checkpoint appears 7 minutes after `2cd788b`. |
| `1c22069` | 13 Aug 2023 19:28:05 | "update NT metrics default, add weights from Huggingface for NT datasets" | Promoter and splice metrics switch from `f1_binary` to `f1_macro`. |
| `99fa94c` | 17 Oct 2023 02:12:44 | "new Docker container to reproduce Nucleotide Transf datasets results…" | The Docker route above. |
| `bba7c81` | 31 Oct 2023 23:25:25 | "update nuc trans dataset with mask multiclass task, and config" | NT experiment config now logs `accuracy` only, while the checkpoint still monitors `val/mcc`. |
| (arXiv) | 14 Nov 2023 | v2 | |
| `d553021` | 3 Dec 2023 | last commit | |

So within 43 minutes on 11 August 2023, the MCC fix, the backbone default, the width change and the new checkpoint all landed. VERIFIED (timestamps). That any of them produced a v2 number is UNVERIFIED.

### How the numbers are scored

- **"Validation" is the test set.** VERIFIED. `nucleotide_transformer_dataset.py` line 59 and `genomic_bench_dataset.py` line 161 both say: change "val" split to "test". No val available, just test.
- **The checkpoint is chosen on that test set.** VERIFIED. `configs/pipeline/nucleotide_transformer.yaml` line 18 monitors `val/${dataset.metric}` (mode max); `configs/pipeline/genomic_benchmark.yaml` line 12 monitors `val/accuracy`. The checkpoint callback and the plateau scheduler both read it. Whether the paper reports the best-epoch value or the last-epoch value is UNVERIFIED; the code's default keeps the best.
- **MCC is computed per batch and then averaged.** VERIFIED. `src/tasks/metrics.py` line 86 calls scikit-learn's `matthews_corrcoef` on one batch; `train.py` line 342 logs it with `on_epoch=True`, and the comment on line 351 notes that Lightning "takes the mean to reduce it". The NT number is therefore a batch-size-weighted mean of per-batch MCCs, not one MCC over the whole test set.
- **Why shuffling matters for that.** VERIFIED by simulation ([`rebuild/mcc_sim.py`](./rebuild/mcc_sim.py)): a classifier with a whole-set MCC of 0.596, scored in batches of 128 on a test set stored class by class, gets a batch-averaged MCC of 0.003, because most batches hold one class. Shuffled, the batch average is 0.596 (range 0.595 to 0.597 over 20 shuffles). So the fix in `0a3d1c9` matters a great deal if the NT files are stored class by class, and very little otherwise. Whether they are is UNVERIFIED (the NT splits are only in the Docker image). v1's MCCs are far from 0, so v1 was not scored on class-sorted unshuffled batches with this code; what v1 was scored with is UNVERIFIED.
- **Class-by-class storage is real in this benchmark family.** VERIFIED for Human Enhancers Cohn on Hugging Face: its train and test parquet files are sorted by label. Coding vs Intergenomic is not. (Accuracy is not affected by order; only the batch-averaged MCC is.)
- **The default repository can no longer report MCC.** VERIFIED. Since `bba7c81` the NT experiment logs `accuracy` only, so `ModelCheckpoint(monitor='val/mcc')` fails; issue #31 (24 Nov 2023) is that crash, and #65 shows a user commenting the accuracy line out.

---

## 6. Rebuild on a laptop

**The question:** with only public parts (the checkpoint, the public data, the repository's own model code and default settings), what does HyenaDNA score on Coding vs Intergenomic, the cell that read 87.6 in v1 and 91.3 in v2?

### Result: Coding vs Intergenomic (GenomicBenchmarks), test accuracy over all 25,000 test sequences

| Seed | After epoch 10 (final) | Best epoch (what the repo's checkpoint would keep) | Time |
|---|---|---|---|
| 2222 (the repo's seed) | 90.46 | 90.85 (epoch 6) | 15.8 min |
| 1 | 90.51 | 90.64 (epoch 7) | 15.4 min |
| 2 | 90.40 | 90.68 (epoch 5) | 14.6 min |
| **Mean ± SD** | **90.46 ± 0.06** | **90.72 ± 0.11** | |

VERIFIED ([`rebuild/runs/coding_seed*.jsonl`](./rebuild/runs/), one line per epoch).

- **Against v1's 87.6:** every seed beat 87.6 after one epoch (88.8 to 89.8) and stayed above it at every epoch. The rebuild sits about 3 points above v1's printed value.
- **Against v2's 91.3:** the rebuild is 0.8 points below on the final epoch and 0.6 below on the best epoch, after 10 of the repository's 100 epochs and with settings no one published (issue #37).
- **Against the baselines:** above the CNN (87.6) and v2's Table 4.1 GPT (88.8); below v2's Table A.4 GPT (91.2) and DNABERT (92.5).
- **What this supports:** the laptop number is much closer to v2 than to v1. That fits the hypothesis that v1's 87.6 was a copied CNN value and not HyenaDNA's real score. It does not prove it: UNVERIFIED.
- **Best epoch against final epoch:** choosing the epoch on the test set adds 0.26 points on average here (0.13 to 0.39 per seed). Small, but it is the direction of every published number scored this way.

### Second number: Human Enhancers Cohn, test accuracy over all 6,948 test sequences

Same script, same settings, with `max_length` 500 as in the repository README's own Cohn example. The repository's dataset class pads to `dataset.max_length`, so inputs are 500 tokens long. The data is 20,843 training and 6,948 test sequences, stored sorted by label; accuracy does not depend on the order.

| Seed | After epoch 10 (final) | Best epoch (what the repo's checkpoint would keep) | Time |
|---|---|---|---|
| 2222 | 68.45 | 72.41 (epoch 2) | 19.8 min |
| 1 | 68.90 | 72.44 (epoch 3) | 14.4 min |
| 2 | 68.65 | 72.81 (epoch 3) | 38.9 min |
| **Mean ± SD** | **68.67 ± 0.22** | **72.55 ± 0.22** | |

VERIFIED ([`rebuild/runs/cohn_seed*.jsonl`](./rebuild/runs/)). The times differ because other work was running on the laptop; the number of steps was the same.

- **Against v1's 73.8 and v2's 74.2:** the best-epoch mean is 1.3 points below v1 and 1.7 below v2. The final-epoch mean is 5.1 and 5.5 below. Neither paper number was reached with the default settings.
- **Against the baselines:** the best epoch is above the CNN (69.5) and v2's Table 4.1 GPT (70.5), and below Table A.4's GPT (72.9) and DNABERT (74.0). The final epoch is below the CNN.
- **The model overfits after epoch 2 or 3.** VERIFIED from the logs. Training loss falls every epoch (0.57 to 0.19 for seed 2222) while test loss rises (0.55 to 0.89), and test accuracy drifts down from its peak.
- **Choosing the epoch on the test set is worth 3.9 points here** (3.5 to 4.2 per seed), against 0.26 on Coding vs Intergenomic. On Cohn, which epoch gets reported moves the number about ten times as much as the change between v1 and v2 (0.4).
- **What this supports:** for a cell like this, the published value cannot be read without knowing which epoch was kept and on which split it was chosen. The repository's default keeps the best test epoch. Whether the paper's 73.8 and 74.2 are best-epoch values, and which settings produced them, is UNVERIFIED (issue #37).

### Exact settings

All taken from `configs/experiment/hg38/genomic_benchmark.yaml` and `configs/dataset/genomic_benchmark.yaml` at `d553021`, unless listed under "Departures".

- **Model:** the repository's own `standalone_hyenadna.py` (imported from the clone), 2 layers, width 128, d_inner 512, Hyena filter order 64, embed dropout 0.1, residual dropout 0, `l_max` 1,026. 436,354 parameters. Backbone loaded from `weights.ckpt` (59 tensors, the same key mapping as the repository's `huggingface.py`); a fresh linear head on the mean over all positions (the repository's `SequenceDecoder`, mode `pool`). Before fine-tuning, test accuracy is 50.0%.
- **Tokens:** the repository's `CharacterTokenizer` ids (special tokens 0 to 6, A 7, C 8, G 9, T 10, N 11), left padding with `[PAD]` (4), no end token, truncation on the right.
- **Data:** the Hugging Face copies of GenomicBenchmarks (revisions in section 1). Coding vs Intergenomic: 75,000 train and 25,000 test sequences, 200 bp, balanced; `max_length` 256 (the experiment default).
- **Optimiser:** AdamW, learning rate 6e-4, betas 0.9 and 0.999, weight decay 0.1, with the Hyena filter parameters in their own group at weight decay 0 (as `train.py` `configure_optimizers` does). Gradient clipping at 1.0. Batch 128.
- **Schedule:** timm-style cosine stepped per batch, warm-up from 1e-6 over 1% of `t_initial`, floor at 0.1 × learning rate. `t_initial` is computed as the repository does, from the config's `train_len` (100,000, which is the whole dataset, not the 75,000 training sequences), so the cosine had reached only 75% of its cycle when training stopped.
- **Seeds:** 2222 (the repository's), 1 and 2.
- **Machine:** Apple M4, 16 GB, PyTorch 2.10.0 on the MPS backend, Python 3.14. About 100 seconds per epoch.

### Departures from the repository's recipe

- **10 epochs, not 100.** 100 epochs would take about 2.8 hours per seed on this laptop. Over the last four epochs every seed stayed between 90.3 and 90.7; earlier epochs wobbled between 88.8 and 90.9.
- **fp32, not fp16 mixed precision** (`precision: 16` in the config). MPS has no matching AMP path in this code.
- **No PyTorch Lightning or Hydra.** A short script ([`rebuild/finetune.py`](./rebuild/finetune.py)) reproduces the steps above; the model code is the repository's.
- **Pretrained checkpoint:** the public `hyenadna-tiny-1k-seqlen`, not the cluster path in the config (section 1).

### Run it yourself

```bash
cd evidence/hyenadna/rebuild
python3 fetch.py                     # the repository at d553021, the checkpoint and both datasets, each checked by SHA-256 (about 22 MB)
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run_all.sh                         # six runs of 10 epochs, about 2 hours in all on an Apple M4
python3 summarise.py                 # the two tables above, from runs/
```

`run_all.sh` writes over the committed logs in `runs/`, so `git diff` shows how a new run compares.

### Licences for the rebuild

| Part | Licence |
|---|---|
| HyenaDNA code (`standalone_hyenadna.py`) | Apache-2.0 |
| Checkpoint `LongSafari/hyenadna-tiny-1k-seqlen` | BSD-3-Clause (Hugging Face model card) |
| GenomicBenchmarks datasets | The Hugging Face dataset cards state no licence; the GenomicBenchmarks project (github.com/ML-Bioinfo-CEITEC/genomic_benchmarks) is Apache-2.0 and asks to be cited (Grešová et al., 2023, BMC Genomic Data). |

None of these is copied into this repository: `fetch.py` downloads them.

---

## 7. Issues worth citing (GitHub API, read 24 Nov 2026)

| Issue | Opened | State | What it says |
|---|---|---|---|
| #19 | 25 Sep 2023 | closed | Fine-tuning on NT through the Colab gives low MCC; maintainer lists what the Colab lacks (cosine schedule, per-layer weight decay, gradient clipping, mixed precision). |
| #31 | 24 Nov 2023 | closed | Default repo crashes: `val/mcc` not found. |
| #37 | 20 Dec 2023 | closed | Cannot reproduce Table 4.1; asks for per-dataset settings; maintainer: "don't have those readily available". |
| #38 | 20 Dec 2023 | closed | Cannot reproduce Table 4.2; answer: "It's in the docker image". |
| #59 | 25 Mar 2024 | open, no reply | Cannot reproduce NT results; HPC forbids Docker; asks for the launch-commands file outside the image. |
| #65 | 16 Apr 2024 | open, no reply | "Failure to reproduce the hyenaDNA reported results on NT tasks", with the official checkpoint and a 2k model. |
| #80 | 15 Nov 2024 | open | Which checkpoint and learning rate for GenomicBenchmarks; one reply says to read the config files. |

The repository had 811 stars and 39 open issues (GitHub API, 24 Nov 2026).

---

## 8. Where this sits in Provenome's store

- **Cells across versions:** every HyenaDNA cell is a `Number` with a `VALUE_IN` relationship to each version that prints it; the 18 changed cells in sections 2 and 3 are among the 70 the pipeline finds changed.
- **Checks that fire on real data:** "87.6 (+3.5)" fails the margin check, "SotA on all 8" fails the claim check against its own table, GPT's two values in v2 raise the two-values check, and the 91.1 draft (section 9) raises the hidden-draft check.
- **Candidates, labelled as candidates:** the commits and checkpoint revisions dated between v1 and v2 sit beside the numbers that moved. The store never says "caused by".
- **Recipe gaps:** issues #37, #38, #59 and #65 `MENTION` the tables they are about.
- **Rebuilds and notes:** the two rebuilds in section 6 are `Rebuild` nodes linked by `REBUILDS` to their cells and by `USED` to the checkpoint and the commit, with the settings and every seed's accuracy per epoch; the findings in sections 4 and 5 are `Note` nodes `ABOUT` the tables, each naming its source.

---

## 9. The LaTeX source (added 25 November 2026)

arXiv keeps each version's LaTeX source (`https://arxiv.org/e-print/2306.15794v1` and `v2`, about 1.9 MB each). Both have a `tables/source/` folder with one `.tex` file per table.

- **The tables are plain text there.** VERIFIED. `genomic_benchmarks.tex` and `nuctrans.tex` are ordinary `tabular` blocks, one row per line, cells split by `&`. No PDF extraction is needed for this paper.
- **Bold marks the cell the authors call best.** VERIFIED. v2 wraps the claimed winner in each row in `\textbf{}` (for example DNABERT's 92.5 on Coding vs Intergenomic). That gives a free automatic check: is the bold cell really the highest in its row?
- **v2's source keeps a commented-out draft of Table 4.1, and in it Coding vs Intergenomic reads 91.1 (+3.5).** VERIFIED (`tables/source/genomic_benchmarks.tex` in v2's source, the block after `\end{wraptable}`, every line starting `%`, so it is not printed). The draft has a DNABERT column filled with "X" placeholders and the v1 margins, so it sits between v1 and v2. 91.1 is exactly 87.6 + 3.5. This is strong support, from the authors' own file, for the reading that v1's 87.6 was the CNN's value pasted into HyenaDNA's cell, and that the intended value was 91.1 (later 91.3). The authors have not said so: the cause stays UNVERIFIED, but it is no longer only arithmetic.
- **v1's Table 4.2 source carries hidden values too.** VERIFIED. Each row has a commented-out cell (Enhancer `%& 0.51`, H3 `%& 0.73`, and so on), on a 0 to 1 scale. What they were is UNVERIFIED.
- **What this meant for Provenome:** reading the source, not only the PDF, makes "any paper" practical (most ML papers on arXiv ship source) and adds two kinds of evidence a PDF cannot give: the authors' own "best" markers, and drafts they commented out.
