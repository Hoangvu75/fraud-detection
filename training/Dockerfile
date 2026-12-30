FROM python:3.12-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir \
    lightgbm==4.7.0 \
    pandas==3.1.2 \
    pyarrow==27.0.0 \
    fastapi==0.170.4 \
    uvicorn==0.58.0

COPY train serve learn.py /usr/local/bin/
RUN chmod +x /usr/local/bin/train /usr/local/bin/serve

# SageMaker writes /opt/ml as root, so this image cannot switch to a non-root user.
