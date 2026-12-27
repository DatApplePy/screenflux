import unittest
from dataclasses import replace

from screenflux.backends.demo import DemoBackend
from screenflux.models.comparison import relevant_property, same_value, supports_property
from screenflux.models.mode_selection import has_compatible_mode_id, resolve_mode
from screenflux.models.output_settings import OutputSettings


class TestComparison(unittest.TestCase):
    def test_shared_property_rules(self):
        output = DemoBackend().items[0]
        target = OutputSettings(hdr=True, sdr_gamut=.6, auto_brightness=True, brightness=.4)
        self.assertTrue(relevant_property('sdr_gamut', target))
        self.assertFalse(relevant_property('brightness', target))
        self.assertTrue(supports_property('sdr_gamut', target, output))
        self.assertFalse(supports_property('sdr_gamut', replace(target, hdr=False), output))
        self.assertFalse(supports_property('sdr_gamut', target, replace(output, settings=OutputSettings())))
        self.assertTrue(same_value('scale', 1., 1.00005))
        self.assertFalse(same_value('scale', 1., 1.0002))

    def test_mode_identity_remains_distinct_from_specification(self):
        output = DemoBackend().items[0]
        wanted = output.mode
        regenerated = replace(wanted, id='regenerated')
        self.assertTrue(wanted.same_spec(regenerated))
        self.assertFalse(wanted.same_spec(replace(regenerated, preferred=not wanted.preferred)))
        output.modes = [regenerated]
        self.assertEqual(resolve_mode(wanted, output), regenerated)
        self.assertFalse(has_compatible_mode_id(output.modes, wanted.id, wanted))
        self.assertTrue(has_compatible_mode_id(output.modes, regenerated.id, wanted))
        # An ID recycled for another mode is not evidence that the old mode survives.
        recycled = replace(wanted, refresh_rate=60)
        self.assertFalse(has_compatible_mode_id([recycled], wanted.id, wanted))
