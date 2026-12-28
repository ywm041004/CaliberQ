import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GENERATED_TYPES = ROOT / "src" / "onto_query" / "ontology" / "types.py"


def test_area_metric_types_regenerate_exactly(tmp_path: Path) -> None:
    output = tmp_path / "types.py"
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join(
        filter(None, (str(ROOT / "src"), env.get("PYTHONPATH")))
    )

    subprocess.run(
        [
            sys.executable,
            "-m",
            "onto_query.ontology.generate",
            "--output",
            str(output),
        ],
        cwd=ROOT,
        env=env,
        check=True,
        timeout=60,
    )

    regenerated = output.read_text(encoding="utf-8")
    assert "required_quality: set[str]" in regenerated
    assert "product_levels: set[str]" in regenerated
    assert "'source_file':" not in regenerated
    assert regenerated == GENERATED_TYPES.read_text(encoding="utf-8")
