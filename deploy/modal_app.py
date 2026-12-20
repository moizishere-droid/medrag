"""Modal entry point: same-origin app; separate persistent cloud databases."""
import subprocess
import sys
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import modal

ROOT = Path(__file__).resolve().parents[1]
# Build-time profile; leaving both variables unset preserves the deployed
# 1-vCPU / 2-thread configuration. Increasing CPU can increase Modal charges.
MODAL_CPU = int(os.environ.get("MEDRAG_MODAL_CPU", "1"))
MODAL_RERANK_THREADS = int(os.environ.get("MEDRAG_MODAL_RERANK_THREADS", "2"))
if MODAL_CPU not in {1, 2, 4} or MODAL_RERANK_THREADS not in {1, 2, 4}:
    raise ValueError("Latency benchmark CPU and reranking threads must be 1, 2, or 4.")
app = modal.App("medrag-portfolio")
secret = modal.Secret.from_name("medrag-demo")
cache = modal.Volume.from_name("medrag-model-cache", create_if_missing=True)
who_images = ROOT / "data/images/who"
archive_dir = TemporaryDirectory(prefix="medrag-modal-")
who_archive = Path(archive_dir.name) / "who-images.zip"

# Upload the figures as one blob instead of one concurrent request per file.
with ZipFile(who_archive, "w") as archive:
    for figure in sorted(who_images.rglob("*")):
        if figure.is_file() and not any(part.startswith(".") for part in figure.relative_to(who_images).parts):
            archive.write(figure, figure.relative_to(who_images).as_posix())

image = (
    modal.Image.debian_slim(python_version="3.11")
    .apt_install("build-essential", "caddy")
    .run_commands("pip install torch==2.14.1+cpu --index-url https://download.pytorch.org/whl/cpu")
    .pip_install_from_requirements(str(ROOT / "backend/requirements-runtime.txt"))
    .add_local_file(ROOT / "frontend/requirements.txt", "/app/frontend/requirements.txt", copy=True)
    .add_local_file(ROOT / "deploy/install_modal_runtime.py", "/app/deploy/install_modal_runtime.py", copy=True)
    .run_commands("python /app/deploy/install_modal_runtime.py")
    # Aura validates against certifi in Modal, where the system CA bundle fails.
    .run_commands("ln -s \"$(python -m certifi)\" /usr/local/share/medrag-ca.pem")
    .env({"PYTHONPATH": "/app/backend:/app/backend/src:/app/deploy", "HF_HOME": "/cache/huggingface",
          "SSL_CERT_FILE": "/usr/local/share/medrag-ca.pem",
          "FASTEMBED_CACHE_PATH": "/cache/fastembed", "RERANK_BACKEND": "onnx", "RERANK_THREADS": str(MODAL_RERANK_THREADS),
          "RETRIEVAL_WARMUP": "true", "PYTHONUNBUFFERED": "1"})
    .add_local_dir(ROOT / "backend", "/app/backend", copy=True, ignore=["postgres_data", "postgres_data/**", "**/__pycache__/**", "**/*.pyc", "**/*.env", "**/.env*"])
    .add_local_dir(ROOT / "frontend", "/app/frontend", copy=True, ignore=["**/__pycache__/**", "**/*.pyc"])
    .add_local_file(ROOT / ".streamlit/config.toml", "/app/.streamlit/config.toml", copy=True)
    .add_local_file(ROOT / "pyproject.toml", "/app/pyproject.toml", copy=True)
    .add_local_file(who_archive, "/tmp/who-images.zip", copy=True)
    .run_commands("python -m zipfile -e /tmp/who-images.zip /app/data/images/who && rm /tmp/who-images.zip")
    .add_local_dir(ROOT / "data/tables/who", "/app/data/tables/who", copy=True)
    .add_local_dir(ROOT / "data/raw/who", "/app/data/raw/who", copy=True, ignore=["*.pdf"])
)
for filename in ("modal_config.py", "modal_server.py", "Caddyfile.modal", "check_readiness.py", "startup.html"):
    image = image.add_local_file(ROOT / "deploy" / filename, "/app/deploy/" + filename, copy=True)
image = image.workdir("/app").run_commands("caddy validate --config deploy/Caddyfile.modal", "pip install --no-deps .", "pip check", "ln -s /cache/exports /app/.medrag_cache")


@app.function(image=image, secrets=[secret], volumes={"/cache": cache}, cpu=MODAL_CPU, memory=4096,
              min_containers=0, max_containers=1, scaledown_window=60, timeout=600)
@modal.concurrent(max_inputs=20)
@modal.web_server(8080, startup_timeout=300, label="medrag")
def web():
    subprocess.Popen([sys.executable, "deploy/modal_server.py"])
