# Ajan işi konteyneri. Tek bir adımı yürütür ve biter (OpenShift'te bir Job).
FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir claude-agent-sdk pytest
# OpenShift rastgele bir kullanıcı kimliğiyle çalıştırır; ev ve çalışma klasörleri herkese yazılabilir olmalı.
RUN useradd -m -u 1001 ajan && mkdir -p /is && chmod 0777 /is /home/ajan
ENV HOME=/home/ajan
USER 1001
WORKDIR /is
COPY entry.py /opt/rota/entry.py
ENTRYPOINT ["python", "/opt/rota/entry.py"]
