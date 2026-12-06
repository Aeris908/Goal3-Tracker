"""Persistent, replace-by-match mini-battle statistics for the local frontend.

Only observed events are aggregated. A successful pass count cannot establish
the number of attempts; accuracy deliberately stays unavailable.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import threading
from uuid import uuid4


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temp, path)


def _number(value):
    try:
        value = float(value)
        return max(0, value) if math.isfinite(value) else 0
    except (TypeError, ValueError):
        return 0


MATCHES_PER_SIDE = 2
UNOBSERVED = object()


class MiniBattleStore:
    """One process owns this store; all request/monitor threads share its lock."""

    def __init__(self, export: Path):
        self.root = Path(export) / "minibattles"
        self.lock = threading.RLock()
        self.warning = None
        self._observed_uid = None
        self._live_replay = None
        self.last_saved_match = None
        self.data = None
        pointer = self.root / "current.json"
        if pointer.exists():
            try:
                identity = json.loads(pointer.read_text(encoding="utf-8"))["id"]
                if not isinstance(identity, str) or not identity.isalnum():
                    raise ValueError("Некорректный ID минибатла")
                candidate = json.loads((self.root / identity / "minibattle.json").read_text(encoding="utf-8"))
                if candidate.get("version") != 1 or candidate.get("id") != identity:
                    raise ValueError("Неизвестная схема минибатла")
                if not isinstance(candidate.get("matches"), dict) or not isinstance(candidate.get("participants"), dict):
                    raise ValueError("Повреждена структура минибатла")
                if candidate.get("status") not in ("active", "break", "finished"):
                    raise ValueError("Неизвестное состояние минибатла")
                self.data = candidate
                self._remember_saved_match()
            except (OSError, ValueError, KeyError, TypeError) as error:
                # Never overwrite a damaged active series by silently creating one.
                raise RuntimeError(f"Не удалось восстановить минибатл: {error}") from error
        if self.data is None:
            self._new("Минибатл", None)
        else:
            if "initial_sides_swapped" not in self.data:
                self.data["initial_sides_swapped"] = self._legacy_side_order(export)
            interrupted = False
            for entry in self.data["matches"].values():
                if not entry["final"] and not entry.get("interrupted"):
                    entry["interrupted"] = True
                    interrupted = True
            if interrupted and self.data["status"] != "finished":
                self.data["recovery_pending"] = True
            self._close_superseded()

    def _new(self, title, excluded, waiting=False, previous_id=None, supersedes=None):
        self.flush_replay()
        candidate = {"version": 1, "id": uuid4().hex, "title": title,
                     "status": "active", "created_at": _now(), "updated_at": _now(),
                     "finished_at": None, "participants": {}, "side_names": ["", ""], "matches": {},
                     "excluded_uid": excluded, "last_uid": None, "recovery_pending": False,
                     "initial_sides_swapped": False, "waiting_for_excluded": waiting,
                     "previous_series_id": previous_id, "supersedes": supersedes}
        path = self.root / candidate["id"] / "minibattle.json"
        _write(path, candidate)
        try:
            _write(self.root / "current.json", {"id": candidate["id"]})
        except OSError:
            try:
                path.unlink()
            except OSError:
                pass
            raise
        self.data = candidate
        self.last_saved_match = None
        self._observed_uid = None
        self._close_superseded()

    def _close_superseded(self):
        identity = self.data.get("supersedes")
        if not isinstance(identity, str) or not identity.isalnum() or identity == self.data["id"]:
            return
        path = self.root / identity / "minibattle.json"
        try:
            previous = json.loads(path.read_text(encoding="utf-8"))
            if previous["status"] == "finished":
                return
            previous["status"] = "finished"
            previous["finished_at"] = previous["updated_at"] = self.data["created_at"]
            waiting_uid = self.data.get("excluded_uid") if self.data.get("previous_series_id") == identity else None
            for uid, entry in previous["matches"].items():
                if not entry["final"] and uid != waiting_uid:
                    entry["interrupted"] = True
            _write(path, previous)
        except (OSError, ValueError, KeyError, TypeError) as error:
            self.warning = f"Не удалось закрыть предыдущий минибатл: {error}"
            print(self.warning)

    def _save(self):
        self.data["updated_at"] = _now()
        folder = self.root / self.data["id"]
        matches = self.data["matches"]
        compact = {}
        for uid, match in matches.items():
            report = match["report"]
            if "кадры_реплея" not in report:
                continue
            destination = self._replay_path(self.data["id"], uid)
            if report["кадры_реплея"] and not destination.is_file():
                _write(destination, report["кадры_реплея"])
            compact[uid] = {**match, "replay_count": len(report["кадры_реплея"] or []),
                            "report": {key: value for key, value in report.items() if key != "кадры_реплея"}}
        if compact:
            matches = {**matches, **compact}
        _write(folder / "minibattle.json", {**self.data, "matches": matches})
        self.data["matches"] = matches
        self._remember_saved_match()

    def _remember_saved_match(self):
        self.last_saved_match = None
        for uid, entry in reversed(self.data["matches"].items()):
            if entry["final"]:
                report = entry["report"]
                score = report.get("счёт") or {}
                self.last_saved_match = {
                    "uid": uid, "number": report.get("матч_номер"),
                    "score": [_number(score.get(f"команда_{side}")) for side in (1, 2)],
                    "partial": bool(report.get("неполный")),
                }
                break

    def _replay_path(self, identity, uid):
        key = sha256(uid.encode("utf-8")).hexdigest()
        return self.root / identity / "replays" / f"{key}.json"

    def flush_replay(self):
        with self.lock:
            pending = getattr(self, "_live_replay", None)
            if pending is not None:
                identity, uid, frames = pending
                _write(self._replay_path(identity, uid), frames)
                self._live_replay = None

    def replay_frames(self, identity, uid, report):
        with self.lock:
            pending = self._live_replay
            if pending is not None and pending[:2] == (identity, uid):
                return pending[2]
        if "кадры_реплея" in report:
            return report["кадры_реплея"]
        path = self._replay_path(identity, uid)
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return []

    @staticmethod
    def _legacy_side_order(export):
        try:
            return json.loads((Path(export) / 'controller_teams.json').read_text(encoding='utf-8')).get('swapped') is True
        except (OSError, ValueError, AttributeError):
            return False

    def _rotation(self):
        completed = sum(bool(match.get("rotation_eligible")) for match in self.data["matches"].values())
        return {"completed": completed, "remaining": MATCHES_PER_SIDE - completed % MATCHES_PER_SIDE,
                "next_swapped": bool(self.data.get("initial_sides_swapped")) ^ bool((completed // MATCHES_PER_SIDE) % 2)}

    def sides_for_match(self, uid):
        with self.lock:
            existing = self.data["matches"].get(uid)
            return bool(existing.get("sides_swapped")) if existing is not None else self._rotation()["next_swapped"]

    def update(self, report: dict, final: bool = False, *, archived=False, checkpoint=True) -> None:
        with self.lock:
            uid = str(report.get("матч_uid") or "")
            if not uid or not report.get("кадров", 0):
                return
            if uid == self.data.get("excluded_uid"):
                if (self.data.get("previous_series_id") and
                        (final or report.get("причина") not in ("текущее состояние", "контрольное сохранение"))):
                    self._update_previous(report, final)
                if final and self.data.get("waiting_for_excluded"):
                    self.data["waiting_for_excluded"] = False
                    self._save()
                return
            if self.data["status"] == "finished" and not archived:
                return
            finish_after = self.data.get("finish_after_uid")
            if finish_after and uid != finish_after:
                self._finish()
                self._save()
                return
            self.data["waiting_for_excluded"] = False
            self._observed_uid = uid
            if self.data.get("recovery_pending"):
                # A fresh tracker UID cannot prove this is a different real game.
                # Preserve the interrupted contribution and require an explicit
                # transition to observing the next detected match.
                self.data["last_uid"] = uid
                self._save()
                return
            existing = self.data["matches"].get(uid, {})
            if (existing.get("final") or existing.get("interrupted")) and not final:
                return
            if not existing.get("final") and not existing.get("interrupted"):
                self.data["last_uid"] = uid
            pending = getattr(self, "_live_replay", None)
            if pending is not None and pending[1] != uid:
                self.flush_replay()
            frames = report.get("кадры_реплея") or existing.get("report", {}).get("кадры_реплея")
            replay_count = existing.get("replay_count")
            if frames and (not existing.get("final") or replay_count != len(frames)):
                self._live_replay = (self.data["id"], uid, list(frames))
            if final or checkpoint or not existing:
                self.flush_replay()
                if frames:
                    replay_count = len(frames)
            for other_uid, other in self.data["matches"].items():
                if other_uid != uid and not other["final"] and not existing:
                    other["interrupted"] = True
            bindings = deepcopy(existing.get("bindings", {}))
            if not (existing.get("final") or existing.get("interrupted")):
                bindings = deepcopy(self.data["participants"])
            swapped = existing.get("sides_swapped", False) if existing else report.get("стороны_серии_переставлены")
            if swapped is None:
                swapped = self._rotation()["next_swapped"]
            self.data["matches"][uid] = {"report": deepcopy({key: value for key, value in report.items()
                                                             if key != "кадры_реплея"}),
                "final": bool(final or existing.get("final")), "bindings": bindings,
                "sides_swapped": bool(swapped), "replay_count": replay_count,
                "rotation_eligible": (bool(existing.get("rotation_eligible")) if existing.get("final")
                                      else bool(final and not report.get("неполный")))}
            if archived and not final:
                self.data["matches"][uid]["interrupted"] = True
            if finish_after and (final or report.get("причина") == "новый матч"):
                self._finish()
            self._save()

    def _finish(self):
        self.flush_replay()
        self.data.pop("finish_after_uid", None)
        self.data["status"] = "finished"
        self.data["finished_at"] = _now()
        self.data["recovery_pending"] = False
        for match in self.data["matches"].values():
            if not match["final"]:
                match["interrupted"] = True

    def _update_previous(self, report, final):
        identity = self.data["previous_series_id"]
        if not isinstance(identity, str) or not identity.isalnum() or identity == self.data["id"]:
            return
        path = self.root / identity / 'minibattle.json'
        if not path.is_file():
            return
        previous = MiniBattleStore.__new__(MiniBattleStore)
        previous.root, previous.lock = self.root, self.lock
        previous.data = json.loads(path.read_text(encoding='utf-8'))
        previous.update(report, final, archived=True)

    def observe_match(self, uid, phase, boundary=False):
        with self.lock:
            changed = False
            if (self.data.get("waiting_for_excluded")
                    and (uid != self.data.get("excluded_uid") or phase in ('ended', 'demo', 'demo_post'))):
                self.data["waiting_for_excluded"] = False
                changed = True
            if boundary and self.data.get("recovery_pending") and self.data["status"] != "finished":
                self.data["recovery_pending"] = False
                changed = True
            if uid is not None and self.data.get("finish_after_uid") not in (None, uid):
                self._finish()
                changed = True
            if changed:
                self._save()

    def observe_names(self, live):
        """Only automatic bindings may follow incoming game nicknames."""
        with self.lock:
            if self.data['status'] == 'finished' or not isinstance(live, dict):
                return
            players = (live.get('карта') or {}).get('игроки') or []
            changed = False
            for player in players:
                pad, name, side = player.get('пад'), player.get('ник'), player.get('команда')
                if type(pad) is not int or not 1 <= pad <= 12 or side not in (1, 2) or not isinstance(name, str) or not name.strip() or player.get('контроллер') != 'человек':
                    continue
                key = str(pad)
                old = self.data['participants'].get(key)
                # Legacy bindings are explicit user entries too.
                if old and (not isinstance(old, dict) or old.get('name_source') != 'auto'):
                    continue
                value = {'id': (old or {}).get('id') or uuid4().hex,
                         'name': name.strip()[:80], 'side': side, 'name_source': 'auto'}
                if value != old:
                    self.data['participants'][key] = value
                    changed = True
            if changed:
                for match in self.data['matches'].values():
                    if not match['final'] and not match.get('interrupted'):
                        match['bindings'] = deepcopy(self.data['participants'])
                self._save()

    def command(self, action: str, payload: dict | None = None, *, match=UNOBSERVED):
        with self.lock:
            payload = payload or {}
            if not isinstance(payload, dict):
                raise ValueError("Команда должна содержать объект")
            if action in ("new", "recover_next"):
                if match is UNOBSERVED:
                    uid = self._observed_uid
                    if action == "new" and uid is None:
                        uid = self.data.get("last_uid")
                    entry = self.data["matches"].get(uid, {})
                    phase = 'ended' if entry.get("final") else 'playing' if uid else 'idle'
                else:
                    uid, phase = match or (None, 'idle')
            if action == "new":
                title = str(payload.get("title") or "Минибатл").strip()[:120]
                previous_id = None
                excluded = uid if phase in ('playing', 'ended', 'demo', 'demo_post') else None
                if self.data["status"] != "finished" and excluded and not self.data.get("recovery_pending"):
                    previous_id = self.data["id"]
                self._new(title, excluded, phase == 'playing', previous_id, supersedes=self.data["id"])
            elif action in ("break", "resume"):
                if self.data["status"] == "finished":
                    raise ValueError("Минибатл завершён. Создайте новый.")
                self.data["status"] = "break" if action == "break" else "active"
                self._save()
            elif action == "recover_next":
                if self.data["status"] == "finished":
                    raise ValueError("Минибатл завершён. Создайте новый.")
                if self.data.get("recovery_pending"):
                    self.data["recovery_pending"] = False
                    self.data["excluded_uid"] = uid if phase in ('playing', 'ended', 'demo', 'demo_post') else None
                    self.data["previous_series_id"] = None
                    self.data["waiting_for_excluded"] = phase == 'playing'
                    self.data.pop("exclude_first_observed", None)
                    self._save()
            elif action == "finish":
                if self.data["status"] != "finished":
                    active_uid = match[0] if isinstance(match, tuple) and match[1] in ("playing", "ended") else None
                    active = self.data["matches"].get(active_uid, {})
                    if active_uid and active_uid != self.data.get("excluded_uid") and not (
                        self.data.get("recovery_pending") or active.get("final") or active.get("interrupted")
                    ):
                        self.data["finish_after_uid"] = active_uid
                    else:
                        self._finish()
                    self._save()
            elif action == "swap_controller_teams":
                self.data["initial_sides_swapped"] = not self.data["initial_sides_swapped"]
                self._save()
            elif action == "title":
                title = str(payload.get("title", "")).strip()
                if not title:
                    raise ValueError("Укажите название")
                self.data["title"] = title[:120]
                self._save()
            elif action == 'side_names':
                names = payload.get('names')
                if not isinstance(names, list) or len(names) != 2 or any(not isinstance(name, str) or len(name.strip()) > 80 for name in names):
                    raise ValueError('Укажите два названия команд, до 80 символов каждое')
                self.data['side_names'] = [name.strip() for name in names]
                self._save()
            elif action == "participants":
                mapping = payload.get("participants", payload.get("mapping", {}))
                if not isinstance(mapping, dict):
                    raise ValueError("Участники должны быть словарём PAD → участник")
                result = deepcopy(self.data["participants"])
                for pad, raw in mapping.items():
                    pad = str(int(pad))
                    if not 1 <= int(pad) <= 12:
                        raise ValueError("PAD должен быть от 1 до 12")
                    if isinstance(raw, str):
                        raw = {"name": raw}
                    if isinstance(raw, dict) and not str(raw.get("name", "")).strip():
                        result.pop(pad, None)
                        continue
                    if not isinstance(raw, dict) or not str(raw.get("name", "")).strip():
                        raise ValueError("Укажите имя участника")
                    old = result.get(pad, {})
                    side = raw.get("side", old.get("side"))
                    if side is not None and side not in (1, 2):
                        raise ValueError("Сторона должна быть 1 или 2")
                    result[pad] = {"id": str(raw.get("id") or old.get("id") or uuid4().hex)[:120],
                                   "name": str(raw["name"]).strip()[:80], "side": side,
                                   "name_source": "manual"}
                self.data["participants"] = result
                # Active observations use new explicit mapping; finalized history stays intact.
                for match in self.data["matches"].values():
                    if not match["final"] and not match.get("interrupted"):
                        match["bindings"] = deepcopy(result)
                self._save()
            else:
                raise ValueError("Неизвестная команда минибатла")
            return self.snapshot()

    def snapshot(self):
        with self.lock:
            pairs = ("wins", "goals", "passes", "possession_seconds", "possession",
                     "shots", "on_target", "saves", "interceptions", "losses",
                     "takeaways", "recoveries")
            totals = {key: [0, 0] for key in pairs}
            totals.update(matches=0, completed=0, current=0, draws=0,
                          interrupted=0, free_seconds=0,
                          pass_attempts=None, pass_accuracy=None)
            players, matches = {}, []
            environment = {"super_detections": 0, "super_events": [], "weather_seconds": {},
                           "ball_seconds": {}, "lightning": 0, "tornadoes": 0}
            completed_goals = [0, 0]
            territory_sum = [{"own": 0, "center": 0, "opponent": 0} for _ in range(2)]
            territory_weights = [0, 0]
            opponent_half_sum = [0, 0]
            half_weights = [0, 0]
            for uid, entry in self.data["matches"].items():
                report, final = entry["report"], entry["final"]
                swapped = bool(entry.get("sides_swapped"))
                side_order = (2, 1) if swapped else (1, 2)
                score = report.get("счёт") or {}
                raw_goals = [_number(score.get(f"команда_{side}", 0)) for side in (1, 2)]
                goals = [raw_goals[side - 1] for side in side_order]
                names = (report.get("команды") or {}).get("имена") or ["Сторона 1", "Сторона 2"]
                matches.append({"uid": uid, "number": report.get("матч_номер", len(matches) + 1),
                    "teams": names, "score": raw_goals, "final": final, "sides_swapped": swapped,
                    "duration": _number(report.get("длительность_сек")),
                    "partial": bool(entry.get("interrupted") or report.get("неполный", False)),
                    "interrupted": bool(entry.get("interrupted")),
                    "archive": report.get("архив_папка")})
                totals["matches"] += 1
                totals["completed" if final else "interrupted" if entry.get("interrupted") else "current"] += 1
                if final:
                    for index in range(2):
                        completed_goals[index] += goals[index]
                    if goals[0] == goals[1]:
                        totals["draws"] += 1
                    else:
                        totals["wins"][0 if goals[0] > goals[1] else 1] += 1
                events = report.get("события") or {}
                ball = report.get("мяч") or {}
                environment["super_detections"] += _number(ball.get("суперов"))
                for event in ball.get("суперы") or []:
                    environment["super_events"].append({"match_uid": uid,
                        "match_number": report.get("матч_номер"), "time": event.get("т"),
                        "name": event.get("название", "Неизвестный супер"),
                        "number": event.get("номер"), "subtype": event.get("подтип")})
                for weather in (report.get("погода") or {}).get("по_значениям") or []:
                    name = str(weather.get("погода") or "Неизвестно")
                    environment["weather_seconds"][name] = environment["weather_seconds"].get(name, 0) + _number(weather.get("время_сек"))
                for item in ball.get("по_времени") or []:
                    name = str(item.get("состояние") or "Неизвестно")
                    environment["ball_seconds"][name] = environment["ball_seconds"].get(name, 0) + _number(item.get("секунд"))
                effects = report.get("погодные_эффекты") or {}
                environment["lightning"] += _number(effects.get("молний"))
                environment["tornadoes"] += _number(effects.get("смерчей"))
                possession = report.get("владение") or {}
                totals["free_seconds"] += _number((possession.get("секунды") or {}).get("0"))
                territory = report.get("территория") or {}
                # This tracker version writes seconds into the territory grid.
                # Legacy frame-count grids must not supply a time weight.
                grid = territory.get("сетка")
                weight = (sum(_number(cell) for row in grid for cell in row)
                          if isinstance(grid, list) and all(isinstance(row, list) for row in grid)
                          and territory.get("единица_сетки") == "секунды наблюдения" else 0)
                for index, side in enumerate(side_order):
                    thirds = (territory.get("трети_по_сторонам") or {}).get(str(side))
                    if weight > 0 and isinstance(thirds, dict) and all(key in thirds for key in ("своя", "центр", "чужая")):
                        for key, source in (("own", "своя"), ("center", "центр"), ("opponent", "чужая")):
                            territory_sum[index][key] += weight * _number(thirds[source])
                        territory_weights[index] += weight
                    halves = (territory.get("половины") or {}).get(str(side))
                    if weight > 0 and isinstance(halves, dict) and "чужая" in halves:
                        opponent_half_sum[index] += weight * _number(halves["чужая"])
                        half_weights[index] += weight
                for index, side in enumerate(side_order):
                    totals["goals"][index] += goals[index]
                    totals["possession_seconds"][index] += _number(possession.get(f"секунды_команда_{side}", (possession.get("секунды") or {}).get(str(side))))
                    for output, source in (("passes", "пасы"), ("shots", "удары"),
                        ("on_target", "удары_в_створ"), ("saves", "сейвы"), ("interceptions", "перехваты"),
                        ("takeaways", "отборы"), ("recoveries", "подборы")):
                        totals[output][index] += _number((events.get(source) or {}).get(str(side)))
                seen = set()
                # Per-player interceptions are derived from event recipients, not tackles.
                interceptions, takeaways = {}, {}
                for event in report.get("смены_владения") or []:
                    if event.get("тип") == "перехват":
                        pad = str(event.get("пад"))
                        interceptions[pad] = interceptions.get(pad, 0) + 1
                    elif event.get("тип") == "отбор":
                        pad = str(event.get("пад"))
                        takeaways[pad] = takeaways.get(pad, 0) + 1
                for player in report.get("игроки") or []:
                    side = player.get("команда")
                    if side not in (1, 2):
                        continue
                    if swapped:
                        side = 3 - side
                    pad = str(player.get("пад", "?"))
                    binding = entry.get("bindings", {}).get(pad, {})
                    identity = binding.get("id") or f"unknown-side-{side}-pad-{pad}"
                    # Keep sides separate if an explicit participant changes sides.
                    key = (identity, side)
                    result = players.setdefault(key, {"id": identity, "name": binding.get("name") or f"PAD {pad} (не назначен)",
                        "side": side, "pads": [], "matches": 0, "goals": 0, "own_goals": 0, "assists": 0,
                        "passes": 0, "pass_attempts": None, "pass_accuracy": None,
                        "interceptions": 0, "takeaways": 0, "receptions": 0,
                        "shots": None, "losses": 0, "possession_seconds": 0})
                    if pad not in result["pads"]:
                        result["pads"].append(pad)
                    if key not in seen:
                        result["matches"] += 1
                        seen.add(key)
                    for output, source in (("goals", "голы"), ("own_goals", "автоголы"), ("passes", "пасы"),
                                           ("losses", "потери"), ("receptions", "приёмы"), ("possession_seconds", "владение_сек")):
                        result[output] += _number(player.get(source))
                    result["interceptions"] += interceptions.get(pad, 0)
                    result["takeaways"] += takeaways.get(pad, 0)
                    if player.get("удары") is not None:
                        result["shots"] = (result["shots"] or 0) + _number(player["удары"])
                    else:
                        result["_shots_incomplete"] = True
                    # Assists are represented on goal events when available.
                    result["assists"] += sum(1 for goal in report.get("голы") or []
                        if str(goal.get("ассистент")) == pad)
                    totals["losses"][side - 1] += _number(player.get("потери"))
            duration = sum(totals["possession_seconds"])
            totals["possession"] = [round(100 * x / duration, 1) if duration else 0
                                      for x in totals["possession_seconds"]]
            totals["conversion"] = [round(100 * totals["goals"][i] / totals["shots"][i], 1)
                                     if totals["shots"][i] else None for i in range(2)]
            totals["shot_accuracy"] = [round(100 * totals["on_target"][i] / totals["shots"][i], 1)
                                        if totals["shots"][i] else None for i in range(2)]
            totals["goals_per_completed_match"] = [round(g / totals["completed"], 2)
                if totals["completed"] else None for g in completed_goals]
            totals["territory"] = [{key: round(value / territory_weights[i], 1)
                for key, value in values.items()} if territory_weights[i] else None
                for i, values in enumerate(territory_sum)]
            totals["territory_seconds"] = territory_weights
            totals["opponent_half"] = [round(value / half_weights[i], 1) if half_weights[i] else None
                                       for i, value in enumerate(opponent_half_sum)]
            totals["opponent_half_seconds"] = [round(value / 100, 3) if half_weights[i] else None
                for i, value in enumerate(opponent_half_sum)]
            player_list = sorted(players.values(), key=lambda p: (-p["goals"], -p["passes"], p["name"]))
            for player in player_list:
                if player.pop("_shots_incomplete", False):
                    player["shots"] = None
            facts = []
            if totals["passes"] != [0, 0]:
                facts.append(f"За минибатл выполнено {int(sum(totals['passes']))} успешных передач. Попытки отдельно пока не распознаются.")
            for metric, label, threshold in (("goals", "голам", 1), ("passes", "успешным передачам", 10),
                                             ("interceptions", "перехватам", 3), ("takeaways", "отборам", 3),
                                             ("assists", "голевым передачам", 2)):
                best = max((p[metric] for p in player_list), default=0)
                leaders = [p["name"] for p in player_list if p[metric] == best]
                if best >= threshold:
                    facts.append(f"Лидеры по {label}: {', '.join(leaders)} — {int(best)}.")
            completed = [m for m in matches if m["final"]]
            if completed:
                biggest = max(abs(m["score"][0] - m["score"][1]) for m in completed)
                facts.append(f"Максимальная разница счёта в завершённых матчах — {int(biggest)}.")
                facts.append(f"В завершённых матчах забито {int(sum(completed_goals))} мячей: в среднем {sum(completed_goals) / len(completed):.1f} за матч.")
            for side in range(2):
                if totals["shots"][side] >= 5:
                    facts.append(f"Сторона {side + 1}: {int(totals['on_target'][side])} из {int(totals['shots'][side])} ударов в створ ({totals['shot_accuracy'][side]}%, оценка трекера).")
            return {"id": self.data["id"], "title": self.data["title"], "status": self.data["status"],
                "created_at": self.data["created_at"], "updated_at": self.data["updated_at"],
                "finished_at": self.data["finished_at"], "finishing": bool(self.data.get("finish_after_uid")),
                "matches": matches, "totals": totals,
                "players": player_list, "facts": facts, "participants": deepcopy(self.data["participants"]),
                "environment": environment,
                "rotation": self._rotation(),
                "side_names": deepcopy(self.data.get('side_names', ['', ''])),
                "pass_note": "Учитываются успешные передачи. Число попыток и точность пока недоступны.",
                "coverage_note": ("Есть прерванные наблюдения: их статистика сохранена отдельно. Продолжение той же игры после перезапуска пропускается, чтобы не считать её дважды."
                                  if totals["interrupted"] else "Считается только наблюдаемая часть матчей. Позднее подключение не восстанавливает пропущенные события."),
                "recovery_pending": bool(self.data.get("recovery_pending")),
                "recovery_note": ("Предыдущая запись прервалась. Возобновите запись до начала матча, чтобы он вошёл в серию. Если игра уже идёт, трекер продолжит запись со следующей."
                                  if self.data.get("recovery_pending") else None),
                "waiting_for_next_match": bool(self.data.get("waiting_for_excluded", self.data.get("excluded_uid")
                    and self.data.get("last_uid") in (None, self.data["excluded_uid"])))}
