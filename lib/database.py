import sqlite3 as lite

SCHEMA = {
  'settings':
    [
      "key PRIMARY KEY",
      "value_1",
      "value_2"
    ],
  'torrents':
    [
      'id PRIMARY KEY',
      'artist',
      'album',
      'release',
      'quality',
      'added DATETIME',
      'downloaded BOOLEAN'
    ],
  'user':
    [
      'username PRIMARY KEY',
      'upload',
      'download',
      'ratio',
      'requiredratio',
      'class',
      'notifications',
      'newSubscriptions',
      'messages',
      'newBlog'
    ],
  'subscriptions':
    [
      'id INTEGER PRIMARY KEY AUTOINCREMENT',
      'search_type',
      'term',
      'quality',
      'release_type',
      'release_media'
    ]
}

DEFAULT_SETTINGS = [
  ['what_credentials', '', ''],
  ['what_auth', '', ''],
  ['webui_credentials', '', ''],
  ['network', '0.0.0.0', '2020'],
  ['torrent', '/torrents/', ''],
  ['transmission', 'gazelleui-transmission', '9091'],
  ['transmission_auth', '', ''],
  ['domain', 'https://redacted.sh', ''],
  ['discord', '', ''],
  ['use_tokens', 'false', '0'],
  ['api_key', '', '']
]

DB = 'config/data.sqlite3'

def init():
  con = lite.connect(DB)

  for k in list(SCHEMA.keys()):
    con.cursor().execute("create table if not exists " + k + "(" + ", ".join(SCHEMA[k]) + ");")

    for c in SCHEMA[k]:
        try:
            con.cursor().execute("alter table " + k + " add column " + c.split()[0] + ";")
        except:
            continue

  for setting in DEFAULT_SETTINGS:
    con.cursor().execute("insert into settings(key, value_1, value_2) select ?, ?, ? where not exists(select 1 from settings where key = ?)", tuple(setting) + (setting[0],))

  con.commit()

  if (con.cursor().execute("select count(1) from user").fetchall() == [(0,)]):
    con.cursor().execute("insert into user(username) select ''")

  con.commit()

def update(query, params=()):
  con = lite.connect(DB)
  con.cursor().execute(query, params)
  con.commit()
  return True

def fetch(query, params=()):
  cur = lite.connect(DB).cursor()
  return cur.execute(query, params).fetchall()

def row_fetch(query, params=()):
  con = lite.connect(DB)
  con.row_factory = lite.Row
  return con.cursor().execute(query, params).fetchall()

def userinfo():
  return fetch('select * from user')[0]

def subscriptions():
  res = fetch('select search_type, term, quality, release_type, id, release_media from subscriptions')
  h = []
  for r in res:
    h.append({
      'search_type': r[0],
      'term': r[1],
      'quality': r[2],
      'release_type': r[3],
      'id': r[4],
      'release_media': r[5]
      })

  return h

def delete_sub(id):
  update("delete from subscriptions where id = ?", (id,))
