---
title: Fine-tuning and training pipeline design intuition
group: 15 · AI/ML system design
order: 305
---
# Fine-tuning and training pipeline design intuition

## Definition
Fine-tuning adapts a pretrained model on task-specific examples by updating some or all weights; a training pipeline is the reproducible system that versions data, tokenises or featurises it, schedules GPU jobs, checkpoints, evaluates, and registers the resulting artefact. Parameter-efficient methods such as LoRA freeze the base model and train low-rank adapter matrices, while full fine-tuning updates every parameter. The design question is rarely "can we train?" but whether data quality, evaluation, and serving cost justify a new model version over prompting, retrieval, or a smaller specialised model.

## Intuition
Think of pretraining as general education and fine-tuning as rehearsing a narrow job: tone, output format, domain vocabulary, and decision boundaries. It does not reliably inject fresh facts that change weekly; retrieval handles mutable knowledge better. Adapters are like interchangeable tool heads on one machine: many tenants can share a base model while each adapter stays small, auditable, and cheap to roll back.

## Diagram

```
[Dataset] --> [Training: full FT or LoRA adapter] --> [Eval gate]
                                                      |
                                                      v
                                            [Serve base + adapters]
```

## How it works / Formal theory
A pipeline has five stages. (1) Dataset curation: deduplicate, decontaminate against eval sets, filter PII, balance classes, and snapshot with a content hash. (2) Preparation: tokenise to a fixed sequence length, pack sequences, mask prompt tokens so loss applies only to completions. (3) Training: data-parallel or ZeRO/FSDP sharding across GPUs, mixed precision (bf16), gradient checkpointing to trade compute for memory. (4) Evaluation: held-out task metrics plus regression suites for safety and general ability, because catastrophic forgetting is real. (5) Registration: model card linking dataset hash, code commit, hyperparameters, and eval scores.

Memory arithmetic drives hardware choice. Adam keeps two fp32 moments plus fp32 master weights: roughly 16 bytes per parameter before activations.

```
full FT memory ≈ params × (2 bf16 + 4 master + 8 Adam) ≈ 14-16 B/param
7B model ≈ 112 GB -> multi-GPU with FSDP/ZeRO-3
LoRA r=16 on 7B: trainable ≈ 0.1-0.5% of params -> one 40-80 GB GPU
training FLOPs ≈ 6 × N_params × N_tokens (dense model, fwd+bwd)
```

LoRA update: `W' = W + (alpha/r)·B·A`, A is r×d and B is d×r. Rank 8-64 is typical; higher rank fits more but overfits small datasets sooner. Learning rates differ by an order of magnitude: full FT around 1e-5 to 2e-5, LoRA around 1e-4 to 3e-4, cosine decay, 3-10% warmup. Epochs are usually 1-3 for instruction data; more memorises rather than generalises. Checkpoint every N steps to object storage so a preempted spot instance loses minutes, not the run. Orchestrators (Kubernetes jobs, Slurm, SageMaker/Vertex/Azure ML) queue work, but data version, seed, and config must live in version control, not a notebook.

Data quality usually dominates model size: 5,000 carefully reviewed examples with consistent formatting routinely beat 100,000 scraped ones with contradictory labels. Practical curation includes near-duplicate removal (MinHash), length and language filters, toxicity/PII scrubbing, and a small human-audited gold set that every dataset version is compared against. Sequence-length choice is an economic lever too: padding to 4,096 tokens when the median example is 400 wastes most compute, so bucketing by length or packing multiple examples per sequence can cut GPU-hours several-fold. Finally, plan serving before training: adapter count, base-model licence, quantisation tolerance, and latency budget all constrain which training recipe is viable.

## Worked example
Hypothetical: a support copilot fine-tunes a 7B open model on 40,000 resolved tickets averaging 600 tokens: 24M tokens per epoch, 3 epochs = 72M tokens. FLOPs ≈ 6 × 7e9 × 72e6 ≈ 3.0e18. An H100 at an effective 400 TFLOPS needs about 2.1 GPU-hours of pure math; with packing inefficiency and checkpointing, budget 4-6 GPU-hours. LoRA r=16 yields an adapter near 100 MB versus 14 GB full weights, so ten team adapters share one served base. Eval gate: task accuracy up at least 3 points, refusal-rate regression under 0.5 points, else no promotion.

## Comparisons & trade-offs
| Approach | Updates | Artefact | Best when | Risk |
|---|---|---|---|---|
| Prompting + few-shot | none | prompt only | simple behaviour, scarce data | bloat, brittle format |
| RAG | none | index | facts change often | retrieval misses, latency |
| LoRA / QLoRA | adapters | small, swappable | many variants, one GPU | capacity ceiling |
| Full fine-tuning | all weights | large, dedicated serving | deep domain shift, ample data | forgetting, cost |
| Distillation | student model | cheap serving | teacher too slow/expensive | inherits teacher errors |

## Failure modes & traps
Training on eval data (contamination) inflates scores and ships a model that fails live. Imbalanced data teaches the majority class and hides minority harm; report per-slice metrics. Unmasked prompts waste loss on user text and can teach echoing. No checkpointing on spot capacity turns preemption into a restart from zero. Serving a fine-tune without a pinned base-model version breaks reproducibility when the base silently updates. Fine-tuning to fix a retrieval or product-logic bug bakes stale facts into weights where they cannot be patched quickly.

## Interview follow-ups
**Q: Fine-tune or RAG for internal policy Q&A?** A: RAG, because policies change and answers need citations; fine-tune only for tone/format, after checking few-shot prompting.
**Q: Why does LoRA work with so few parameters?** A: Task adaptation has low intrinsic dimensionality; the weight delta is approximately low-rank, so B·A captures most of the change.
**Q: How do you prevent catastrophic forgetting?** A: Lower learning rate, fewer epochs, mix general instruction data, gate on regression evals not just task score.
**Q: Only 500 examples — what do you do?** A: Prompting or light LoRA with augmentation and cross-validation; 500 examples rarely justify full FT and eval variance dominates.
**Q: Reproduce a run six months later?** A: Dataset hash, code commit, seed, config, and base-model revision stored in the registry with the artefact.

## Deep dive — derivations, edge cases and decision rules

### Adapter rank, memory, and the real bottleneck
For a weight matrix $W\in\mathbb{R}^{d\times k}$, LoRA learns $\Delta W=BA$ with $B\in\mathbb{R}^{d\times r}$ and $A\in\mathbb{R}^{r\times k}$. Trainable parameters per adapted matrix are:

$$P_{\text{LoRA}}=r(d+k)\quad\text{versus}\quad P_{\text{full}}=dk$$

For $d=k=4096$ and $r=16$, that is $131{,}072$ parameters instead of $16.8$ million, a $128\times$ reduction for that matrix. Across attention and MLP projections, adapters remain small, yet training memory does not fall by the same factor because frozen base weights, activations, and gradients for adapter paths still reside on GPU. Activation memory grows with batch tokens and hidden size; gradient checkpointing cuts stored activations by recomputing them, typically adding roughly one extra forward pass over checkpointed segments. Throughput therefore depends on sequence packing and kernel efficiency as much as parameter count. Effective tokens also matter: if prompt masking means only $25\%$ of tokens carry loss, a dataset advertised as $100$ million tokens provides $25$ million supervised tokens.

### Clinical note summariser, varying supervised fraction
Suppose a hypothetical clinical summariser fine-tunes a $13$B model on $60{,}000$ notes averaging $900$ tokens, for $54$ million tokens per epoch and three epochs. Training compute approximates $6NT=6\times13\times10^9\times162\times10^6\approx1.26\times10^{19}$ FLOPs. At a sustained $350$ TFLOPS per GPU, pure maths needs about $10$ GPU-hours; at $45\%$ end-to-end efficiency, budget roughly $22$ GPU-hours. Now vary data shape: if notes are padded to $2{,}048$ tokens instead of packed near their true length, processed tokens rise by about $2.28\times$, pushing the budget toward $50$ GPU-hours without adding supervision. If completions are only $180$ of $900$ tokens, supervised tokens per epoch are $10.8$ million, so loss curves should be interpreted against that denominator. Doubling rank from $16$ to $32$ doubles adapter size, perhaps from $160$ MB to $320$ MB, but barely changes step time; the binding constraint remains base-model forward and backward compute.

### Ways training runs mislead their owners
Near-duplicates between training and evaluation notes inflate scores, especially when templates repeat across patients. Label leakage can hide in metadata, such as discharge codes present in input that would not exist at prediction time. Class imbalance lets a model excel on routine notes while failing rare but consequential presentations. Aggressive deduplication may remove legitimately repeated clinical phrases and distort natural frequency. Spot preemption during checkpoint writing can corrupt the newest checkpoint unless writes are atomic and checksummed. Adapter merging introduces another trap: merging $BA$ into a quantised base, then requantising, can shift outputs more than serving the adapter separately. Finally, a fine-tune that improves format compliance may quietly worsen calibration, producing fluent summaries with unwarranted certainty.

### Promotion and recipe thresholds
If supervised examples number under $2{,}000$, then start with prompting or low-rank adapters and cross-validation rather than full fine-tuning. If padding waste exceeds $30\%$ of processed tokens, then implement packing or length bucketing before buying more GPUs. If validation loss rises for two consecutive evaluations while training loss falls, then stop and inspect duplication, label noise, and learning rate instead of adding epochs. If a protected or rare slice regresses by more than $1$ percentage point, then block promotion even when aggregate accuracy improves. If adapter rank doubling yields under $0.3$ points on held-out data, then keep the smaller adapter for serving flexibility. If facts change weekly, then put them in retrieval and reserve fine-tuning for stable behaviour, format, and vocabulary. If checkpoint restore has not been tested, then treat the run as unprotected regardless of checkpoint frequency.

Dataset versioning should include the sampling weights actually used, not merely the source files. Oversampling rare classes, filtering by length, and curriculum ordering all change what the model sees. Recording those choices beside the checkpoint lets a later team distinguish a data-mixture effect from a learning-rate effect when quality shifts.

### Sources
- [LoRA paper](https://arxiv.org/abs/2106.09685)
- [PyTorch FSDP documentation](https://pytorch.org/docs/stable/fsdp.html)

## Cheat sheet
- FLOPs ≈ 6·N·tokens; Adam full FT ≈ 14-16 bytes/param; 7B ≈ 112 GB before activations.
- LoRA: W' = W + (α/r)BA; r 8-64; LR ~1e-4 vs full FT ~1e-5; 1-3 epochs.
- Mask prompt tokens; decontaminate evals; checkpoint to object storage.
- Fine-tune behaviour/format; retrieve mutable facts; gate on task + regression evals.
- Artefact = weights + dataset hash + config + eval report, or it is not deployable.
