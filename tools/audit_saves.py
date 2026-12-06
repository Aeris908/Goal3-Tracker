"""Read-only replay audit of shots/keeper controls in a recorded live series."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import json
from collections import Counter
import goal4
from telemetry import FrameDecoder

def main():
    source = Path(sys.argv[1]) if len(sys.argv)>1 else Path('export/live_validation_31570_25635/match_deltas.jsonl')
    state, decoder = goal4.СостояниеМатча(), FrameDecoder()
    shots, controls, endings, predictions = [], [], [], Counter()
    old_shot = state._учесть_удар
    old_event = state._учет_события
    old_close = state._закрыть_створ
    context = {}
    def shot(vx, t, slots=None):
        before=sum(state.удары.values())
        old_shot(vx,t,slots)
        if sum(state.удары.values())>before:
            direction = 'право' if vx>0 else 'лево'
            prediction = state.пространство.projected_on_target(direction)
            predictions[str(prediction)] += 1
            frame=state.пространство.frame
            shots.append(dict(t=t,match=state.матч_номер,vx=vx,prediction=prediction,
                ball=frame['мяч'] if frame else None,delta=state.пространство.delta,
                sides=dict(state.сторона),keepers={i:state.вратарь(i) for i in (1,2)}))
    def event(kind, team, slot, old_team, old_slot, t, flight):
        if kind=='вратарь забрал':
            controls.append(dict(t=t,match=state.матч_номер,team=team,slot=slot,
                pending=state._створ_ком,exact=state._точный_створ,
                shot_age=t-state._створ_т,flight=flight,
                ball=state.пространство.frame['мяч'] if state.пространство.frame else None))
        return old_event(kind,team,slot,old_team,old_slot,t,flight)
    def close(t,гол=False):
        if state._створ_ком:
            endings.append(dict(t=t,match=state.матч_номер,team=state._створ_ком,exact=state._точный_створ,age=t-state._створ_т,goal=гол))
        return old_close(t,гол)
    state._учесть_удар, state._учет_события, state._закрыть_створ=shot,event,close
    matches=[]
    state.при_завершении_матча=lambda s, why: matches.append(s.отчёт(why,None))
    stamps=[]
    for line in source.open(encoding='utf-8'):
        record=json.loads(line)
        ram,wram,t=decoder.decode(record)
        stamps.append(t)
        state.обработать(ram,t,wram)
    matches.append(state.отчёт('audit',None))
    result=dict(source=str(source),frames=len(stamps),start=stamps[0],end=stamps[-1],
        predictions=dict(predictions),shots=shots,keeper_controls=controls,pending_endings=endings,
        matches=[dict(number=r['матч_номер'],score=r['счёт'],events={k:r['события'][k] for k in ('удары','удары_в_створ','сейвы')},keepers=r['вратари']) for r in matches])
    output=Path('export/saves_audit.json')
    output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k not in ('shots','keeper_controls','pending_endings')},ensure_ascii=False,indent=2))
    print('keeper controls',len(controls),'pending endings',len(endings),'output',output)

if __name__=='__main__':
    main()
