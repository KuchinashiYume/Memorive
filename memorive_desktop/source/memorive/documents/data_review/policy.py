"""What the data review checks by itself, and how much. Five kinds of automatic rule can each be turned off, and
one paper may get fewer automatic checks than the fixed total; the other limits stay fixed. The settings keep the
user's choice (settings.workflow.numeric_review, desktop/settings/contracts.py); a new task freezes it with its
rule and format versions in workflow_config.numeric_review_policy; the engine reads that (engine.analyze policy).
Rules bound by hand for one paper, in the inbox, are not set here: they are checked whatever this says.
"""
from __future__ import annotations

from typing import Any, Mapping

# The automatic rules by where they come from, in the order the engine finds them in a paper's text:
AUTO_SOURCES = (
    'printed_arithmetic',  # a printed sum, difference, product or quotient (2 + 3 = 5)
    'table_percentage',    # a table of unweighted count, denominator and percent, or of n/N (%) cells
    'p_domain',            # an explicitly marked p-value, in the text or a p-value column
    'spread_domain',       # an SD, SE or SEM column: never negative
    'explicit_sd_se',      # a written SE = SD/√n with its values in the same paragraph
)
# Fixed: the size of a paper's text, the numbers read from it, the checks of one paper (automatic and bound by
# hand together) and the time one computation may take (checked at each step, not a hard stop).
MAX_BYTES = 4_000_000
MAX_RECORDS = 20_000
MAX_RULES = 200
TIME_BUDGET_SECONDS = 20
POLICY_VERSION = 1
DEFAULT_CHOICE = {'auto_sources': list(AUTO_SOURCES), 'max_auto_checks': MAX_RULES}


def checked_choice(value: Any) -> dict[str, Any]:
    """The user's choice as saved, imported or frozen: known sources, each once, in catalog order (none is
    allowed), and an automatic limit from 1 to MAX_RULES."""
    if not isinstance(value, Mapping) or set(value) != {'auto_sources', 'max_auto_checks'}:
        raise ValueError('NUMERIC_REVIEW_SETTINGS_INVALID')
    sources, limit = value['auto_sources'], value['max_auto_checks']
    if (not isinstance(sources, (list, tuple)) or any(source not in AUTO_SOURCES for source in sources)
            or len(set(sources)) != len(sources)):
        raise ValueError('NUMERIC_REVIEW_SOURCES_INVALID')
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_RULES:
        raise ValueError('NUMERIC_REVIEW_LIMIT_INVALID')
    return {'auto_sources': [source for source in AUTO_SOURCES if source in sources], 'max_auto_checks': limit}


def frozen(choice: Mapping[str, Any]) -> dict[str, Any]:
    """The policy a new task keeps (workflow_config.numeric_review_policy), with the rule and format versions it
    is computed with."""
    from memorive.documents.data_review.engine import RULE_VERSION
    from memorive.documents.data_review.formats import FORMAT_VERSION
    return {'version': POLICY_VERSION, 'rule_version': RULE_VERSION, 'format_version': FORMAT_VERSION,
            **checked_choice(choice)}


def policy_of(workflow_config: Mapping[str, Any] | None) -> dict[str, Any]:
    """The policy of a task, read when its data review is computed. COMPATIBILITY (兼容): a task frozen before
    there was a policy checks every automatic source up to the total, as it did then; its frozen config is read,
    never written back. A policy of another version, or of other rule or format versions, is refused: this
    program would compute it differently."""
    value = (workflow_config or {}).get('numeric_review_policy')
    if value is None:
        return frozen(DEFAULT_CHOICE)
    current = frozen(DEFAULT_CHOICE)
    if (not isinstance(value, Mapping) or value.get('version') != POLICY_VERSION
            or value.get('rule_version') != current['rule_version'] or value.get('format_version') != current['format_version']):
        raise ValueError('NUMERIC_REVIEW_POLICY_UNSUPPORTED')
    choice = {key: value.get(key) for key in ('auto_sources', 'max_auto_checks')}
    if set(value) != {'version', 'rule_version', 'format_version', *choice}:
        raise ValueError('NUMERIC_REVIEW_POLICY_UNSUPPORTED')
    return {**current, **checked_choice(choice)}
