import os
import unittest

import jinja2

TEMPLATES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'templates')


def render(torrent):
  env = jinja2.Environment(loader=jinja2.FileSystemLoader(TEMPLATES), autoescape=True)
  template = env.from_string(
    '{% from "shared/_snatch_button.html" import snatch_button %}{{ snatch_button(torrent) }}')
  return template.render(torrent=torrent)


class ButtonTest(unittest.TestCase):
  def test_seeding(self):
    html = render({'id': 42, 'local_state': 'seeding', 'local_ratio': 1.2345, 'local_queued': False})
    self.assertIn('Seeding', html)
    self.assertIn('ratio 1.23', html)
    self.assertIn('disabled', html)
    self.assertNotIn('js-download', html)

  def test_complete(self):
    html = render({'id': 42, 'local_state': 'complete', 'local_ratio': 0, 'local_queued': False})
    self.assertIn('Downloaded', html)
    self.assertIn('disabled', html)

  def test_downloading(self):
    html = render({'id': 42, 'local_state': 'downloading', 'local_ratio': 0, 'local_queued': False})
    self.assertIn('In client', html)
    self.assertIn('disabled', html)

  def test_queued(self):
    html = render({'id': 42, 'local_state': '', 'local_ratio': 0, 'local_queued': True})
    self.assertIn('Queued', html)
    self.assertIn('disabled', html)

  def test_available(self):
    html = render({'id': 42, 'local_state': '', 'local_ratio': 0, 'local_queued': False})
    self.assertIn('href="/want"', html)
    self.assertIn('js-download', html)
    self.assertIn('torrentId="42"', html)
    self.assertNotIn('disabled', html)

  def test_float_ratio_rounding(self):
    html = render({'id': 1, 'local_state': 'seeding', 'local_ratio': 0.0, 'local_queued': False})
    self.assertIn('ratio 0.00', html)


if __name__ == '__main__':
  unittest.main()
