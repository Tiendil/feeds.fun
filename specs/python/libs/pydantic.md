# Pydantic conventions

## Goal of the document

This document describes conventions for defining and using Pydantic models.

## Scope

This specification applies to Python code that uses Pydantic v2 for data modeling and to tests of that code.

## Validators

Pydantic validators MUST NOT themselves read the filesystem.

Fields SHOULD use their model's validation settings, including inherited defaults, unless the field contract requires an override.

Models that permit mutation SHOULD validate field assignments.

## Validation errors

When code constructs a Pydantic model from values it owns, it SHOULD assume those values are valid for the model.
A `pydantic.ValidationError` during that construction SHOULD propagate as an unexpected failure.

When a boundary uses Pydantic to validate external input, it MAY catch `pydantic.ValidationError` to apply the recovery or error translation defined by its contract.

## Serialization

Boundary code that needs a model dump or JSON SHOULD use Pydantic serialization methods explicitly.

## Testing

Tests of field annotations MUST validate them in a model with the same effective validation settings as their production model.
Tests MAY isolate the field in a local subclass of the production base model that applies those settings.
Tests MAY use `pydantic.TypeAdapter` for a supported standalone validation interface.

Tests that exercise Pydantic validation directly MAY assert `pydantic.ValidationError`.
