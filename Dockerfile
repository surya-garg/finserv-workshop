
FROM --platform=linux/arm64 public.ecr.aws/docker/library/python:3.12-slim-bookworm
WORKDIR /app
COPY kyc_onboarding_agent/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
RUN pip install bedrock-agentcore aws-opentelemetry-distro
COPY kyc_onboarding_agent/*.py ./
ENV AWS_DEFAULT_REGION=${AWS_DEFAULT_REGION}
ENV OTEL_PYTHON_DISTRO=aws_distro
ENV OTEL_PYTHON_CONFIGURATOR=aws_configurator
ENV OTEL_EXPORTER_OTLP_PROTOCOL=http/protobuf
ENV OTEL_TRACES_EXPORTER=otlp
ENV OTEL_RESOURCE_ATTRIBUTES=service.name=kyc_onboarding_langgraph_agent
ENV AGENT_OBSERVABILITY_ENABLED=true
EXPOSE 8080
CMD ["opentelemetry-instrument", "python", "agentcore_entrypoint.py"]
