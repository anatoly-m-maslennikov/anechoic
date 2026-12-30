"""Build and admit the independent publication program without a release."""

import json
import os
import shutil
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

import pytest

from ENGINE_STUDIO_C200.ENGINE_RUNTIME_C201.linux_canon.prepare_container_canon__shared import (
    verify_staged_projection_artifacts,
)
from ENGINE_STUDIO_C200.PROCESSORS_C204.ATOM_AND_RELATION_PROJECTION_C217._generated_layout import (
    admit_packaged_raw_publication,
)
from ENGINE_STUDIO_C200.PROCESSORS_C204.ATOM_AND_RELATION_PROJECTION_C217._raw_publication import (
    Request,
    _bind,
)
from ENGINE_STUDIO_C200.PROCESSORS_C204.PROJECT_MODEL_C213.build_projection_layout import (
    build_projection_artifacts,
    write_projection_artifacts,
)
from ENGINE_STUDIO_C200.PROCESSORS_C204.PROJECT_MODEL_C213.lean_engine.model_build_receipt__shared import (
    RECEIPT,
)
from ENGINE_STUDIO_C200.PROCESSORS_C204.PROJECT_MODEL_C213.projection_artifacts.projection_layout__shared import (
    RAW_PROGRAM_FILENAME,
)


@pytest.mark.skipif(
    not os.environ.get("C217_TEST_IMAGE"),
    reason="requires checked host C213 package",
)
def test_raw_publication_package_honors_inventory_and_layout_pair(tmp_path):
    host = Path(os.environ["C217_TEST_IMAGE"]).resolve(strict=True)
    repo = Path(__file__).resolve().parents[4]
    package = tmp_path / "model-package"
    model = tmp_path / "model.json"
    shutil.copytree(host / "model-package", package)
    shutil.copy2(host / "model.json", model)
    artifacts = build_projection_artifacts(
        repo,
        host / "lean/bin/lean",
        model,
        package,
        host / "formal-package",
        host / "rule-package",
        effective=False,
    )
    write_projection_artifacts(tmp_path, *artifacts)
    layout = tmp_path / "projection-layout.json"
    raw = tmp_path / RAW_PROGRAM_FILENAME

    def seal():
        files = (
            layout,
            raw,
            tmp_path / "projection-program.json",
            package / RECEIPT,
        )
        lines = [
            f"{sha256(p.read_bytes()).hexdigest()}  {p.relative_to(tmp_path)}"
            for p in files
        ]
        (tmp_path / "SHA256SUMS").write_text("\n".join(lines) + "\n")
        return lines

    lines = seal()
    image = SimpleNamespace(model=model, package=package)
    assert verify_staged_projection_artifacts(tmp_path, lines)
    checked = admit_packaged_raw_publication(image)
    assert checked.model_digest == sha256(model.read_bytes()).hexdigest()
    issued = Request(
        "p",
        "db",
        "runtime",
        "instance",
        checked.artifact_digest,
        "publish",
        1,
        None,
        "stage",
        "g1",
        "/control/root.md",
    )
    bound = _bind(
        checked.payload, checked.payload_digest, issued.bindings("writer")
    )
    assert bound[0][1][:3] == ["p", "db", checked.artifact_digest]
    assert bound[-1][1][-2:] == [1, None]
    assert all("INSERT INTO anechoic_loader" not in sql for sql, _ in bound)

    tampered = json.loads(raw.read_bytes())
    tampered["layout_sha256"] = "0" * 64
    raw.write_text(json.dumps(tampered))
    with pytest.raises(ValueError, match="admitted artifact digest"):
        admit_packaged_raw_publication(image)
    with pytest.raises(
        ValueError, match="does not bind raw-publication-program.json"
    ):
        verify_staged_projection_artifacts(tmp_path, lines)
    lines = seal()
    with pytest.raises(
        ValueError, match="does not match the admitted layout and Model"
    ):
        admit_packaged_raw_publication(image)
    with pytest.raises(
        ValueError, match="does not match the admitted layout and Model"
    ):
        verify_staged_projection_artifacts(tmp_path, lines)
