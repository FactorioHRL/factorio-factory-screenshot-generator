import zipfile

from PIL import Image

from fle_factory.artifacts import export, verify_artifact
from fle_factory.core import digest, write_json


def artifact(directory):
    directory.mkdir()
    for name in ("blueprint.txt", "caption.txt", "frames.json"):
        (directory / name).write_text("test")
    with zipfile.ZipFile(directory / "factory.zip", "w") as archive:
        archive.writestr("factory/level.dat", b"test fixture, not an actual Factorio save")
    Image.new("RGB", (2560, 1440)).save(directory / "factory_test.png")
    frames = [{"file": "factory_test.png", "sha256": digest(directory / "factory_test.png")}]
    write_json(directory / "frames.json", frames)
    metadata = {
        "passed": True,
        "manifest_sha256": "env",
        "task": {"task_id": "test"},
        "measurement": {"passed": True},
        "fle_verification": {"success": True},
        "screenshots": frames,
        "files": {p.name: digest(p) for p in directory.iterdir()},
    }
    write_json(directory / "metrics.json", metadata)
    return metadata


def test_resume_requires_complete_hash_matching_evidence(tmp_path):
    path = tmp_path / "test"
    artifact(path)
    assert verify_artifact(path, "env")
    assert not verify_artifact(path, "other-env")
    (path / "blueprint.txt").write_text("changed")
    assert not verify_artifact(path, "env")


def test_simulation_only_and_failed_fle_never_export(tmp_path):
    path = tmp_path / "test"
    data = artifact(path)
    data["passed"] = False
    data["simulation_passed"] = True
    write_json(path / "metrics.json", data)
    assert export(tmp_path, tmp_path / "images", {"test": None}) == []
    data["passed"] = True
    data["fle_verification"]["success"] = False
    write_json(path / "metrics.json", data)
    assert not verify_artifact(path)


def test_corrupt_missing_image_and_path_traversal_rejected(tmp_path):
    path = tmp_path / "test"
    data = artifact(path)
    (path / "factory_test.png").unlink()
    assert not verify_artifact(path)
    data["files"]["../outside"] = "fake"
    write_json(path / "metrics.json", data)
    assert not verify_artifact(path)
