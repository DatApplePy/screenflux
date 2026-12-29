from __future__ import annotations

import logging
import os
import subprocess
from time import monotonic

from ..errors import DisplayError
from ..models import Output, DisplayConfiguration
from ..models.display_state import connected_keys, require_topology
from ..models.mode_selection import resolve_mode
from .kscreen_command import build_command, verify_profile
from .kscreen_parser import merge_outputs, parse_json, parse_outputs


logger = logging.getLogger(__name__)


class KScreenBackend:
    """Merge KScreen's two read APIs and apply a single CLI transaction."""

    def _execute(self, args: list[str]) -> subprocess.CompletedProcess[str]:
        logger.debug('Executing %r', args)
        started = monotonic()
        try:
            result = subprocess.run(args, text=True, capture_output=True, timeout=12, check=False,
                                    env={**os.environ, 'LC_ALL': 'C'}, errors='replace')
        except FileNotFoundError as exc:
            raise DisplayError('kscreen-doctor was not found. Make sure KDE KScreen is installed.') from exc
        except subprocess.TimeoutExpired as exc:
            raise DisplayError('kscreen-doctor did not respond within 12 seconds.') from exc
        except OSError as exc:
            raise DisplayError(f'Could not execute kscreen-doctor: {exc}') from exc
        logger.debug('kscreen-doctor exit=%s; duration=%.3fs; stdout=%d chars; stderr=%d chars',
                     result.returncode, monotonic() - started, len(result.stdout), len(result.stderr))
        return result

    def _run(self, args: list[str]) -> str:
        result = self._execute(args)
        if result.returncode or 'applying config failed' in (result.stdout + result.stderr).lower():
            raise DisplayError(f'kscreen-doctor could not apply the configuration (exit {result.returncode}): '
                               f'{(result.stderr or result.stdout or "no output").strip()}')
        return result.stdout

    def diagnose(self) -> str:
        reports = []
        for option in ('-o', '-j'):
            result = self._execute(['kscreen-doctor', option])
            reports.append(f'{option} Exit: {result.returncode}\nSTDOUT ({len(result.stdout)} chars):\n{result.stdout[:1800]!r}\nSTDERR ({len(result.stderr)} chars):\n{result.stderr[:1800]!r}')
        return '\n'.join(reports)

    def _query(self, option, parser):
        result = self._execute(['kscreen-doctor', option])
        if result.returncode:
            raise DisplayError(f'kscreen-doctor {option} exited {result.returncode}: {(result.stderr or result.stdout).strip() or "no output"}')
        errors = []
        for body in (result.stdout, result.stderr, result.stdout + '\n' + result.stderr):
            try:
                return parser(body)
            except DisplayError as exc:
                errors.append(str(exc))
        raise DisplayError(f'Could not parse kscreen-doctor {option}: {errors[0]}. Run ./run --diagnose.')

    def outputs(self) -> list[Output]:
        for attempt in range(2):
            text = self._query('-o', parse_outputs)
            structured = self._query('-j', parse_json)
            try:
                return merge_outputs(text, structured)
            except DisplayError as exc:
                logger.debug('KScreen snapshots inconsistent (attempt %d/2): %s', attempt + 1, exc)
                if attempt:
                    raise
        raise AssertionError('unreachable')

    def apply(self, profile: DisplayConfiguration, *, expected_connected: set[str] | None = None) -> None:
        current = self.outputs()
        require_topology(current, expected_connected)
        command = build_command(profile, current)
        by_key = {o.key: o for o in current if o.connected}
        modes = {s.key: resolve_mode(s.mode, by_key[s.key]) for s in profile.settings if s.enabled}
        if len(command) > 1:
            self._run(command)
        verify_profile(profile, self.outputs(), modes, expected_connected=connected_keys(current))
        logger.debug('KScreen readback verified for profile %r', profile.name)
