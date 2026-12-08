# Rota arayüzü ve işçisi için tek imaj. Komut, dağıtımda belirlenir.
FROM python:3.13-slim
WORKDIR /uygulama
COPY pyproject.toml README.md ./
COPY rota ./rota
RUN pip install --no-cache-dir .
RUN chgrp -R 0 /uygulama && chmod -R g=u /uygulama
USER 1001
EXPOSE 8080
CMD ["uvicorn", "rota.web.app:app", "--host", "0.0.0.0", "--port", "8080"]
