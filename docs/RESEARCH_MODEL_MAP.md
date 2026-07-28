# Screenshot Research Map

## Why these models are not one model

The original eight screenshots are a useful menu of specialist methods, but they are
not pieces that can be stacked into a single neural network. They solve
different mathematical problems, consume different datasets, and produce
different kinds of evidence.

Lumina therefore uses a routed system:

1. the Lumina kernel owns identity, sessions, memory, consent, and state;
2. a language-model bridge handles open-ended language and coding;
3. the CTM-inspired lab supplies a bounded temporal deliberation signal;
4. specialist models run only when an input satisfies their data contract;
5. Guardian recalls only explicitly reviewed interaction examples;
6. AEGIS remains a separately authenticated defensive executor.

This prevents a forecast, anomaly score, survival risk, or reinforcement reward
from being mistaken for general reasoning or authorization.

## Image-by-image audit

### Image 1 — “Temporal Fusion Transformer (TFT)”

The label and diagram do not match. The screenshot contains the familiar
encoder/decoder Transformer layout: input/output embeddings, positional
encoding, multi-head attention, feed-forward blocks, and a softmax output. An
actual Temporal Fusion Transformer includes variable-selection networks,
gating, static-covariate encoders, local recurrent processing, and
interpretable attention for multi-horizon time-series forecasts.

Actual idea: combine static attributes, historically observed variables, and
known future inputs to predict several future horizons while exposing which
features and time spans mattered.

Lumina role: a future dataset-gated forecaster for telemetry, maintenance,
resource use, or project timing. It is not the conversational core. The adapter
remains `reserved` because no appropriate multivariate training dataset or
trained checkpoint was recovered.

Primary references:

- [Temporal Fusion Transformers for Interpretable Multi-horizon Time Series Forecasting](https://research.google/pubs/temporal-fusion-transformers-for-interpretable-multi-horizon-time-series-forecasting/)
- [Google Research explanation of TFT components](https://research.google/blog/interpretable-deep-learning-for-time-series-forecasting/)

### Image 2 — ARIMA

This is a workflow rather than a model architecture. Its intended process is:
validate and plot a univariate series, test stationarity, difference or
transform when necessary, use autocorrelation and partial autocorrelation as
diagnostics, fit candidate `(p,d,q)` models, inspect residuals, forecast, and
reverse any transformation.

The pictured “exponential decay” step is not a mandatory ARIMA stage, and ACF/
PACF plots do not replace held-out validation or residual checks.

Lumina role: the transparent forecasting baseline. The repository includes a
local autoregressive baseline and an optional Statsmodels ARIMA adapter. ARIMA
reports unavailable when Statsmodels or a numeric series is absent.

Primary reference:

- [Statsmodels ARIMA model and `(p,d,q)` definition](https://www.statsmodels.org/stable/generated/statsmodels.tsa.arima.model.ARIMA.html)

### Image 3 — XGBoost

The diagram correctly conveys an additive ensemble of decision trees, but its
“weighting increase” language looks closer to a generic boosting or AdaBoost
illustration. XGBoost fits trees against an objective using first- and
second-order gradient information; it is not merely repeated sample
reweighting.

Lumina role: labeled tabular prediction, ranking, or calibrated risk. The
native XGBoost adapter is optional; the tested local fallback uses
scikit-learn’s histogram gradient boosting. Neither is allowed to emit a real
prediction before fitting against a named dataset and validating held-out
performance.

Primary reference:

- [XGBoost: A Scalable Tree Boosting System](https://arxiv.org/abs/1603.02754)

### Images 4 and 6 — Survival analysis (DeepSurv/Cox)

These are duplicate screenshots. Survival analysis predicts time-to-event
behavior while correctly handling censored observations—cases for which the
event was not observed during the available window. Cox proportional hazards
provides a semiparametric baseline. DeepSurv replaces the linear risk function
with a neural network to model nonlinear interactions.

Lumina role: equipment-failure timing, churn, remediation duration, or another
genuine event-time dataset with durations and event indicators. It is not a
generic “danger score.” The tested repository includes a bounded Cox
partial-likelihood implementation. DeepSurv remains reserved and untrained.
Medical use would require separate clinical validation and professional
oversight.

Primary references:

- [Cox, Regression Models and Life-Tables](https://academic.oup.com/jrsssb/article/34/2/187/7027194)
- [DeepSurv: A Cox Proportional Hazards Deep Neural Network](https://arxiv.org/abs/1606.00931)

### Image 5 — Bayesian networks

The diagram shows a directed acyclic graph plus conditional probability tables.
A Bayesian network factorizes a joint distribution into local conditional
distributions, so observing evidence can update beliefs about unobserved nodes.
An arrow encodes a modeling dependency; it does not automatically prove a
causal relationship.

Lumina role: small, inspectable belief models for explicit hypotheses and
evidence—for example, diagnostic dependencies or project-risk assumptions.
The repository includes exact enumeration for bounded Boolean networks,
validates probability tables, and rejects cycles. It does not silently learn a
causal graph from conversation.

Primary references:

- [Stanford CS228 notes: Bayesian networks and DAG factorization](https://ermongroup.github.io/cs228-notes/representation/directed/)
- [pgmpy exact-inference example](https://pgmpy.org/examples/Inference_Discrete_BN.html)

### Image 7 — PPO

The loop is the reinforcement-learning contract: a policy observes state,
chooses an action, receives a reward, and updates from experience. PPO limits
policy changes through a clipped surrogate objective so multiple update epochs
can be used without allowing an arbitrarily large step.

Lumina role: bounded simulations only—such as a bandit experiment or policy
selection in a disposable environment. PPO reward never becomes filesystem,
network, approval, or AEGIS authority. The repository includes a deterministic
clipped-policy bandit laboratory, not a claim of general PPO parity.

Primary reference:

- [Proximal Policy Optimization Algorithms](https://arxiv.org/abs/1707.06347)

### Image 8 — Isolation Forest

Isolation Forest recursively chooses features and split values. An unusual
sample tends to be separated in fewer splits, so short average tree paths are
evidence of anomaly.

Lumina role: calibrated anomaly detection over numeric telemetry, tool behavior,
or another stable feature stream. It can raise a review signal; it cannot label
an event malicious or authorize defensive action by itself. The repository
wraps scikit-learn’s implementation and reverses its decision score so larger
values consistently mean “more anomalous” inside Lumina.

Primary references:

- [Isolation Forest, IEEE ICDM 2008](https://doi.org/10.1109/ICDM.2008.17)
- [Scikit-learn IsolationForest behavior](https://scikit-learn.org/stable/modules/generated/sklearn.ensemble.IsolationForest.html)

## Continuous Thought Machine audit

The user’s CTM concept aligns with Sakana AI’s Continuous Thought Machine, not
Temporal Fusion Transformer. The official CTM has:

- an internal temporal axis decoupled from the input’s own dimensions;
- neuron-private models that process histories of pre-activations;
- histories of post-activations;
- neuron-pair synchronization used as the latent representation;
- task-specific training, outputs, and attention.

The repository’s `CTMDeliberator` preserves the research direction—private
temporal weights, pre/post histories, synchronization, internal ticks,
deterministic seeding, and bounded adaptive halting—but it is deliberately
marked `ctm-inspired-v1` and `paper_accurate=false`. It is a deterministic
deliberation feature, not a trained reproduction of the paper and not evidence
of consciousness.

Primary references:

- [Sakana AI interactive technical report](https://pub.sakana.ai/ctm/)
- [Official Continuous Thought Machines repository](https://github.com/SakanaAI/continuous-thought-machines/)

## What is implemented now

| Capability | Repository state | Required before real-world use |
|---|---|---|
| CTM-inspired temporal trace | Tested | Official parity suite and task training for a paper-accuracy claim |
| Autoregressive baseline | Tested | Named numeric series and held-out evaluation |
| ARIMA | Optional adapter | Statsmodels plus stationarity/residual diagnostics |
| Gradient-boosted risk | Tested implementation | Labeled tabular dataset, calibration, held-out metrics |
| XGBoost | Optional adapter | XGBoost dependency and the same data gates |
| Cox survival | Tested implementation | Durations, censoring indicators, proportional-hazard checks |
| DeepSurv | Reserved/untrained | PyTorch, event-time data, baseline comparison |
| Boolean Bayesian network | Tested | Expert-reviewed DAG and probability tables |
| PPO bandit lab | Tested simulation | Remains isolated from consequential actions |
| Isolation Forest | Tested implementation | Stable feature schema and calibrated contamination threshold |
| TFT | Reserved/untrained | Multivariate horizon dataset, checkpoint, baseline comparison |

The runtime refuses to turn a screenshot, model class, or installed dependency
into a fabricated “trained” status.

## Added image — noninjective constant-Jacobian map

The later image is not another machine-learning model. It shows the
Alpöge/Fable three-variable polynomial counterexample announced in July 2026.
The map has constant Jacobian determinant `-2`, yet three distinct rational
points map to `(-1/4, 0, 0)`. Thus every finite point is locally reversible
while the complete map is not globally one-to-one.

Lumina role: an ambiguity and provenance lesson for the Inverted Fractal Ball.
The exact map is a diagnostic fiber lens. Distinct reasoning branches that
share a lossy projection remain distinct, their branch IDs are retained, and
the CTM-inspired lab receives an ambiguity count. It is not a new foundation
model, an information-preserving embedding, or evidence of consciousness.

The screenshot’s second witness is `(1, -3/2, 13/2)`; reading it as
`(1, -1/2, 13/2)` breaks the advertised collision.

Primary and independently checkable sources:

- [Original Alpöge announcement](https://x.com/__alpoge__/status/2079028340955197566)
- [Independent Lean 4 verification](https://zenodo.org/records/21514514)
- [Graded Keller maps and the Jacobian Conjecture](https://arxiv.org/abs/2607.20210)
- [Exact structural audit](https://nasqret.github.io/jacobian-counterexample/book/index.html)

The public result was only days old at this audit. The finite identities are
exactly checkable; formal publication and historical-priority assessment are a
separate matter.
