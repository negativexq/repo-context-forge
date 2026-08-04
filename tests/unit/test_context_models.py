import pytest
from pydantic import ValidationError

from repo_context_forge.models.context import ContextClaim, SourceReference


def test_source_reference_requires_safe_repository_relative_path() -> None:
    with pytest.raises(ValidationError):
        SourceReference(relative_path="/tmp/secret", reference_type="file")
    with pytest.raises(ValidationError):
        SourceReference(relative_path="../secret", reference_type="file")
    with pytest.raises(ValidationError):
        SourceReference(relative_path=r"C:\secret.txt", reference_type="file")


def test_source_reference_validates_line_range() -> None:
    with pytest.raises(ValidationError):
        SourceReference(
            relative_path="src/app.py",
            start_line=10,
            end_line=9,
            reference_type="symbol",
        )


def test_high_confidence_fact_requires_source() -> None:
    with pytest.raises(ValidationError):
        ContextClaim(text="A fact", confidence="high", is_inference=False)

    claim = ContextClaim(
        text="A sourced fact",
        confidence="high",
        is_inference=False,
        sources=[SourceReference(relative_path="README.md", reference_type="file")],
    )
    assert claim.sources[0].relative_path == "README.md"
