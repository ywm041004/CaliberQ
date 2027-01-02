from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[2]


def _run(
    command: list[str],
    cwd: Path,
    timeout: int = 300,
    extra_pythonpath: tuple[Path, ...] = (),
) -> str:
    env = os.environ.copy()
    env["PYTHONNOUSERSITE"] = "1"
    env["PYTHONUTF8"] = "1"
    tool_temp = ROOT / ".tools" / "tmp"
    tool_temp.mkdir(parents=True, exist_ok=True)
    env["TEMP"] = str(tool_temp)
    env["TMP"] = str(tool_temp)
    env["PYTHONPATH"] = os.pathsep.join(
        (
            *(str(path) for path in extra_pythonpath),
            str(ROOT / ".tools"),
            str(ROOT / ".tools" / "python-packages"),
            str(ROOT / "src"),
        )
    )
    result = subprocess.run(
        command,
        cwd=cwd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )
    if result.returncode:
        raise AssertionError(
            f"command exited {result.returncode}: {command!r}\n{result.stdout[-4000:]}"
        )
    return result.stdout


def test_built_wheel_installs_dependencies_and_packaged_resources(
    tmp_path: Path,
) -> None:
    wheelhouse = tmp_path / "wheelhouse"
    build_backend = tmp_path / "build-backend"
    site = tmp_path / "site"
    generated = tmp_path / "generated-types.py"
    _run(
        [
            sys.executable,
            "-m",
            "pip",
            "--isolated",
            "install",
            "--no-deps",
            "--disable-pip-version-check",
            "--cache-dir",
            str(ROOT / ".tools" / "pip-cache"),
            "--index-url",
            "https://pypi.org/simple",
            "--target",
            str(build_backend),
            "setuptools>=68",
            "wheel",
        ],
        cwd=tmp_path,
    )
    _run(
        [
            sys.executable,
            "-c",
            (
                "from setuptools.build_meta import build_wheel; "
                f"print(build_wheel({str(wheelhouse)!r}))"
            ),
        ],
        cwd=ROOT,
        extra_pythonpath=(build_backend,),
    )
    wheels = list(wheelhouse.glob("onto_query-*.whl"))
    assert len(wheels) == 1

    _run(
        [
            sys.executable,
            "-m",
            "pip",
            "--isolated",
            "install",
            "--no-build-isolation",
            "--disable-pip-version-check",
            "--cache-dir",
            str(ROOT / ".tools" / "pip-cache"),
            "--index-url",
            "https://pypi.org/simple",
            "--target",
            str(site),
            str(wheels[0]),
        ],
        cwd=tmp_path,
        extra_pythonpath=(build_backend,),
    )

    smoke = (
        "from importlib.resources import files\n"
        "from pathlib import Path\n"
        "import sys\n"
        "sys.path.insert(0, sys.argv[1])\n"
        "import linkml, psycopg, pydantic, sqlglot, yaml\n"
        "from onto_query.answer.coverage import answer_coverage_comparison\n"
        "from onto_query.ontology.generate import generate_area_metric_types\n"
        "from onto_query.spatial.resources import schema_sql\n"
        "from onto_query.sqlguard.gateway import assert_read_only_select\n"
        "schema = schema_sql()\n"
        "linkml = files('onto_query.ontology').joinpath('area_metric.linkml.yaml').read_text(encoding='utf-8')\n"
        "template = files('onto_query.ontology.templates').joinpath('attribute.py.jinja').read_text(encoding='utf-8')\n"
        "class_template = files('onto_query.ontology.templates').joinpath('class.py.jinja').read_text(encoding='utf-8')\n"
        "assert 'CREATE TABLE coverage_attribution_evidence' in schema\n"
        "assert 'spec_fingerprint' in schema\n"
        "assert 'DateRange:' in linkml\n"
        "assert 'required_quality' in template\n"
        "assert 'validate_chronology' in class_template\n"
        "assert_read_only_select('SELECT ST_AsEWKT(ST_GeomFromText(\\'POINT(120 30)\\', 4490)) LIMIT 1')\n"
        "generate_area_metric_types(Path(sys.argv[2]))\n"
        "assert Path(sys.argv[2]).is_file()\n"
        "print('WHEEL_SMOKE_OK')\n"
    )
    output = _run(
        [sys.executable, "-I", "-c", smoke, str(site), str(generated)],
        cwd=tmp_path,
    )

    assert "WHEEL_SMOKE_OK" in output
    assert generated.read_text(encoding="utf-8") == (
        ROOT / "src/onto_query/ontology/types.py"
    ).read_text(encoding="utf-8")
