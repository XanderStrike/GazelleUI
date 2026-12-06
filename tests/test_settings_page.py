import os
import re
import unittest

import jinja2

TEMPLATES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'templates')

SETTINGS = {
  'webui_credentials': ('webui_credentials', 'xander', 'secret'),
  'what_auth': ('what_auth', '', ''),
  'what_credentials': ('what_credentials', 'xander', 'secret'),
  'domain': ('domain', 'https://redacted.sh', ''),
  'use_tokens': ('use_tokens', 'true', '42'),
  'transmission': ('transmission', 'gazelleui-transmission', '9091'),
  'transmission_auth': ('transmission_auth', 'xander', 'secret'),
  'torrent': ('torrent', '/torrents/', ''),
  'network': ('network', '0.0.0.0', '2020'),
  'discord': ('discord', '', ''),
  'api_key': ('api_key', 'abc123', ''),
}

CARD_IDS = ['access', 'tracker', 'transmission', 'downloads', 'network', 'integrations']


def render(saved=None, flashes=None):
  env = jinja2.Environment(loader=jinja2.FileSystemLoader(TEMPLATES), autoescape=True)
  env.globals['get_flashed_messages'] = lambda with_categories=False: list(flashes or [])
  return env.get_template('settings.html').render(
    settings=SETTINGS,
    message=None,
    message_class=None,
    request={'args': {'saved': saved}},
    session={},
  )


class SettingsPageTest(unittest.TestCase):
  def setUp(self):
    self.html = render()

  def test_cards(self):
    for card in CARD_IDS:
      self.assertIn('id="%s"' % card, self.html)

  def test_nav_links_to_sections(self):
    match = re.search(r'<nav class="settings-nav".*?</nav>', self.html, re.S)
    nav = match.group(0) if match else ''
    self.assertIn('settings-nav', nav)
    for card in CARD_IDS:
      self.assertIn('href="#%s"' % card, nav)

  def test_single_panel_with_six_sections(self):
    self.assertEqual(self.html.count('class="settings-panel"'), 1)
    self.assertEqual(self.html.count('class="settings-section"'), 6)

  def test_no_duplicate_ids(self):
    ids = re.findall(r'\bid="([^"]+)"', self.html)
    self.assertEqual(len(ids), len(set(ids)), [i for i in ids if ids.count(i) > 1])

  def test_labels_point_at_fields(self):
    html = self.html.replace('</label>', '</label>\n')
    ids = set(re.findall(r'\bid="([^"]+)"', html))
    for target in re.findall(r'\bfor="([^"]+)"', html):
      self.assertIn(target, ids)

  def test_every_form_has_one_submit(self):
    forms = [f for f in re.findall(r'<form\b.*?</form>', self.html, re.S) if 'js-search' not in f]
    self.assertEqual(len(forms), 12)
    for form in forms:
      self.assertEqual(form.count('type="submit"'), 1, form[:80])

  def test_password_fields_never_prefilled(self):
    for field in re.findall(r'<input[^>]*type="password"[^>]*>', self.html):
      self.assertNotIn('value=', field, field)
      self.assertIn('Unchanged if blank', field)

  def test_password_placeholders_do_not_leak_values(self):
    self.assertNotIn('secret', self.html)

  def test_tokens_count_and_hidden_fields(self):
    self.assertIn('(42 left)', self.html)
    self.assertIn('name="value_1" id="use-tokens-hidden" value="true"', self.html)

  def test_readonly_api_key(self):
    self.assertIn('id="api-key" value="abc123" readonly', self.html)

  def test_alert_lands_in_the_saved_card(self):
    html = render(saved='tracker', flashes=[('alert-success', 'Settings updated.')])
    self.assertEqual(html.count('Settings updated.'), 1)
    self.assertGreater(html.index('Settings updated.'), html.index('id="tracker"'))
    self.assertLess(html.index('Settings updated.'), html.index('id="transmission"'))

  def test_alert_at_top_without_saved_param(self):
    html = render(flashes=[('alert-error', 'Nope.')])
    self.assertLess(html.index('Nope.'), html.index('class="settings-layout"'))

  def test_index_credentials_prompt_still_renders(self):
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(TEMPLATES), autoescape=True)
    env.globals['get_flashed_messages'] = lambda with_categories=False: []
    html = env.get_template('settings.html').render(
      settings=SETTINGS, message='Set your cookie.', message_class='alert-error',
      request={'args': {}}, session={})
    self.assertIn('Set your cookie.', html)


if __name__ == '__main__':
  unittest.main()
