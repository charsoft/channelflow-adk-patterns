# Copyright 2025 Google LLC
# Licensed under the Apache License, Version 2.0

"""OpenTelemetry Cloud Trace exporter with trace-correlated Cloud Logging summaries."""

import json
from collections.abc import Sequence
from typing import Any

from google.cloud import logging as google_cloud_logging
from opentelemetry.exporter.cloud_trace import CloudTraceSpanExporter
from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.sdk.trace.export import SpanExportResult


class CloudTraceLoggingSpanExporter(CloudTraceSpanExporter):
    """Exports spans to Cloud Trace and emits GenAI token/agent summaries to Cloud Logging."""

    def __init__(
        self,
        logging_client: google_cloud_logging.Client | None = None,
        log_name: str = "agent_span_summaries",
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self.logging_client = logging_client or google_cloud_logging.Client(
            project=self.project_id
        )
        self.cloud_logger = self.logging_client.logger(log_name)

    @staticmethod
    def sanitize_attrs(attributes: dict[str, Any]) -> dict[str, Any]:
        return {
            key: json.dumps(val) if isinstance(val, dict) else val
            for key, val in attributes.items()
        }

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        for span in spans:
            try:
                span_context = span.get_span_context()
                trace_id = f"{span_context.trace_id:032x}"
                span_id = f"{span_context.span_id:016x}"

                try:
                    attrs = json.loads(span.to_json()).get("attributes", {})
                except Exception:
                    attrs = dict(span.attributes) if hasattr(span, "attributes") else {}

                clean_attrs = self.sanitize_attrs(attrs)
                input_tokens = (
                    clean_attrs.get("gen_ai.usage.input_tokens")
                    or clean_attrs.get("llm.token_count.prompt")
                    or 0
                )
                output_tokens = (
                    clean_attrs.get("gen_ai.usage.output_tokens")
                    or clean_attrs.get("llm.token_count.candidates")
                    or 0
                )
                agent_name = clean_attrs.get("gen_ai.agent.name", "unknown")

                payload = {
                    "message": f"Agent {agent_name} telemetry summary.",
                    "vertex_agent": {
                        "event_id": clean_attrs.get("gcp.vertex.agent.event_id", "unknown"),
                        "agent_name": agent_name,
                    },
                    "usage": {
                        "input_tokens": int(input_tokens),
                        "output_tokens": int(output_tokens),
                        "total_tokens": int(input_tokens) + int(output_tokens),
                    },
                    "span": {
                        "name": getattr(span, "name", "unknown"),
                        "trace_id": trace_id,
                        "span_id": span_id,
                    },
                }

                self.cloud_logger.log_struct(
                    payload,
                    severity="INFO",
                    labels={"source": "CloudTraceLoggingSpanExporter"},
                    trace=f"projects/{self.project_id}/traces/{trace_id}",
                    span_id=span_id,
                )
            except Exception as exc:
                self.cloud_logger.log_struct(
                    {"message": "Span summary export error", "error": str(exc)},
                    severity="ERROR",
                    labels={"source": "CloudTraceLoggingSpanExporter"},
                )

        # Ensure dict-valued span attributes are serialized before parent Cloud Trace export.
        try:
            for span in spans:
                if hasattr(span, "_attributes") and span._attributes:
                    for key in [k for k, v in span._attributes.items() if isinstance(v, dict)]:
                        span._attributes[key] = json.dumps(span._attributes[key])
            return super().export(spans)
        except Exception as exc:
            self.cloud_logger.log_struct(
                {"message": "Cloud Trace export warning", "error": str(exc)},
                severity="WARNING",
                labels={"source": "CloudTraceLoggingSpanExporter"},
            )
            return SpanExportResult.SUCCESS
