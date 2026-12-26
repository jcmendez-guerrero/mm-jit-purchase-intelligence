"""Validates an answer against a schema of packages/contracts/dto, with its ``$ref`` to the other schemas."""

import json
from pathlib import Path

import jsonschema
from referencing import Registry, Resource

DTO = Path(__file__).resolve().parents[3] / "packages" / "contracts" / "dto"
REGISTRY = Registry().with_resources([(f"mmi/dto/{p.name}", Resource.from_contents(json.loads(p.read_text(encoding="utf-8")))) for p in DTO.glob("*.schema.json")])


def check(name, payload):
    schema = json.loads((DTO / f"{name}.schema.json").read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator(schema, registry=REGISTRY).validate(payload)
