import os
import unittest

import jinja2

TEMPLATES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'templates')

ROWS = [
  ('123', 'Boards of Canada', 'Music Has the Right', 'Original Release', 'FLAC / Lossless', '2026-12-01 10:00', 1),
  ('456', 'Simon & Garfunkel', 'Bookends', 'Original Release', 'MP3 / 320', '2026-12-02 10:00', 0),
]


def render(rows=ROWS):
  env = jinja2.Environment(loader=jinja2.FileSystemLoader(TEMPLATES), autoescape=True)
  return env.get_template('_snatch_table.html').render(torrents=rows)


class SnatchTableTest(unittest.TestCase):
  def test_artist_links_to_search(self):
    html = render()
    self.assertIn('<a href="/artist?q=Boards%20of%20Canada">Boards of Canada</a>', html)
    self.assertIn('<a href="/artist?q=Simon%20%26%20Garfunkel">Simon &amp; Garfunkel</a>', html)

  def test_links_once_per_row(self):
    self.assertEqual(render().count('/artist?q='), len(ROWS))

  def test_snatched_column_still_renders(self):
    html = render()
    self.assertIn('fa-check', html)
    self.assertIn('fa-times', html)


if __name__ == '__main__':
  unittest.main()
