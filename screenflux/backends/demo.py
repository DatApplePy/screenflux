from __future__ import annotations

from dataclasses import fields, replace

from ..models import DisplayMode, Output, OutputCapabilities, OutputSettings, DisplayConfiguration
from ..services.preview_geometry import logical_size
from ..models.display_state import DisplayAction, activation_plan, require_topology
from ..models.mode_selection import resolve_mode
from .kscreen_command import build_command


class DemoBackend:
    def __init__(self):
        main = DisplayMode('70', 2560, 1440, 165.0800018)
        side = DisplayMode('28', 1920, 1080, 143.8549957)
        tv = DisplayMode('2', 1920, 1080, 60)
        def output(name, key, enabled, priority, mode, position, rotation, runtime_id, properties):
            modes = [mode, DisplayMode(f'{runtime_id}a', 1920, 1080, 60, True)]
            return Output(name, key, enabled, True, priority, mode, modes, position,
                          logical_size(mode, 1, rotation), 1, rotation, runtime_id=runtime_id,
                          settings=properties, capabilities=OutputCapabilities(
                              tuple(f.name for f in fields(properties) if getattr(properties, f.name) is not None), (8, 16)),
                          custom_modes='None', follow_preferred_mode=False)
        common = OutputSettings(overscan=0, rgb_range='automatic', color_profile_source='sRGB',
                                color_power_preference='preferEfficiency', dimming=1, max_bpc=0)
        self.items = [
            output('DP-1', 'demo-main', True, 1, main, (0, 318), 1, 3,
                   replace(common, brightness=.65, vrr_policy='automatic', hdr=False, wcg=False, ddc_ci_allowed=True, sdr_brightness=426)),
            output('DP-2', 'demo-side', True, 2, side, (2560, 0), 8, 2,
                   replace(common, brightness=.8, vrr_policy='never', ddc_ci_allowed=True)),
            output('HDMI-A-1', 'demo-tv', False, 2, tv, (3640, 318), 1, 1,
                   replace(common, brightness=1, hdr=False, wcg=False, sdr_brightness=200)),
        ]

    def outputs(self) -> list[Output]:
        return self.items

    def apply(self, profile: DisplayConfiguration, *, expected_connected: set[str] | None = None) -> None:
        require_topology(self.items, expected_connected)
        build_command(profile, self.items)
        actions = activation_plan(profile, self.items)
        ids = {o.key: o.runtime_id for o in self.items}
        by_key = {s.key: s for s in profile.settings}
        for output in self.items:
            if not output.connected:
                continue
            if actions[output.key] == DisplayAction.DISABLE:
                output.enabled = False
                output.mirror = 0
            setting = by_key.get(output.key)
            if setting is None or not setting.enabled:
                continue
            output.enabled = True
            output.position, output.priority = setting.position, setting.priority
            output.mode = resolve_mode(setting.mode, output)
            output.scale, output.rotation = setting.scale, setting.rotation
            output.size = logical_size(output.mode, setting.scale, setting.rotation) or output.size
            output.mirror = ids.get(setting.mirror_key, 0)
            output.settings = replace(output.settings, **{f.name: getattr(setting.properties, f.name)
                for f in fields(OutputSettings) if getattr(setting.properties, f.name) is not None})
