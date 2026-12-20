# Same python:3.12-slim image as in docs/VERSIONS.md
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

# Libraries the sumo binary of the eclipse-sumo wheel links against
RUN apt-get update \
 && apt-get install -y --no-install-recommends libx11-6 libxext6 libxrender1 libgl1 libatomic1 libexpat1 \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY runner.py .

# sumo/, config/ and results/ are mounted by docker-compose.yml
ENV PYTHONUNBUFFERED=1
CMD ["python", "runner.py"]
