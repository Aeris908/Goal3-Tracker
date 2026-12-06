"""Standalone exact replay and spatial heatmaps; no server or CDN required."""
from __future__ import annotations

import json
from pathlib import Path
import positions


def replay_html(report):
    payload = json.dumps({"frames": report.get("кадры_реплея", []),
                          "events": report.get("ход_матча", []),
                          "spatial": report.get("пространство", {}),
                          "teams": report.get("команды", {}).get("имена", []),
                          "netplay": report.get("netplay")}, ensure_ascii=False).replace("<", "\\u003c").replace("&", "\\u0026")
    page = positions.точная_карта_html()
    page = page.replace('Goal 4 Tracker — точные позиции', 'Goal 4 Tracker — повтор матча')
    controls = '''<section class="details replay-controls" aria-label="Управление реплеем">
<h2>Разбор матча</h2><p id="replay-score"></p>
<button id="play" class="md-action" type="button">Воспроизвести</button>
<label>Скорость <select id="speed" class="md-field"><option>0.5</option><option selected>1</option><option>2</option><option>4</option></select>×</label>
<label class="seek-control">Время <input id="seek" type="range" min="0" step="0.01" value="0" style="width:100%"></label>
<label>Эпизод <select id="events" class="md-field"><option value="">Выберите гол или удар</option></select></label>
<p><label>Теплокарта и траектория <select id="heat" class="md-field"><option value="">Выключены</option><option value="12">Мяч</option></select></label></p>
<p id="replay-info" role="status"></p><p>Теплокарта: весь матч, секунды наблюдения. Траектория: последние 5 секунд.
Дистанция в единицах игры; границы разметки и прогноз створа — оценка.</p>
</section>'''
    page = page.replace('<div class="telemetry">', controls + '<div class="telemetry">')
    # Keep the live renderer/validation, replace its transport with the offline clock.
    page = page.replace("if (Date.now() - lastUpdated > STALE_MS)", "if (false)")
    start = page.index("async function poll()")
    end = page.index("})();", start)
    script = r'''
const data = __PAYLOAD__;
const frames = data.frames;
const seek = byId('seek'), play = byId('play'), speed = byId('speed');
const events = byId('events'), heat = byId('heat');
const overlay = el('g', {'pointer-events':'none'}); layer.before(overlay);
let playing = false, cursor = 0, lastTick = performance.now();
const duration = frames.length ? frames[frames.length - 1]['т'] : 0;
seek.max = duration;
for (const e of data.events.filter(e => ['гол','удар','сейв'].includes(e['тип']))) {
  const o = document.createElement('option'); o.value = Math.max(0, e['т'] - 2);
  o.textContent = `${Number(e['т']).toFixed(1)} с · ${e['тип']} · ${e['текст'] || ''}`; events.append(o);
}
for (let i=0;i<12;i++) {
  const o=document.createElement('option');o.value=i;o.textContent=`Команда ${i%2+1} · слот ${Math.floor(i/2)}`;heat.append(o);
}
function drawOverlay(index) {
  overlay.replaceChildren();
  if (heat.value === '') return;
  const id=Number(heat.value), spatial=data.spatial, p=spatial['границы'];
  const grid=spatial['теплокарты']?.[id];
  if (grid && p) {
    const max=Math.max(0,...grid.flat()), h=(p.bottom-p.top)/grid.length, w=(p.right-p.left)/grid[0].length;
    grid.forEach((row,y)=>row.forEach((v,x)=>{if(v>0)overlay.append(el('rect',{
      x:p.left+x*w,y:p.top+y*h,width:w,height:h,fill:'#ffb454',opacity:.65*v/max}));}));
  }
  let points=[];
  function segment(){if(points.length>1)overlay.append(el('polyline',{points:points.join(' '),fill:'none',stroke:'#ffdf80','stroke-width':2}));points=[];}
  for(let j=index;j>=0&&frames[j]['т']>=cursor-5;j--){
    const f=frames[j], q=id===12?f['мяч']:f['игроки']?.find(p=>p['объект']===id);
    if(!f['доступна']||!q){segment();continue;}points.push(`${q.x},${q.y}`);
  }segment();
}
function render() {
  if (!frames.length) {unavailable('В этой записи нет кадров для реплея'); return;}
  let lo=0,hi=frames.length-1;
  while(lo<hi){const mid=Math.ceil((lo+hi)/2);if(frames[mid]['т']<=cursor)lo=mid;else hi=mid-1;}
  const f=frames[lo];
  обновитьКарту({...f,'обновлено':Date.now()/1000,'команды':data.teams});
  if(f['доступна'])text(byId('status'),'Реплей · WRAM · точные координаты');
  const score=f['счёт']||[];text(byId('replay-score'),`${score.join(':')} · тайм ${f['тайм']||'—'} · ${cursor.toFixed(1)} / ${duration.toFixed(1)} с`);
  seek.value=cursor;drawOverlay(lo);
  const id=heat.value;
  text(byId('replay-info'),id!==''?`Дистанция: ${data.spatial['дистанции']?.[id]||0} ед. · кадров вне разметки: ${data.spatial['вне_разметки']?.[id]||0}`:
    'Пробел — воспроизведение/пауза; стрелки на ползунке — перемотка.');
}
function toggle(){playing=!playing;play.textContent=playing?'Пауза':'Воспроизвести';lastTick=performance.now();}
play.onclick=toggle;seek.oninput=()=>{cursor=Number(seek.value);render();};
events.onchange=()=>{if(events.value!==''){cursor=Math.min(duration,Number(events.value));render();}};
heat.onchange=render;
window.addEventListener('keydown',e=>{if(e.code==='Space'&&e.target===document.body){e.preventDefault();toggle();}});
setInterval(()=>{const now=performance.now();if(playing){cursor=Math.min(duration,cursor+(now-lastTick)/1000*Number(speed.value));render();if(cursor>=duration)toggle();}lastTick=now;},33);
render();
'''.replace("__PAYLOAD__", payload)
    return page[:start] + script + page[end:]


def save_artifacts(report, directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / "match_replay.html"
    temporary = target.with_suffix(".html.tmp")
    temporary.write_text(replay_html(report), encoding="utf-8")
    temporary.replace(target)
