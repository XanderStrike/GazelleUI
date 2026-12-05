import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

import lib.transmission as transmission

TORRENTS = [
  {'status': 6, 'percentDone': 1.0, 'uploadRatio': 1.234,
   'comment': 'https://redacted.sh/torrents.php?torrentid=111'},
  {'status': 5, 'percentDone': 1.0, 'uploadRatio': 0.5,
   'comment': 'https://redacted.ch/torrents.php?torrentid=222'},
  {'status': 0, 'percentDone': 1.0, 'uploadRatio': 0.0,
   'comment': 'https://redacted.sh/torrents.php?torrentid=333'},
  {'status': 4, 'percentDone': 0.42, 'uploadRatio': 0.0,
   'comment': 'https://redacted.sh/torrents.php?torrentid=444'},
  {'status': 0, 'percentDone': 0.42, 'uploadRatio': 0.0,
   'comment': 'https://redacted.sh/torrents.php?torrentid=555'},
  {'status': 6, 'percentDone': 1.0, 'uploadRatio': 9.0, 'comment': ''},
]


class Stub(BaseHTTPRequestHandler):
  torrents = TORRENTS
  seen = []

  def log_message(self, format, *args):
    pass

  def do_POST(self):
    length = int(self.headers.get('Content-Length', '0'))
    body = json.loads(self.rfile.read(length))
    Stub.seen.append((self.headers.get('Authorization'), body))
    if self.headers.get('X-Transmission-Session-Id') != 'stub-session':
      self.send_response(409)
      self.send_header('X-Transmission-Session-Id', 'stub-session')
      self.end_headers()
      return
    payload = json.dumps({'result': 'success',
                          'arguments': {'torrents': Stub.torrents}}).encode()
    self.send_response(200)
    self.send_header('Content-Type', 'application/json')
    self.send_header('Content-Length', str(len(payload)))
    self.end_headers()
    self.wfile.write(payload)


def serve():
  server = ThreadingHTTPServer(('127.0.0.1', 0), Stub)
  threading.Thread(target=server.serve_forever, daemon=True).start()
  return server


class ParseTest(unittest.TestCase):
  def test_states(self):
    state = transmission.parse_torrents(TORRENTS)
    self.assertEqual(set(state), {'111', '222', '333', '444'})
    self.assertEqual(state['111']['state'], 'seeding')
    self.assertEqual(state['222']['state'], 'seeding')
    self.assertEqual(state['333']['state'], 'complete')
    self.assertEqual(state['444']['state'], 'downloading')
    self.assertAlmostEqual(state['111']['ratio'], 1.234)

  def test_tolerates_missing_fields(self):
    self.assertEqual(transmission.parse_torrents([{}, {'comment': 'x'}]), {})


class ClientTest(unittest.TestCase):
  def setUp(self):
    Stub.seen = []
    Stub.torrents = TORRENTS
    self.server = serve()
    self.url = 'http://127.0.0.1:%d/transmission/rpc' % self.server.server_address[1]

  def tearDown(self):
    self.server.shutdown()
    self.server.server_close()

  def test_handshake_and_auth(self):
    client = transmission.Client(self.url, 'user', 'secret')
    state = client.torrent_state()
    self.assertEqual(state['111']['state'], 'seeding')
    self.assertEqual(len(Stub.seen), 2)
    self.assertTrue(Stub.seen[0][0].startswith('Basic '))
    self.assertEqual(Stub.seen[0][1]['method'], 'torrent-get')
    self.assertEqual(Stub.seen[0][1]['arguments']['fields'], transmission.FIELDS)


class StateCacheTest(unittest.TestCase):
  def setUp(self):
    Stub.torrents = TORRENTS
    self.server = serve()
    self.url = 'http://127.0.0.1:%d/transmission/rpc' % self.server.server_address[1]
    self.config = mock.patch('lib.transmission._config', return_value=(self.url, '', ''))
    self.config.start()
    self.reset()

  def tearDown(self):
    self.config.stop()
    self.server.shutdown()
    self.server.server_close()
    self.reset()

  def reset(self):
    transmission._cache.update({'at': 0.0, 'state': {}})

  def test_cache_and_force(self):
    self.assertEqual(len(transmission.state()), 4)
    Stub.torrents = []
    self.assertEqual(len(transmission.state()), 4)          # cached
    self.assertEqual(transmission.state(force=True), {})    # refreshed

  def test_failure_keeps_last_state(self):
    first = transmission.state()
    self.server.shutdown()
    self.server.server_close()
    self.assertEqual(transmission.state(force=True), first)
    self.assertEqual(transmission.state_for('111')['state'], 'seeding')

  def test_no_host_configured(self):
    with mock.patch('lib.transmission._config', return_value=None):
      self.assertEqual(transmission.state(force=True), {})


class DecorateTest(unittest.TestCase):
  def test_decorate(self):
    results = {'torrentgroup': [
      {'torrent': [{'id': 111}, {'id': 222}, {'id': 333}, {'id': 444}]}
    ]}
    local = {
      '111': {'state': 'seeding', 'ratio': 1.5},
      '444': {'state': 'downloading', 'ratio': 0.0},
    }
    with mock.patch('lib.transmission.state', return_value=local), \
         mock.patch('lib.transmission._pending_ids', return_value={'222'}):
      transmission.decorate(results)

    torrents = results['torrentgroup'][0]['torrent']
    self.assertEqual(torrents[0]['local_state'], 'seeding')
    self.assertAlmostEqual(torrents[0]['local_ratio'], 1.5)
    self.assertFalse(torrents[0]['local_queued'])
    self.assertEqual(torrents[1]['local_state'], '')
    self.assertTrue(torrents[1]['local_queued'])
    self.assertEqual(torrents[2]['local_state'], '')
    self.assertFalse(torrents[2]['local_queued'])
    self.assertEqual(torrents[3]['local_state'], 'downloading')

  def test_decorate_non_dict(self):
    self.assertEqual(transmission.decorate('no data'), 'no data')


if __name__ == '__main__':
  unittest.main()
