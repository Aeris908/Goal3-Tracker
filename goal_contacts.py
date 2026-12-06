"""Goal attribution from observed contacts, independent of roster changes."""
from collections import deque
from math import hypot, isfinite


class GoalContacts:
    MAX_GAP = .5
    MAX_SAME_ACTOR_GAP = .75
    WINDOW = 8.0

    def __init__(self):
        self.samples = deque(maxlen=16)
        self.last = None
        self.blocked = False
        self.observed_at = None

    def reset(self):
        self.samples.clear()
        self.last = None
        self.blocked = False
        self.observed_at = None

    def observe(self, ram, frame, t, pad_for, active):
        if self.observed_at is not None and not 0 < t - self.observed_at <= self.MAX_GAP:
            self.samples.clear()
            # A brief missed poll is not evidence of a new touch. Retain an
            # already confirmed actor only if RAM still names that same actor.
            # Never bridge the gap to infer a NEW contact/velocity impulse.
            same_actor = (self.last is not None and not self.blocked
                and ram[0x04D6] == self.last['slot'] * 2 + self.last['team'] - 1
                and 0 < t - self.observed_at <= self.MAX_SAME_ACTOR_GAP)
            if not same_actor:
                self.last = None
                self.blocked = True
        self.observed_at = t
        if not active or not frame or len(frame.get('игроки', [])) != 12 or not frame.get('мяч'):
            self.samples.clear()
            if active:
                self.blocked = True
            return
        ball = frame['мяч']
        actor = ram[0x04D6]
        vx = int.from_bytes(bytes((ram[0x03F4], ram[0x0402])), 'little', signed=True) / 256
        vy = int.from_bytes(bytes((ram[0x0410], ram[0x041E])), 'little', signed=True) / 256
        near = False
        if actor < 12:
            player = frame['игроки'][actor]
            values = [player.get(k) for k in ('x', 'y', 'z')] + [ball.get(k) for k in ('x', 'y', 'z')]
            if all(isinstance(v, (int, float)) and isfinite(v) for v in values):
                near = hypot(player['x'] - ball['x'], player['y'] - ball['y']) <= 32 and abs(player['z'] - ball['z']) <= 64
        team = actor % 2 + 1
        owner = 1 if ram[0x052A] & 128 else 2 if ram[0x052B] & 128 else 0
        sample = dict(t=t, actor=actor, near=near, vx=vx, vy=vy,
                      pad=pad_for(team, actor // 2) if actor < 12 else None)
        recent = [s for s in self.samples if 0 < t - s['t'] <= .2]
        # A free-ball actor must also have a nearby change of ball velocity.
        # The impulse may precede or follow the actor change by a few polls.
        impulse = any(hypot(vx - s['vx'], vy - s['vy']) >= 1 for s in recent)
        changed = any(s['actor'] != actor for s in recent)
        contacts = [s for s in recent + [sample] if s['actor'] == actor and s['near']]
        controlled = near and owner == team
        confirmed = controlled or (bool(contacts) and impulse and changed)
        if confirmed:
            contact = sample if controlled else contacts[-1]
            self.last = dict(t=contact['t'], team=team, slot=actor // 2, pad=contact['pad'],
                             method='владение $04D6' if controlled else 'контакт $04D6 + скорость')
            self.blocked = False
        elif changed and (self.last is None or actor != self.last['slot'] * 2 + self.last['team'] - 1):
            # A possible later touch must not silently resurrect an older shooter.
            self.blocked = True
        self.samples.append(sample)

    def author(self, t):
        if not self.last or self.blocked or not 0 <= t - self.last['t'] <= self.WINDOW:
            return None
        return dict(self.last)
