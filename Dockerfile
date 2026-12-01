# The hosted copy: the same single process ./run.sh starts, with the built site and the committed stores.
FROM python:3.13-slim
# git: "Add a paper" clones the paper's code (blobless) to read its history.
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY provenome provenome
COPY web/dist web/dist
COPY store store
COPY evals evals
COPY census/results.json census/results.json
ENV PROVENOME_HOSTED=1 PORT=8080 PYTHONUNBUFFERED=1
CMD exec python -m provenome serve --host 0.0.0.0 --port ${PORT}
