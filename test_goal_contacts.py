import goal4
from goal_contacts import GoalContacts


def sample(actor=0, owner=1, vx=0, near=True):
    ram = bytearray(8192)
    ram[0x04D6] = actor
    if owner:
        ram[0x0529 + owner] = 128
    speed = int(vx * 256).to_bytes(2, 'little', signed=True)
    ram[0x03F4], ram[0x0402] = speed
    players = [dict(x=200., y=0., z=0.) for _ in range(12)]
    if actor < 12 and near:
        players[actor]['x'] = 0.
    return ram, {'игроки': players, 'мяч': dict(x=0., y=0., z=0.)}


def observe(contacts, t, **kwargs):
    ram, frame = sample(**kwargs)
    contacts.observe(ram, frame, t, lambda team, slot: slot * 2 + team, True)


def test_closest_player_cannot_replace_confirmed_shooter():
    contacts = GoalContacts()
    observe(contacts, 1, actor=4)
    observe(contacts, 1.1, actor=4, owner=0, near=False, vx=8)
    assert contacts.author(3)['pad'] == 5


def test_free_contact_requires_velocity_evidence_and_proximity():
    contacts = GoalContacts()
    observe(contacts, 1, actor=0)
    observe(contacts, 1.1, actor=4, owner=0, vx=8)
    assert contacts.author(2)['pad'] == 5
    observe(contacts, 1.2, actor=6, owner=0, vx=8, near=False)
    assert contacts.author(2) is None


def test_impulse_can_follow_actor_change():
    contacts = GoalContacts()
    observe(contacts, 1, actor=0)
    observe(contacts, 1.05, actor=4, owner=0)
    assert contacts.author(1.05) is None
    observe(contacts, 1.1, actor=4, owner=0, vx=8)
    assert contacts.author(2)['pad'] == 5


def test_impulse_after_ball_has_already_left_contact_radius():
    contacts = GoalContacts()
    observe(contacts, 1, actor=11, owner=2)
    observe(contacts, 1.05, actor=2, owner=0)
    observe(contacts, 1.12, actor=2, owner=0, vx=8, near=False)
    assert contacts.author(2)['pad'] == 3
    assert contacts.author(2)['t'] == 1.05


def test_gap_expiry_and_missing_wram_do_not_reuse_old_shooter():
    contacts = GoalContacts()
    observe(contacts, 1, actor=4)
    assert contacts.author(10) is None
    observe(contacts, 2, actor=4, owner=0, near=False)
    assert contacts.author(2) is None
    observe(contacts, 2.1, actor=4)
    contacts.observe(bytearray(8192), None, 2.2, lambda *args: 5, True)
    assert contacts.author(2.2) is None
    observe(contacts, 2.3, actor=4)
    contacts.observe(bytearray(8192), None, 4, lambda *args: 5, False)
    assert contacts.author(4) is None


def test_brief_gap_preserves_known_actor_but_never_infers_new_contact():
    contacts = GoalContacts()
    observe(contacts, 1, actor=1, owner=2)
    observe(contacts, 1.515, actor=1, owner=0, near=False)
    assert contacts.author(1.6)['pad'] == 2
    observe(contacts, 2.03, actor=3, owner=0, near=False)
    assert contacts.author(2.1) is None


def test_own_goal_is_not_credited_to_attacking_team_player():
    state = goal4.СостояниеМатча()
    ram, frame = sample(actor=8, owner=1)
    state.goal_contacts.observe(ram, frame, 1, lambda *args: 9, True)
    state._записать_гол(2, 2)
    goal = state.голы[-1]
    assert goal['автогол'] is True
    assert goal['команда'] == 2
    assert goal['команда_автора'] == 1
    assert goal['пад_автора'] == 9
    assert state.игроки[1][4].автоголы == 1
    assert sum(p.голы for team in state.игроки.values() for p in team) == 0
    assert state.сводка()['голы_по_падам']['9'] == 0
    assert state.goal_contacts.author(2) is None


def test_pad_is_frozen_at_contact_and_nearest_fallback_is_removed():
    state = goal4.СостояниеМатча()
    ram, frame = sample(actor=4)
    state.goal_contacts.observe(ram, frame, 1, lambda *args: 5, True)
    state.составы_переставлены = True
    state._записать_гол(1, 2)
    assert state.голы[-1]['пад_автора'] == 5
    state._история.append((2.5, 1, 0, 0))
    state._записать_гол(1, 3)
    assert state.голы[-1]['пад_автора'] is None


def test_recorded_goal_to_zero_two_belongs_to_pad_five():
    import json
    from pathlib import Path
    from telemetry import FrameDecoder
    state = goal4.СостояниеМатча()
    state.составы_переставлены = True
    decoder = FrameDecoder()
    path = Path(__file__).parent / 'tests/fixtures/goal_pad5_reported_pad1.jsonl'
    for line in path.read_text(encoding='utf-8').splitlines():
        ram, wram, stamp = decoder.decode(json.loads(line))
        state.обработать(ram, stamp, wram)
    goal = state.голы[-1]
    assert goal['счёт_после'] == [0, 2]
    assert goal['пад_автора'] == 5
    assert goal['автогол'] is False
    assert state.сводка()['голы_по_падам']['5'] == 1
    assert state.сводка()['голы_по_падам']['1'] == 0


def test_multiple_goals_between_samples_do_not_share_one_author():
    state = goal4.СостояниеМатча()
    state.счёт_известен = True
    state.счёт = (0, 0)
    ram, frame = sample(actor=4)
    state.goal_contacts.observe(ram, frame, 1, lambda *args: 5, True)
    state._проверить_голы((2, 0), 2)
    assert state.счёт == (2, 0)
    assert len(state.голы) == 2
    assert all(g['пад_автора'] is None for g in state.голы)


def test_recorded_first_goal_uses_contact_before_ball_acceleration():
    import json
    from pathlib import Path
    from telemetry import FrameDecoder
    state = goal4.СостояниеМатча()
    decoder = FrameDecoder()
    path = Path(__file__).parent / 'tests/fixtures/goal_pad5_unattributed_1_0.jsonl'
    for line in path.read_text(encoding='utf-8').splitlines():
        ram, wram, stamp = decoder.decode(json.loads(line))
        state.обработать(ram, stamp, wram)
    goal = state.голы[-1]
    assert goal['счёт_после'] == [1, 0]
    assert goal['пад_автора'] == 5
    assert goal['автогол'] is False


def test_recorded_pad_two_goal_survives_515ms_poll_gap():
    import json
    from pathlib import Path
    from telemetry import FrameDecoder
    state = goal4.СостояниеМатча()
    decoder = FrameDecoder()
    path = Path(__file__).parent / 'tests/fixtures/goal_pad2_gap_1_3.jsonl'
    for line in path.read_text(encoding='utf-8').splitlines():
        ram, wram, stamp = decoder.decode(json.loads(line))
        state.обработать(ram, stamp, wram)
    goal = state.голы[-1]
    assert goal['счёт_после'] == [1, 3]
    assert goal['пад_автора'] == 2
    assert goal['автогол'] is False


def _celebration_frames():
    import json
    from pathlib import Path
    from telemetry import FrameDecoder
    decoder = FrameDecoder()
    path = Path(__file__).parent / 'tests/fixtures/goal_pad2_celebration_2_3.jsonl'
    return [decoder.decode(json.loads(line)) for line in path.read_text(encoding='utf-8').splitlines()]


def test_single_celebration_sample_uses_frozen_scorer_not_current_actor():
    frames = _celebration_frames()
    before = next(f for f in frames if f[0][0x005C] != 0x42)
    ram, wram, t = next(f for f in frames if f[0][0x005C] == 0x42)
    state = goal4.СостояниеМатча()
    state.обработать(*[before[0], before[2], before[1]])
    state.goal_contacts.reset()
    changed = bytearray(ram)
    changed[0x04D6] = 0  # A temporary current actor must not replace the goal latch.
    state.обработать(changed, t, wram)
    goal = state.голы[-1]
    assert goal['счёт_после'] == [2, 3]
    assert goal['пад_автора'] == 2
    assert goal['способ_автора'] == 'пробежка ROM $0796'


def test_latch_is_not_used_outside_goal_phase_or_with_invalid_object():
    frames = _celebration_frames()
    before = next(f for f in frames if f[0][0x005C] != 0x42)
    ram, wram, t = next(f for f in frames if f[0][0x005C] == 0x42)
    for phase, actor in [(0, 1), (0x42, 255)]:
        state = goal4.СостояниеМатча()
        state.обработать(before[0], before[2], before[1])
        state.goal_contacts.reset()
        changed = bytearray(ram)
        changed[0x005C] = phase
        changed[0x0796] = actor
        state.обработать(changed, t, wram)
        assert state.голы[-1]['пад_автора'] is None
