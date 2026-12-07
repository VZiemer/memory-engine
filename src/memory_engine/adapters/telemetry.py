import json
import logging
import os
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource

class JsonFormatter(logging.Formatter):
    def format(self, record):
        return json.dumps({'level':record.levelname,'event':record.getMessage(),**getattr(record,'event_data',{})},default=str)

def setup():
    handler=logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    logger=logging.getLogger('memory_engine')
    logger.setLevel(logging.INFO)
    logger.addHandler(handler)
    logger.propagate=False
    provider=TracerProvider(resource=Resource.create({'service.name':'memory-engine'}))
    if os.environ.get('OTEL_EXPORTER_OTLP_ENDPOINT'):
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    trace.set_tracer_provider(provider)
