"""Local UI and control API. Owns published snapshots, never reads emulator threads."""
from __future__ import annotations

import json
import html
import errno
from copy import deepcopy
import secrets
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlsplit

from minibattle import MiniBattleStore, UNOBSERVED, _write


RECAP_TABS = ('overview', 'comparison', 'players', 'matches')


def archive_page(title, back_url, back_label, content):
    return (
        '<!doctype html><html lang="ru"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>{html.escape(title)} · Goal 4 Tracker</title>'
        '<link rel="stylesheet" href="/material.css"></head>'
        '<body class="material-page archive-page"><main>'
        f'<nav><a href="{back_url}">← {back_label}</a></nav>'
        f'<h1>{html.escape(title)}</h1>{content}</main></body></html>'
    )


class TrackerHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = sys.platform != 'win32'

    def server_bind(self):
        if sys.platform == 'win32':
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


class TrackerWeb:
    def __init__(self, export: Path):
        self.export = Path(export)
        self.export.mkdir(parents=True, exist_ok=True)
        self._guard = (self.export / 'tracker.lock').open('a+b')
        try:
            if sys.platform == 'win32':
                import msvcrt
                self._guard.seek(0)
                self._guard.write(b'0')
                self._guard.flush()
                self._guard.seek(0)
                msvcrt.locking(self._guard.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self._guard.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self._guard.close()
            raise RuntimeError('Этот каталог уже используется другим трекером')
        try:
            self.store = MiniBattleStore(self.export)
        except Exception:
            self._guard.close()
            raise
        self.token = secrets.token_urlsafe(32)
        self._recap_tab = 'overview'
        self._lock = threading.RLock()
        self._positions_lock = threading.Lock()
        self._positions = None
        self._positions_held = False
        self._publish_condition = threading.Condition()
        self._pending_live = None
        self._publisher = None
        self._publisher_closing = False
        self._checkpoint_requested = False
        self.live = None
        self._match = UNOBSERVED
        self.connected = False
        self.emulator_pid = None
        self.message = 'Ожидание Mednafen. Запустите игру.'
        self.updated_at = None
        self.exit_event = threading.Event()
        self.reconnect_event = threading.Event()
        self.server = None
        self.thread = None
        self.assets = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent)) / 'frontend'

    def connection(self, connected, message='', pid=None):
        with self._lock:
            self.connected, self.message = connected, message
            self.emulator_pid = pid
            if not connected:
                self._match = None

    def clear_live(self):
        with self._lock:
            self.live = None
            self._match = None
            self.updated_at = None
            with self._positions_lock:
                self._positions = None

    def command(self, action, payload):
        with self._lock:
            if action == 'exit':
                self.exit_event.set()
            elif action == 'reconnect':
                self.reconnect_event.set()
            else:
                expected_series = payload.get('series_id') if isinstance(payload, dict) else None
                if expected_series is not None and expected_series != self.store.data['id']:
                    raise ValueError('Открыт новый минибатл. Откройте настройки состава заново.')
                if action == 'recap_tab':
                    tab = payload.get('tab') if isinstance(payload, dict) else None
                    if self.store.data['status'] != 'break' or tab not in RECAP_TABS:
                        raise ValueError('Выберите доступный раздел перерыва.')
                    self._recap_tab = tab
                    return
                was_break = self.store.data['status'] == 'break'
                self.store.command(action, payload, match=self._match)
                if action == 'new' or was_break != (self.store.data['status'] == 'break'):
                    self._recap_tab = 'overview'
                if action == 'new':
                    self.live = self.updated_at = None
                    with self._positions_lock:
                        self._positions_held = True

    def observe_match(self, uid, phase):
        observation = (uid, phase)
        if observation == self._match:
            return
        with self._lock:
            previous = self._match
            boundary = (isinstance(previous, tuple) and previous[0] != uid
                        and previous[1] in ('playing', 'ended', 'demo', 'demo_post'))
            self._match = observation
            self.store.observe_match(uid, phase, boundary=boundary)
            if phase == 'playing' and uid != self.store.data.get('excluded_uid'):
                with self._positions_lock:
                    self._positions_held = False

    def toggle_break(self):
        with self._lock:
            status = self.store.data['status']
            if status != 'finished':
                self.command('resume' if status == 'break' else 'break', {})

    def publish(self, report, live=None, final=False, *, checkpoint=True):
        with self._lock:
            uid = str(report.get('матч_uid') or '')
            stale = isinstance(self._match, tuple) and uid != self._match[0]
            excluded = uid == self.store.data.get('excluded_uid')
            if stale and live is not None and not excluded:
                return
            existing = self.store.data['matches'].get(uid)
            if existing and existing.get('final') and not final:
                return
            if not excluded:
                self.store.observe_names(live)
            self.store.update(report, final=final, checkpoint=checkpoint)
            if excluded:
                return
            if live is not None and not stale:
                self.live = {key: value for key, value in live.items()
                             if key not in ('кадры_реплея', 'пространство')}
            self.updated_at = time.time()

    def publish_live(self, report, live, checkpoint=False):
        # Replay frames are immutable after the recorder appends them. Snapshot
        # the list, not every player in every historical frame, on the capture
        # thread. The worker copies/persists the report off that thread.
        series_id = self.store.data['id']
        frozen = deepcopy({key:value for key,value in report.items() if key != 'кадры_реплея'})
        if 'кадры_реплея' in report:
            frozen['кадры_реплея'] = list(report['кадры_реплея'])
        live = deepcopy({key:value for key,value in live.items() if key not in ('кадры_реплея','пространство')})
        with self._publish_condition:
            if self._publisher_closing:
                return
            # Each report is a complete match snapshot; keeping only the
            # newest pending one bounds memory without dropping match events.
            self._pending_live = (series_id, frozen, live)
            self._checkpoint_requested |= checkpoint
            if self._publisher is None:
                self._publisher = threading.Thread(target=self._publish_loop, daemon=True)
                self._publisher.start()
            self._publish_condition.notify()

    def _publish_loop(self):
        while True:
            with self._publish_condition:
                self._publish_condition.wait_for(lambda:self._pending_live is not None or self._publisher_closing)
                if self._pending_live is None:
                    return
                series_id, report, live = self._pending_live
                self._pending_live = None
                checkpoint = self._checkpoint_requested
                self._checkpoint_requested = False
            try:
                with self._lock:
                    if series_id != self.store.data['id']:
                        continue
                    self.publish(report,live,checkpoint=checkpoint)
                if checkpoint:
                    _write(self.export/'current_match.json',report)
            except Exception as error:
                with self._lock:
                    self.message = f'Не удалось сохранить текущую статистику: {error}'
                print(f'[интерфейс] Ошибка фонового сохранения: {error}', flush=True)

    def snapshot(self):
        with self._lock:
            battle = self.store.snapshot()
            for match in battle['matches']:
                base = f"/matches/{battle['id']}/{quote(match['uid'], safe='')}/"
                match.update(report_url=base + 'report.html', replay_url=base + 'match_replay.html')
            saved = self.store.last_saved_match
            if saved is not None:
                uid = quote(saved['uid'], safe='')
                saved = {**saved, 'report_url': f"/matches/{battle['id']}/{uid}/report.html"}
            with self._positions_lock:
                last_frame_at = (self._positions or {}).get('обновлено')
            phase = self._match[1] if isinstance(self._match, tuple) else 'idle'
            if battle['status'] == 'finished':
                recording = 'finished'
            elif battle['finishing']:
                recording = 'finishing'
            elif battle['recovery_pending']:
                recording = 'recovery'
            elif battle['waiting_for_next_match']:
                recording = 'next'
            elif not self.connected or self._match is None:
                recording = 'disconnected'
            elif phase == 'demo':
                recording = 'demo'
            else:
                recording = 'recording' if phase == 'playing' else 'ready'
            return dict(minibattle=battle, live=self.live, recap_tab=self._recap_tab,
                        recording=recording, match_phase=phase,
                        controller_teams_swapped=battle['rotation']['next_swapped'],
                        connected=self.connected, message=self.message,
                        last_saved_match=saved,
                        updated_at=self.updated_at, last_frame_at=last_frame_at,
                        emulator_pid=self.emulator_pid, token=self.token)

    def publish_positions(self, frame):
        # Independent of archive/state writes: the 30 Hz map must not wait
        # for a JSON file replacement or a full mini-battle snapshot.
        with self._positions_lock:
            self._positions = deepcopy(frame)

    def positions_snapshot(self):
        with self._positions_lock:
            if self._positions_held:
                return {'доступна': False, 'ошибка': 'Ожидание матча новой серии',
                        'обновлено': (self._positions or {}).get('обновлено'), 'игроки': [], 'мяч': None}
            return deepcopy(self._positions)

    def start(self, port=0):
        owner = self
        class Handler(BaseHTTPRequestHandler):
            def allowed(self):
                return self.headers.get('Host') in (
                    f'127.0.0.1:{self.server.server_port}',
                    f'localhost:{self.server.server_port}')

            def respond(self, body, kind='application/json; charset=utf-8', status=200):
                self.send_response(status)
                self.send_header('Content-Type', kind)
                self.send_header('Content-Length', str(len(body)))
                self.send_header('Cache-Control', 'no-store')
                self.send_header('X-Content-Type-Options', 'nosniff')
                self.send_header('Referrer-Policy', 'same-origin')
                self.end_headers()
                try:
                    self.wfile.write(body)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    pass

            def json(self, data, status=200):
                self.respond(json.dumps(data, ensure_ascii=False).encode(), status=status)

            def do_GET(self):
                if not self.allowed():
                    self.send_error(403)
                    return
                request = urlsplit(self.path)
                path = request.path
                if path == '/positions_state.json':
                    frame = owner.positions_snapshot()
                    if frame is not None:
                        self.json(frame)
                        return
                if path == '/api/state':
                    self.json(owner.snapshot())
                    return
                if path == '/archive':
                    rows = []
                    for folder in sorted(owner.store.root.glob('*/minibattle.json'), reverse=True):
                        try:
                            data = json.loads(folder.read_text(encoding='utf-8'))
                            identity = data['id']
                            if not isinstance(identity, str) or not identity.isalnum():
                                continue
                            rows.append(f"<li><a href='/archive/{identity}'>{html.escape(str(data['title']))}</a> — {len(data['matches'])} матчей</li>")
                        except (OSError, ValueError, KeyError, TypeError):
                            continue
                    listing = '<ul class="md-list">' + ''.join(rows) + '</ul>' if rows else '<p>Сохранённых серий пока нет.</p>'
                    body = archive_page('Архив минибатлов', '/', 'Текущий минибатл', listing)
                    self.respond(body.encode(), 'text/html; charset=utf-8')
                    return
                if path.startswith('/archive/') or path.startswith('/matches/'):
                    try:
                        parts = path.strip('/').split('/')
                        identity = parts[1]
                        if not identity.isalnum():
                            raise ValueError()
                        with owner._lock:
                            data = deepcopy(owner.store.data) if identity == owner.store.data['id'] else None
                        if data is None:
                            data = json.loads((owner.store.root / identity / 'minibattle.json').read_text(encoding='utf-8'))
                        if parts[0] == 'archive' and len(parts) == 2:
                            view = MiniBattleStore.__new__(MiniBattleStore)
                            view.data, view.lock = data, threading.RLock()
                            snap = view.snapshot()
                            rows = []
                            for match in snap['matches']:
                                url = f"/matches/{identity}/{quote(match['uid'], safe='')}/report.html"
                                rows.append(f"<li><a href='{url}'>{html.escape(' — '.join(map(str, match['teams'])))}</a> {match['score'][0]} : {match['score'][1]}</li>")
                            goals = ' : '.join(map(str, snap['totals']['goals']))
                            passes = ' : '.join(map(str, snap['totals']['passes']))
                            facts = ''.join(f'<li>{html.escape(fact)}</li>' for fact in snap['facts'])
                            matches = ''.join(rows) or '<li>Завершённых матчей пока нет.</li>'
                            body = archive_page(snap['title'], '/archive', 'Все минибатлы',
                                                f'<p>Голы · {goals}<br>Успешные передачи · {passes}</p>'
                                                f'<h2>Матчи</h2><ul class="md-list">{matches}</ul>'
                                                f'<h2>Факты</h2><ul class="md-list">{facts}</ul>')
                        elif parts[0] == 'matches' and len(parts) == 4:
                            uid = unquote(parts[2])
                            report = data['matches'][uid]['report']
                            import goal4
                            names = goal4.имена_команд(report)
                            if parts[3] == 'report.html':
                                body = goal4.report_html(report, *names, индекс_ссылка=f'/archive/{identity}')
                            elif parts[3] == 'match_replay.html':
                                import match_replay
                                frames = owner.store.replay_frames(identity, uid, report)
                                body = match_replay.replay_html({**report, 'кадры_реплея': frames})
                            elif parts[3] == 'match_log.txt':
                                import match_archive
                                body = match_archive.форматировать_расшифровку_матча(report, *names)
                                self.respond(body.encode(), 'text/plain; charset=utf-8')
                                return
                            else:
                                raise ValueError()
                        else:
                            raise ValueError()
                        self.respond(body.encode(), 'text/html; charset=utf-8')
                    except (OSError, ValueError, KeyError, TypeError, IndexError):
                        self.send_error(404)
                    return
                assets = {'/': ('index.html', 'text/html'),
                          '/obs': ('index.html', 'text/html'),
                          '/app.css': ('app.css', 'text/css'),
                          '/broadcast.css': ('broadcast.css', 'text/css'),
                          '/arena.css': ('arena.css', 'text/css'),
                          '/showcase.css': ('showcase.css', 'text/css'),
                          '/material.css': ('material.css', 'text/css'),
                          '/app.js': ('app.js', 'text/javascript')}
                live_files = {'/positions_live.html': ('positions_live.html', 'text/html'),
                              '/positions_state.json': ('positions_state.json', 'application/json'),
                              '/live_state.json': ('live_state.json', 'application/json'),
                              '/legacy.html': ('live.html', 'text/html')}
                root, item = (owner.assets, assets.get(path)) if path in assets else (owner.export, live_files.get(path))
                if not item:
                    self.send_error(404)
                    return
                try:
                    body = (root / item[0]).read_bytes()
                    if path == '/obs' or (
                        path == '/' and parse_qs(request.query).get('output', [''])[0] == '1'
                    ):
                        body = body.replace(b'<html lang=', b'<html class="stream-page obs-page" lang=', 1)
                        body = body.replace(b'<body class="tracker-app">',
                                            b'<body class="tracker-app stream-mode obs-mode broadcast-output">', 1)
                        body = body.replace(b'<div class="app-bar">', b'<div class="app-bar" hidden>', 1)
                    self.respond(body, item[1] + '; charset=utf-8')
                except OSError:
                    self.send_error(404)

            def do_POST(self):
                origin = self.headers.get('Origin')
                expected = {f'http://127.0.0.1:{self.server.server_port}',
                            f'http://localhost:{self.server.server_port}'}
                if (not self.allowed() or (origin and origin not in expected)
                        or not secrets.compare_digest(self.headers.get('X-Tracker-Token', ''), owner.token)):
                    self.send_error(403)
                    return
                if urlsplit(self.path).path != '/api/command':
                    self.send_error(404)
                    return
                try:
                    size = int(self.headers.get('Content-Length', 0))
                    if not 0 < size <= 16384:
                        raise ValueError('Некорректный размер команды')
                    payload = json.loads(self.rfile.read(size))
                    if not isinstance(payload, dict):
                        raise ValueError('Команда должна быть объектом')
                    owner.command(payload.get('action'), payload)
                    self.json(owner.snapshot())
                except (ValueError, TypeError, KeyError) as error:
                    self.json({'error': str(error)}, 400)
                except OSError:
                    self.json({'error': 'Не удалось сохранить изменения на диск'}, 500)

            def log_message(self, *args):
                pass

        try:
            self.server = TrackerHTTPServer(('127.0.0.1', port), Handler)
        except OSError as error:
            occupied = error.errno == errno.EADDRINUSE or getattr(error, 'winerror', None) in (10013, 10048)
            if not port or not occupied:
                raise
            self.server = TrackerHTTPServer(('127.0.0.1', 0), Handler)
            print(f'[интерфейс] Порт OBS {port} занят. Используется {self.server.server_port}.', flush=True)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        return f'http://127.0.0.1:{self.server.server_port}/'

    def close(self):
        with self._publish_condition:
            self._publisher_closing = True
            self._publish_condition.notify_all()
        if self._publisher:
            self._publisher.join()
        if not self._guard.closed:
            try:
                self.store.flush_replay()
            except OSError as error:
                print(f'[интерфейс] Не удалось сохранить реплей при выходе: {error}', flush=True)
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.thread.join(timeout=5)
            self.server = None
        if not self._guard.closed:
            self._guard.close()
