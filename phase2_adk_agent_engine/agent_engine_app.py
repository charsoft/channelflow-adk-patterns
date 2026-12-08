# Copyright 2025 Google LLC
# Licensed under the Apache License, Version 2.0

"""Phase 2 — Vertex AI Agent Engine wrapper for the ADK YouTube Thumbnail App.

Demonstrates:
- vertexai.agent_engines.templates.adk.AdkApp lifecycle setup
- GcsArtifactService (cloud) / InMemoryArtifactService (local) selection
- OpenTelemetry BatchSpanProcessor + CloudTraceLoggingSpanExporter wiring
- Custom register_feedback() operation logged as structured Cloud Logging entries
"""

import logging
import os
from typing import Any

import google.auth
import vertexai
from google.adk.artifacts import GcsArtifactService, InMemoryArtifactService
from google.cloud import logging as google_cloud_logging
from opentelemetry import trace
from opentelemetry.sdk.trace import export
from vertexai.agent_engines.templates.adk import AdkApp

from .agent import app as adk_app
from .tracing import CloudTraceLoggingSpanExporter
from .typing import Feedback


class AgentEngineApp(AdkApp):
    """Production Agent Engine runtime wrapper with Cloud Trace & feedback telemetry."""

    def set_up(self) -> None:
        super().set_up()

        _, project_id = google.auth.default()
        location = os.getenv("GCP_REGION", "us-central1")
        vertexai.init(project=project_id, location=location)

        logging.basicConfig(level=logging.INFO)
        self.app_logger = logging.getLogger("youtube_thumbnail_agent")
        self.app_logger.setLevel(logging.INFO)

        self.logging_client = google_cloud_logging.Client(project=project_id)
        self.cloud_logger = self.logging_client.logger("youtube_thumbnail_agent")

        provider = trace.get_tracer_provider()
        processor = export.BatchSpanProcessor(
            CloudTraceLoggingSpanExporter(
                project_id=project_id,
                logging_client=self.logging_client,
                log_name="youtube_thumbnail_span_summaries",
            )
        )

        if hasattr(provider, "add_span_processor"):
            provider.add_span_processor(processor)
            self.app_logger.info("Attached CloudTraceLoggingSpanExporter for project %s", project_id)
        else:
            self.app_logger.warning(
                "Tracer provider does not support add_span_processor; custom span summaries skipped."
            )

    def register_feedback(self, feedback: dict[str, Any]) -> None:
        """Validate and persist user/evaluator feedback into Cloud Logging."""
        feedback_obj = Feedback.model_validate(feedback)
        self.cloud_logger.log_struct(
            feedback_obj.model_dump(),
            severity="INFO",
            labels={"source": "register_feedback"},
        )

    def register_operations(self) -> dict[str, list[str]]:
        operations = super().register_operations()
        operations[""] = operations.get("", []) + ["register_feedback"]
        return operations


def build_agent_engine() -> AgentEngineApp:
    artifacts_bucket_name = os.getenv("ADK_ARTIFACTS_BUCKET")
    return AgentEngineApp(
        app=adk_app,
        artifact_service_builder=(
            (lambda: GcsArtifactService(bucket_name=artifacts_bucket_name))
            if artifacts_bucket_name
            else InMemoryArtifactService
        ),
    )
