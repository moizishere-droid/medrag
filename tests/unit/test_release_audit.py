"""The offline inventory must never inspect secrets or virtual environments."""
import importlib.util
from pathlib import Path


def load_audit():
    path = Path(__file__).resolve().parents[2] / "backend/scripts/audit_project.py"
    spec = importlib.util.spec_from_file_location("project_audit", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_inventory_prunes_environments_and_its_own_output(tmp_path):
    audit = load_audit()
    for folder in (".modal-venv", ".audit-venv", ".cache", ".medrag_cache", "custom-environment", "docs/audit"):
        directory = tmp_path / folder
        directory.mkdir(parents=True)
        (directory / "private.txt").write_text("must not be inspected")
    (tmp_path / "custom-environment/pyvenv.cfg").touch()
    (tmp_path / "README.md").write_text("project")
    assert [p.relative_to(tmp_path).as_posix() for p in audit.project_files(tmp_path)] == ["README.md"]


def test_all_local_credential_formats_are_excluded_before_hashing():
    audit = load_audit()
    for name in (".env", "deploy/modal.env", "deploy/local.env", ".env.production",
                 "Neo4j-abc-Created-2026-10-08.txt"):
        assert audit.is_credential_file(Path(name))
    for name in (".env.example", "deploy/modal.env.example", "README.md"):
        assert not audit.is_credential_file(Path(name))


def test_evaluation_default_tracks_the_application_model():
    import inspect
    from medrag.evaluation.evaluation import run_pipeline_on_test_set
    from medrag.generation.generation import DEFAULT_GENERATION_MODEL
    assert inspect.signature(run_pipeline_on_test_set).parameters["generation_model"].default == DEFAULT_GENERATION_MODEL
