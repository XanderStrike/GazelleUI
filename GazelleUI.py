# WhatUI
#   https://github.com/XanderStrike/WhatUI

import os
import sys
from datetime import timedelta
from urllib.parse import urlparse

from flask import Flask, request, jsonify, render_template, redirect, send_from_directory, Response, session, flash
from markupsafe import escape
from werkzeug.exceptions import HTTPException
from flask_apscheduler import APScheduler

from lib.auth import login_required, check_auth, needs_auth, api_key_required, get_or_create_api_key, regenerate_api_key
import lib.database as database
import lib.settings as settings
import lib.wat as wat
import lib.jobs as jobs
import lib.torrent as torrent
import lib.transmission as transmission
from lib.torrent import DuplicateError
from lib.wat import UpstreamError
import lib.autofetch as autofetch

import json
import traceback

# Configure Scheduler
class Config(object):
    JOBS = jobs.job_list()
    SCHEDULER_VIEWS_ENABLED = True
    SCHEDULER_TIMEZONE = "America/Los_Angeles"
    DEBUG = True
    PERMANENT_SESSION_LIFETIME = timedelta(days=365 * 10)  # 10 years

app = Flask(__name__)
app.config.from_object(Config())

# Make session available in all templates
@app.context_processor
def inject_session():
    return dict(session=session)

scheduler = APScheduler()
scheduler.init_app(app)
scheduler.start()

# Initialize Database
database.init()

# Generate or retrieve secret key from database
app.secret_key = settings.get_or_create('secret_key', lambda: os.urandom(24).hex()).encode('utf-8')

# Generate api key on first run
get_or_create_api_key()


# Error handling
@app.errorhandler(UpstreamError)
def handle_upstream_error(e):
  if request.path.startswith('/api/'):
    return jsonify({'error': 'upstream failure', 'details': {'message': e.message}}), 502
  return render_template('error.html', title=e.title, message=e.message), 502


@app.errorhandler(Exception)
def handle_unexpected_error(e):
  # Let Flask/HTTPException (404s etc.) behave normally
  if isinstance(e, HTTPException):
    return e
  traceback.print_exc()
  message = 'Something went wrong handling this request. Check the logs for details.'
  if request.path.startswith('/api/'):
    return jsonify({'error': 'internal error', 'details': {'message': str(e)}}), 500
  return render_template('error.html', title='Something went wrong', message=message), 500


# Settings that have a password in value_2 and must not be wiped by a blank form field
SETTINGS_PASSWORD_KEYS = ('webui_credentials', 'what_credentials', 'transmission_auth')

# Where the settings page should scroll after saving a given setting
SETTINGS_ANCHORS = {
  'webui_credentials': 'access',
  'domain': 'tracker',
  'what_auth': 'tracker',
  'what_credentials': 'tracker',
  'use_tokens': 'tracker',
  'transmission': 'transmission',
  'transmission_auth': 'transmission',
  'torrent': 'downloads',
  'network': 'network',
  'discord': 'integrations',
}

# Routes
@app.route("/login", methods=['GET', 'POST'])
def login():
    if not needs_auth():
        return redirect('/')

    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        if check_auth(username, password):
            session['logged_in'] = True
            session.permanent = True
            return redirect('/')
        else:
            return render_template('login.html', error='Invalid credentials')

    return render_template('login.html')

@app.route("/logout")
def logout():
    session.pop('logged_in', None)
    return redirect('/login')

@app.route("/")
@login_required
def index():
  cred_setting = settings.get('what_credentials')
  auth_setting = settings.get('what_auth')
  if not auth_setting[1] and (not cred_setting[1] or not cred_setting[2]):
    return render_template('settings.html', settings=settings.get_all(), message="Please set your tracker's session cookie, or username and password.", message_class="alert-error")
  torrents = torrent.get_recent()
  return render_template('index.html', torrents=torrents, userinfo=database.userinfo(), settings=settings.get_all())

@app.route("/artist")
@login_required
def artist():
  query = request.args['q']
  results = wat.get_artist(query)
  if results == 'no data' or not results:
    return render_template('error.html', title='Artist not found',
                           message=f'No results for "{query}". Check the spelling and try again.',
                           kind='warning'), 404
  transmission.decorate(results)
  return render_template('artist.html', results=results, userinfo=database.userinfo(), settings=settings.get_all(), mappings=autofetch.mappings)


@app.route("/want", methods=['POST'])
@login_required
def want():
  torrent_id = request.form.get('torrent_id') or json.loads(request.form.get('data', '{}')).get('id')
  if not torrent_id:
    return "<button class='button' disabled>Missing id</button>"
  local = transmission.state_for(torrent_id)
  if local:
    return render_template('_want_button.html', torrent={
      'id': torrent_id,
      'local_state': local['state'],
      'local_ratio': local['ratio'],
      'local_queued': False
    })
  try:
    info = wat.get_torrent_info(torrent_id)
  except UpstreamError as e:
    return f"<button class='button' disabled title=\"{escape(e.message)}\">Tracker unreachable</button>"
  if not info:
    return "<button class='button' disabled>Not found</button>"
  try:
    torrent.queue(info)
  except DuplicateError:
    pass
  return "<button class='button' disabled>Snatched!</button>"

@app.route("/group_info")
@login_required
def group_info():
  group_id = request.args['id']
  results = wat.get_group(group_id)
  if results == 'no data' or not results:
    return render_template('error.html', title='Release not found',
                           message='No info available for this release.',
                           kind='warning', hide_retry=True), 404
  return render_template('group_info.html', group_info=results)

@app.route("/settings", methods=['GET', 'POST'])
@login_required
def settings_path():
  if request.method == 'POST':
    form = request.form.to_dict()
    setting = form.get('setting')

    if setting == 'api_key':
      flash('The API key is read-only. Use Regenerate.', 'alert-error')
      return redirect('/settings?saved=access#access')

    # An empty password field means "keep the stored one" rather than wipe it.
    if setting in SETTINGS_PASSWORD_KEYS and not (form.get('value_2') or '').strip():
      form['value_2'] = settings.get(setting)[2]

    output = settings.update(form)
    wat.bust_handle_cache()
    flash(output['message'] or 'Settings updated.', output['class'] or 'alert-success')

    section = SETTINGS_ANCHORS.get(setting)
    if section:
      return redirect('/settings?saved=%s#%s' % (section, section))
    return redirect('/settings')

  return render_template('settings.html', settings=settings.get_all(),
                         message=None, userinfo=database.userinfo())


@app.route('/settings/test_transmission', methods=['POST'])
@login_required
def test_transmission_path():
  result = transmission.test_connection()
  if result['ok']:
    flash('Transmission OK: %d torrents, %d seeding (%d ms).' % (
      result['torrents'], result['seeding'], result['ms']), 'alert-success')
  else:
    flash('Transmission unreachable: ' + result['error'], 'alert-error')
  return redirect('/settings?saved=transmission#transmission')


@app.route('/settings/regenerate_api_key', methods=['POST'])
@login_required
def regenerate_api_key_path():
  regenerate_api_key()
  flash('API Key Regenerated.', 'alert-success')
  return redirect('/settings?saved=access#access')

@app.route("/snatches")
@login_required
def snatches():
  torrents = torrent.get_all()
  return render_template('snatches.html', torrents=torrents, userinfo=database.userinfo(), settings=settings.get_all())

@app.route('/delete_sub/<int:sub_id>')
@login_required
def delete_sub(sub_id):
  database.delete_sub(sub_id)
  return redirect('/subscriptions')

@app.route('/create_sub', methods=['POST'])
@login_required
def create_sub():
  autofetch.create_subscription(request.form)
  return redirect('/subscriptions')

@app.route("/subscriptions")
@login_required
def subscriptions():
  subs = database.subscriptions()
  return render_template('subscriptions.html', subs=subs, userinfo=database.userinfo(), settings=settings.get_all(), mappings=autofetch.mappings)

@app.route('/refresh_userinfo')
@login_required
def refresh_userinfo():
  try:
    wat.refresh_user_info()
  except UpstreamError as e:
    flash(e.message, 'alert-error')
  except Exception as e:
    print('Failed to refresh user info: ' + str(e))
    flash('Failed to refresh user info. Check the logs for details.', 'alert-error')

  return redirect(request.referrer or '/')

# api
@app.route('/api/v1/artists/search')
@api_key_required
def api_artist_search():
  query = request.args.get('q', '').strip()
  if not query:
    return jsonify({'error': 'missing query', 'details': {'q': 'required'}}), 400

  try:
    results = wat.get_artist(query)
  except UpstreamError as e:
    return jsonify({'error': 'upstream failure', 'details': {'message': e.message}}), 502

  if results == 'no data' or not results:
    return jsonify({'error': 'artist not found', 'details': {'q': query}}), 404

  transmission.decorate(results)
  return jsonify({'query': query, **results})


@app.route('/api/v1/downloads', methods=['POST'])
@api_key_required
def api_download_create():
  data = request.get_json(silent=True) or {}
  torrent_id = data.get('torrent_id')

  if not torrent_id:
    return jsonify({'error': 'invalid request', 'details': {'missing': ['torrent_id']}}), 400

  local = transmission.state_for(torrent_id)
  if local:
    return jsonify({'error': 'already in transmission client', 'details': {
      'torrent_id': str(torrent_id),
      'state': local['state'],
      'ratio': local['ratio']
    }}), 409

  try:
    info = wat.get_torrent_info(torrent_id)
  except UpstreamError as e:
    return jsonify({'error': 'upstream failure', 'details': {'message': e.message}}), 502
  if not info:
    return jsonify({'error': 'torrent not found', 'details': {'torrent_id': torrent_id}}), 404

  try:
    torrent.queue(info)
  except DuplicateError:
    return jsonify({'error': 'already queued', 'details': {'torrent_id': str(torrent_id)}}), 409
  except Exception as e:
    return jsonify({'error': 'failed to queue download', 'details': {'message': str(e)}}), 500

  return jsonify({'status': 'queued', 'torrent_id': str(torrent_id)}), 202


@app.route('/api/v1/downloads')
@api_key_required
def api_download_list():
  status = request.args.get('status')
  limit_raw = request.args.get('limit', '50')

  try:
    limit = int(limit_raw)
  except ValueError:
    return jsonify({'error': 'invalid request', 'details': {'limit': 'must be an integer'}}), 400

  if limit < 1:
    return jsonify({'error': 'invalid request', 'details': {'limit': 'must be >= 1'}}), 400

  if limit > 500:
    limit = 500

  if status not in [None, 'queued', 'downloaded']:
    return jsonify({'error': 'invalid request', 'details': {'status': 'must be queued or downloaded'}}), 400

  rows = torrent.get_all(status=status, limit=limit)
  items = [{
    'torrent_id': row['id'],
    'artist': row['artist'],
    'album': row['album'],
    'release': row['release'],
    'quality': row['quality'],
    'added': row['added'],
    'downloaded': bool(row['downloaded'])
  } for row in rows]

  return jsonify({'items': items})

# Support relative links from artist/album descriptions
@app.route('/artist.php')
@login_required
def artist_redirect():
  artistname = request.args.get('artistname')
  if artistname:
    return redirect(f'/artist?q={artistname}')
  return redirect('/')

# Serve Static Assets
@app.route('/image_proxy')
@login_required
def image_proxy():
  # redacted.sh serves images only to authenticated sessions, so we proxy
  # images through the server.
  url = request.args.get('url')
  if not url:
    return Response('missing url', status=400)
  parsed = urlparse(url)
  if parsed.scheme not in ('http', 'https') or not parsed.netloc:
    return Response('invalid url', status=400)
  try:
    handle = wat.handle()
  except Exception as e:
    return Response(f'auth error: {e}', status=502)
  try:
    upstream = handle.session.get(url, timeout=15, stream=True)
    upstream.raise_for_status()
  except Exception as e:
    return Response(f'upstream error: {e}', status=502)
  return Response(upstream.raw, content_type=upstream.headers.get('Content-Type', 'image/jpeg'))

@app.route('/assets/<path:filename>')
def send_assets(filename):
  return send_from_directory('assets', filename)

@app.route('/<path:filename>')
def catch_all(filename):
  return send_from_directory('assets', filename)

# It's Go Time
if __name__ == "__main__":
  network_settings = settings.get('network')
  app.run(host=network_settings[1], port=int(network_settings[2]), use_reloader=False, debug=False)
