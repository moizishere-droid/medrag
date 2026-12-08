"""One-off corpus provisioning for the hosted demo."""
import os
import subprocess
import sys

import modal

from deploy.modal_app import ROOT, cache, image, secret

app = modal.App("medrag-provision")
provision_image = image.add_local_dir(ROOT / "data/processed", "/app/data/processed", copy=False)


@app.function(image=provision_image, secrets=[secret], volumes={"/cache": cache}, cpu=1, memory=4096,
              min_containers=0, max_containers=1, timeout=1800)
def provision():
    """Upsert curated data into the configured cloud databases."""
    from modal_config import validate_modal_environment

    validate_modal_environment(os.environ)
    for script in ("run_qdrant_ingestion.py", "run_graph_ingestion.py"):
        subprocess.run([sys.executable, "backend/scripts/" + script], check=True)
    subprocess.run([sys.executable, "deploy/check_readiness.py"], check=True,
                   env={**os.environ, "AUTH_REQUIRED": "true", "AUTH_COOKIE_SECURE": "true"})
    cache.commit()
