FROM python:3.12-slim-bookworm
WORKDIR /lab
COPY requirements.txt .
COPY experiments/requirements.txt experiments/
RUN pip install --no-cache-dir -r experiments/requirements.txt && useradd -m runner
COPY webapps2023/ webapps2023/
COPY payapp/ payapp/
COPY register/ register/
COPY rest_api/ rest_api/
COPY interface/ interface/
COPY experiments/*.py experiments/
USER runner
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
ENTRYPOINT ["python", "-m", "experiments.run"]
CMD ["--output", "/tmp/run.jsonl"]
