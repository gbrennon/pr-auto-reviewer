"""Shared helpers, fixtures, and imports for the split test modules."""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from unittest.mock import patch

from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.services.review_finding_factory import ReviewFindingFactory
from pr_auto_reviewer.domain.value_objects.code_review import CodeReview
from pr_auto_reviewer.domain.value_objects.issue_category import IssueCategory
from pr_auto_reviewer.domain.value_objects.item_severity import ItemSeverity
from pr_auto_reviewer.domain.value_objects.review_verdict import ReviewVerdict
from pr_auto_reviewer.infrastructure.llm.review_response_parser import (
    ReviewResponseParser,
)
from tests.fakes.fake_logger import FakeLogger

__all__ = ['CodeReview', 'FakeLogger', 'IssueCategory', 'ItemSeverity', 'Path', 'ReviewFinding', 'ReviewFindingFactory', 'ReviewResponseParser', 'ReviewVerdict', 'annotations', 'os', 'patch', 'shutil']
