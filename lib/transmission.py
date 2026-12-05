"""Read-only Transmission RPC client.

GazelleUI uses it to find out which tracker torrents are already in the local
Transmission instance, so the snatch button can be replaced by a disabled
"Seeding" state instead of downloading a duplicate copy.

Transmission stores the tracker URL in every torrent's comment field
(``https://redacted.sh/torrents.php?torrentid=5695791``), which gives us a
stable mapping between tracker torrent ids and client torrents without talking
to the tracker at all.
"""

import base64
import json
import re
import threading
import time
import urllib.error
import urllib.request

from . import database
from . import settings

CACHE_TTL = 30       # seconds a torrent list stays fresh
TIMEOUT = 4          # seconds per RPC request
LOG_INTERVAL = 300   # seconds between error messages
FIELDS = ['status', 'percentDone', 'uploadRatio', 'comment']
TORRENTID = re.compile(r'[?&](?:torrentid|id)=(\d+)')

_lock = threading.Lock()
_last_error = 0.0
_cache = {'at': 0.0, 'state': {}}


class Client:
  """Minimal JSON-RPC client for the Transmission RPC endpoint."""

  def __init__(self, url, username='', password=''):
    self.url = url
    self.username = username or ''
    self.password = password or ''
    self.session_id = None

  def request(self, method, arguments):
    payload = json.dumps({'method': method, 'arguments': arguments}).encode('utf-8')
    headers = {'Content-Type': 'application/json'}
    if self.username or self.password:
      credentials = '%s:%s' % (self.username, self.password)
      headers['Authorization'] = 'Basic ' + base64.b64encode(credentials.encode('utf-8')).decode('ascii')
    if self.session_id:
      headers['X-Transmission-Session-Id'] = self.session_id

    for attempt in (0, 1):
      request = urllib.request.Request(self.url, data=payload, headers=headers)
      try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
          self.session_id = response.headers.get('X-Transmission-Session-Id', self.session_id)
          body = response.read()
        return json.loads(body.decode('utf-8'))
      except urllib.error.HTTPError as error:
        # Transmission answers a request without a session id with 409 and
        # hands out the id in a header; retry once with it.
        session_id = error.headers.get('X-Transmission-Session-Id') if error.headers else None
        if error.code == 409 and session_id and attempt == 0:
          self.session_id = session_id
          headers['X-Transmission-Session-Id'] = session_id
          continue
        raise

  def torrent_state(self):
    response = self.request('torrent-get', {'fields': FIELDS})
    return parse_torrents(response.get('arguments', {}).get('torrents', []))


def parse_torrents(torrents):
  """Map tracker torrent id -> local state for everything in the client.

  States:
    seeding     - finished and seeding (queued to seed counts as seeding)
    complete    - finished but stopped
    downloading - still transferring; snatching again would duplicate it
  """
  state = {}
  for torrent in torrents:
    match = TORRENTID.search(torrent.get('comment') or '')
    if not match:
      continue

    done = float(torrent.get('percentDone') or 0) >= 1.0
    status = int(torrent.get('status') or 0)

    if done:
      kind = 'seeding' if status in (5, 6) else 'complete'
    elif status in (1, 2, 3, 4):
      kind = 'downloading'
    else:
      continue

    state[match.group(1)] = {
      'state': kind,
      'ratio': float(torrent.get('uploadRatio') or 0)
    }
  return state


def _config():
  try:
    host = (settings.get('transmission')[1] or '').strip()
    port = (settings.get('transmission')[2] or '9091').strip() or '9091'
    username = settings.get('transmission_auth')[1] or ''
    password = settings.get('transmission_auth')[2] or ''
  except (IndexError, KeyError):
    return None

  if not host:
    return None

  if '://' in host:
    url = host.rstrip('/')
    if not url.endswith('/transmission/rpc'):
      url += '/transmission/rpc'
  else:
    url = 'http://%s:%s/transmission/rpc' % (host, port)

  return url, username.strip(), password


def state(force=False):
  """Cached torrent id -> local state mapping. Never raises."""
  global _last_error

  with _lock:
    if not force and time.time() - _cache['at'] < CACHE_TTL:
      return _cache['state']

  config = _config()
  if not config:
    return {}

  try:
    fresh = Client(*config).torrent_state()
  except Exception as error:
    now = time.time()
    if now - _last_error > LOG_INTERVAL:
      print('Transmission RPC error: %s' % error)
      _last_error = now
    with _lock:
      _cache['at'] = now
    # Keep the last known state: a client that is briefly unreachable has not
    # forgotten its torrents, and failing open would re-enable every button.
    return _cache['state']

  with _lock:
    _cache['state'] = fresh
    _cache['at'] = time.time()
  return fresh


def state_for(torrent_id):
  """Local state for a tracker torrent id, or None when we don't have it."""
  return state().get(str(torrent_id))


def _pending_ids():
  try:
    return {str(row[0]) for row in database.fetch('select id from torrents where downloaded = 0')}
  except Exception:
    return set()


def decorate(results):
  """Add local_* fields to every torrent in an artist response."""
  if not isinstance(results, dict):
    return results

  local = state()
  pending = _pending_ids()

  for group in results.get('torrentgroup') or []:
    for torrent in group.get('torrent') or []:
      torrent_id = str(torrent.get('id'))
      info = local.get(torrent_id)
      torrent['local_state'] = info['state'] if info else ''
      torrent['local_ratio'] = info['ratio'] if info else 0
      torrent['local_queued'] = bool(pending and not info and torrent_id in pending)

  return results


def test_connection():
  """Round trip used by the settings page; returns a plain dict."""
  config = _config()
  if not config:
    return {'ok': False, 'error': 'No Transmission host configured.'}

  started = time.time()
  try:
    torrents = Client(*config).torrent_state()
  except Exception as error:
    return {'ok': False, 'error': str(error)}

  elapsed = int((time.time() - started) * 1000)
  return {
    'ok': True,
    'torrents': len(torrents),
    'seeding': sum(1 for info in torrents.values() if info['state'] == 'seeding'),
    'ms': elapsed
  }
