import json
from dataclasses import replace
from pathlib import Path

import pytest

import runner.runner as module
from runner.cancellation import CancellationReason, CancellationToken
from runner.config import ConfigLoader
from runner.manifest import _redact
