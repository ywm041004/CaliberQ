"""Regenerate ``types.py`` from the LinkML source.

Run this command from the repository root:

    python -m onto_query.ontology.generate
"""

from argparse import ArgumentParser
from pathlib import Path

from linkml.generators.pydanticgen import PydanticGenerator

SCHEMA_PATH = Path("src/onto_query/ontology/area_metric.linkml.yaml")
TEMPLATE_DIR = Path("src/onto_query/ontology/templates")
DEFAULT_OUTPUT = Path("src/onto_query/ontology/types.py")


def generate_area_metric_types(output: Path = DEFAULT_OUTPUT) -> None:
    generator = PydanticGenerator(
        str(SCHEMA_PATH),
        template_dir=str(TEMPLATE_DIR),
        metadata_mode=None,
    )
    output.write_text(generator.serialize(), encoding="utf-8", newline="\n")


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    generate_area_metric_types(args.output)


if __name__ == "__main__":
    main()
