"""Regenerate ``types.py`` from the LinkML source.

Run this command from the repository root:

    python -m onto_query.ontology.generate
"""

from argparse import ArgumentParser
from importlib.resources import as_file, files
from pathlib import Path

from linkml.generators.pydanticgen import PydanticGenerator
from linkml.generators.pydanticgen.template import Import, ObjectImport

DEFAULT_OUTPUT = Path("src/onto_query/ontology/types.py")


def generate_area_metric_types(output: Path = DEFAULT_OUTPUT) -> None:
    schema = files("onto_query.ontology").joinpath("area_metric.linkml.yaml")
    templates = files("onto_query.ontology").joinpath("templates")
    with as_file(schema) as schema_path, as_file(templates) as template_dir:
        generator = PydanticGenerator(
            str(schema_path),
            template_dir=str(template_dir),
            metadata_mode=None,
            imports=[
                Import(
                    module="pydantic",
                    objects=[ObjectImport(name="model_validator")],
                )
            ],
        )
        serialized = generator.serialize()
    output.write_text(serialized, encoding="utf-8", newline="\n")


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    generate_area_metric_types(args.output)


if __name__ == "__main__":
    main()
