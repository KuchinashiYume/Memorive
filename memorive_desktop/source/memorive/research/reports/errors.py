"""The errors of research reports.

Raised by the modules of this package; cli.py turns them into its error output.
"""


class ResearchReportsError(Exception):
    """Base class for controlled RESEARCH_REPORTS failures."""


class ManifestIntegrityError(ResearchReportsError):
    """The frozen source manifest or one of its members is not intact."""


class SourceRecordError(ResearchReportsError):
    """A source record cannot be converted without guessing."""

    def __init__(self, error_code: str, message: str, *, field_names=()):
        super().__init__(message)
        self.error_code = error_code
        self.field_names = tuple(sorted(set(field_names)))


class OutputBoundaryError(ResearchReportsError):
    """The requested output path overlaps a protected or non-empty root."""


class WindowContractError(ResearchReportsError):
    """A requested report window does not satisfy the frozen calendar policy."""
