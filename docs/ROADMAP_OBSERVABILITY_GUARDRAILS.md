# Next Phase Blueprint: Agent Observability & Enterprise Guardrails

ChannelFlow's current production build proves out **event-driven multi-agent choreography**, **durable Firestore/GCS persistence**, **parallel Cloud Run fan-out**, and **dynamic model resolution**.

It does **not** yet include the latest production **agent observability/logging stack** or **enterprise guardrails**. Below is the concrete design for slotting both into the existing ADK-patterned architecture without coupling business logic to infrastructure.

---

## 1. Agent Observability, Structured Logging & Evals

### Current State
- Real-time user-facing progress is streamed via SSE backed by Firestore status fields.
- Backend diagnostics rely primarily on stdout logs (`print()`) captured by Cloud Run Logging.

### Target Production Upgrade
1. **OpenTelemetry + GenAI Semantic Conventions**
   - Wrap `EventBus._publish()` and each agent handler in an OpenTelemetry span carrying `video_id`, `agent.name`, `event.type`, and ADK `invocation_id`.
   - Record GenAI span attributes (`gen_ai.system`, `gen_ai.request.model`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`, stage wall-clock latency) exported directly to **Google Cloud Trace** & **Cloud Monitoring**.
2. **Structured Correlation Logging**
   - Replace ad-hoc `print()` calls with structured JSON logging (`google-cloud-logging` / Python `logging`) attaching `trace`, `span_id`, `video_id`, and `stage` so every log line across FastAPI and the Remotion Cloud Run microservice correlates in a single Cloud Trace waterfall.
3. **ADK Trajectory & Quality Evaluation**
   - Add golden-transcript regression fixtures evaluating `AnalysisAgent` (schema validity + timestamp alignment score distribution) and `CopywriterAgent` (channel constraints, tone adherence) in CI prior to Cloud Run rollout.

---

## 2. Enterprise Guardrails & Governance

### Current State
- Owner-scoped Firestore authorization (`owned_video` checks) and transactional pipeline locking (`claim_pipeline`).
- Output schema enforcement via Gemini JSON mode and deterministic post-processing (`_align_shorts_candidates`).

### Target Production Upgrade
1. **Input / Output Policy Gates (ADK Callbacks + Model Armor)**
   - Intercept prompts and responses centrally via ADK `before_model_callback` / `after_model_callback` (or a shared `GuardedGenAIClient` wrapper) calling **Google Cloud Model Armor** for:
     - Prompt-injection & jailbreak screening on untrusted YouTube transcripts/titles.
     - PII / sensitive-data detection before publishing social copy or thumbnails.
     - Brand-safety & content-policy verification on generated visual prompts before invoking Imagen.
2. **Cost, Quota & Reliability Controls**
   - Per-user / per-video token and image-generation budgets tracked in Firestore before dispatching expensive downstream fan-out stages (`VisualsAgent` → `RemotionAgent`).
   - Bounded retry policies with jitter and a dead-letter state/queue (Cloud Tasks or Pub/Sub) so transient API failures recover automatically instead of stopping mid-pipeline.
3. **Audit Trail for Human-in-the-Loop Publishing**
   - Persist immutable prompt versions, resolved model IDs, and guardrail verdicts alongside each generated asset so `PublisherAgent` enforces an explicit policy + human-approval gate before external social posting.
