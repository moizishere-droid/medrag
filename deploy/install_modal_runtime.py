"""Add the UI to the pinned backend environment and verify their coexistence."""

import subprocess
import sys
import re
from importlib import metadata
from pathlib import Path
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]
# Streamlit 1.64 requires websockets >=12,<17; the backend's unpinned
# transport extra may resolve to >=17. Let pip select the shared version.
SHARED_TRANSPORT_PACKAGES = frozenset({"websockets"})


def installed_versions():
    """Create version-only constraints, not direct URLs or extras."""
    versions = {}
    for distribution in metadata.distributions():
        name = re.sub(r"[-_.]+", "-", distribution.metadata["Name"]).lower()
        version = distribution.version
        if name in versions and versions[name] != version:
            raise RuntimeError(f"Multiple installed versions of {name}")
        versions[name] = version
    return versions


def install_dependencies():
    # The backend came from requirements-runtime.txt and already contains the
    # large NLP models. Preserve installed versions (including transitives),
    # except explicitly reviewed shared transport dependencies.
    subprocess.run([sys.executable, "-m", "pip", "check"], check=True)
    backend = installed_versions()
    if backend.get("numpy") != "1.26.4":
        raise RuntimeError("The backend must have NumPy 1.26.4 before UI installation")
    with TemporaryDirectory(prefix="medrag-runtime-") as directory:
        constraints = Path(directory) / "backend-constraints.txt"
        constraints.write_text("".join(f"{name}=={version}\n" for name, version in sorted(backend.items())
                                       if name not in SHARED_TRANSPORT_PACKAGES), encoding="utf-8")
        subprocess.run(
            [sys.executable, "-m", "pip", "install", "--no-cache-dir",
             "-r", str(ROOT / "frontend/requirements.txt"), "-c", str(constraints)],
            check=True,
        )
    subprocess.run([sys.executable, "-m", "pip", "check"], check=True)
    combined = installed_versions()
    changed = [name for name, version in backend.items()
               if name not in SHARED_TRANSPORT_PACKAGES and combined.get(name) != version]
    if changed:
        raise RuntimeError(f"Frontend installation changed backend packages: {', '.join(sorted(changed))}")


def verify_dependencies():
    # Check compiled dependencies as well as their declared requirements.
    # This smoke test needs no models, databases, credentials, or API calls.
    import numpy
    import certifi
    import scipy.linalg
    import spacy
    import thinc.api
    import streamlit
    import onnxruntime
    import torch
    import websockets

    if numpy.__version__ != "1.26.4":
        raise RuntimeError(f"Expected pinned NumPy 1.26.4, found {numpy.__version__}")
    if not Path(certifi.where()).is_file():
        raise RuntimeError("Missing CA certificate bundle")
    if spacy.blank("en")("MedRAG")[0].text != "MedRAG":
        raise RuntimeError("spaCy tokenization smoke test failed")
    if not numpy.isclose(scipy.linalg.det(numpy.eye(2)), 1.0):
        raise RuntimeError("SciPy numerical smoke test failed")
    if torch.from_numpy(numpy.ones(1, dtype=numpy.float32)).item() != 1.0:
        raise RuntimeError("PyTorch/NumPy interoperability smoke test failed")
    print(f"Shared runtime verified: NumPy {numpy.__version__}, spaCy {spacy.__version__}, "
          f"Streamlit {streamlit.__version__}, ONNX Runtime {onnxruntime.__version__}, "
          f"websockets {websockets.__version__}")


def main():
    install_dependencies()
    verify_dependencies()


if __name__ == "__main__":
    main()
