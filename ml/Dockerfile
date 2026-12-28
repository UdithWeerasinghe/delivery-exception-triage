# Two images from one file. Adapted from the workshop Dockerfile (see docs/ATTRIBUTION.md).
FROM python:3.13.14-slim AS base
WORKDIR /opt/program
COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1

# Used by the Training step and, with another entry point, by the Evaluation step.
FROM base AS training
COPY ml/dataset.py ml/train.py ml/evaluate.py ./
ENV TRAIN_DATA_PATH=/opt/ml/input/data/train MODEL_DIR=/opt/ml/model
ENTRYPOINT ["python", "train.py"]

# Contains only the serving code.
FROM base AS serving
COPY ml/serve.py .
EXPOSE 8080
ENTRYPOINT ["python", "serve.py"]
CMD ["serve"]
