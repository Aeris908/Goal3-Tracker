#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Сборка анимированной карты-реплея из дельт ОЗУ.

Позиции (подтверждены как гладкие координаты):
  мяч:   $0670 (X), $0671 (Y)
  игроки: A $0668/$0669, B $066A/$066B, C $066C/$066D, D $066E/$066F
  владелец: $0674 (слот = value//2)

Выход: export/map_replay.html — самодостаточная страница с анимацией.
"""

from __future__ import annotations

import json
from pathlib import Path

from material_ui import material_style

T = "\u0442"
D = "\u0434"
КОРЕНЬ = Path(__file__).resolve().parent

ПАРЫ = [(0x668, 0x669), (0x66A, 0x66B), (0x66C, 0x66D), (0x66E, 0x66F)]
МЯЧ = (0x670, 0x671)
ВЛАДЕЛЕЦ = 0x0674


def извлечь(путь: Path, шаг: int = 2):
    mem = bytearray(0x2000)
    кадры = []
    i = 0
    for строка in путь.read_text(encoding="utf-8").splitlines():
        з = json.loads(строка)
        for k, v in з[D].items():
            mem[int(k, 16)] = v
        i += 1
        if i % шаг:
            continue
        t = round(з[T], 2)
        o = mem[ВЛАДЕЛЕЦ] // 2
        строка_данных = [t, o, mem[МЯЧ[0]], mem[МЯЧ[1]]]
        for ax, ay in ПАРЫ:
            строка_данных += [mem[ax], mem[ay]]
        кадры.append(строка_данных)
    return кадры


def html(кадры) -> str:
    данные = json.dumps(кадры, separators=(",", ":"))
    return """<!DOCTYPE html>
<html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Карта-реплей матча</title>
<style>
  body{margin:0;background:#0f1419;color:#e6e6e6;font-family:system-ui,sans-serif;display:flex;flex-direction:column;align-items:center;padding:16px}
  h1{font-size:15px;font-weight:500;margin:0 0 8px}
  #wrap{position:relative}
  canvas{background:#1b4332;border-radius:8px;display:block}
  .hud{display:flex;gap:12px;align-items:center;flex-wrap:wrap;margin-top:10px;font-size:14px}
  button{background:#2d6a4f;color:#fff;border:0;border-radius:6px;padding:6px 12px;font-size:13px;cursor:pointer}
  button:hover{background:#40916c}
  input[type=range]{width:260px}
  .dot{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:4px;vertical-align:middle}
</style>__MATERIAL_STYLE__</head><body class="material-page">
<h1>Карта-реплей: мяч и 4 отслеживаемых игрока</h1>
<div id="wrap"><canvas id="c" width="520" height="520"></canvas></div>
<div class="hud">
  <button id="play" class="md-action" type="button">Пауза</button>
  <input id="scrub" class="map-scrub" type="range" min="0" max="0" value="0" aria-label="Время повтора">
  <span id="time">0.0 с</span>
  <span id="score"></span>
</div>
<div class="hud" style="color:var(--dim)">
  <span><i class="dot" style="background:#ffd166"></i>мяч</span>
  <span><i class="dot" style="background:#4cc9f0"></i>A</span>
  <span><i class="dot" style="background:#4361ee"></i>B</span>
  <span><i class="dot" style="background:#f72585"></i>C</span>
  <span><i class="dot" style="background:#ff7b00"></i>D</span>
  <span id="owner"></span>
</div>
<script>
const D = __DATA__;
const N = D.length;
const cv = document.getElementById('c'), ctx = cv.getContext('2d');
const W = cv.width, H = cv.height, PAD = 20;
function sx(x){ return PAD + (x/255)*(W-2*PAD); }
function sy(y){ return PAD + (y/255)*(H-2*PAD); }
function pitch(){
  ctx.clearRect(0,0,W,H);
  ctx.fillStyle='#1b4332'; ctx.fillRect(0,0,W,H);
  ctx.strokeStyle='rgba(255,255,255,.35)'; ctx.lineWidth=1.5;
  ctx.strokeRect(PAD,PAD,W-2*PAD,H-2*PAD);
  ctx.beginPath(); ctx.moveTo(W/2,PAD); ctx.lineTo(W/2,H-PAD); ctx.stroke();
  ctx.beginPath(); ctx.arc(W/2,H/2,42,0,7); ctx.stroke();
}
function dot(x,y,color,r){
  ctx.beginPath(); ctx.arc(sx(x),sy(y),r,0,7); ctx.fillStyle=color; ctx.fill();
  ctx.lineWidth=1.5; ctx.strokeStyle='rgba(0,0,0,.5)'; ctx.stroke();
}
let idx=0, playing=true, last=0, acc=0;
const SPEED=1; // 1x = 10 кадров/с
function draw(){
  const f=D[idx];
  pitch();
  dot(f[2],f[3],'#ffd166',5);
  const cols=['#4cc9f0','#4361ee','#f72585','#ff7b00'];
  for(let i=0;i<4;i++){ dot(f[4+i*2], f[5+i*2], cols[i], 4); }
  document.getElementById('time').textContent = f[0].toFixed(1)+' с';
  document.getElementById('owner').textContent = 'владелец: слот '+f[1];
  document.getElementById('scrub').value = idx;
}
function loop(ts){
  if(!last) last=ts;
  const dt=(ts-last)/1000; last=ts;
  if(playing){ acc+=dt*10*SPEED; while(acc>=1){ acc-=1; idx=(idx+1)%N; } }
  draw();
  requestAnimationFrame(loop);
}
const sc=document.getElementById('scrub'); sc.max=N-1;
sc.addEventListener('input',()=>{ idx=+sc.value; });
document.getElementById('play').addEventListener('click',e=>{ playing=!playing; e.target.textContent=playing?'Пауза':'Играть'; });
requestAnimationFrame(loop);
</script></body></html>""".replace("__MATERIAL_STYLE__", material_style()).replace("__DATA__", данные)


def main() -> int:
    исходник = КОРЕНЬ / "export" / "ram_deltas_10-0.jsonl"
    if not исходник.is_file():
        print(f"Нет файла дельт: {исходник}")
        return 1
    кадры = извлечь(исходник)
    выход = КОРЕНЬ / "export" / "map_replay.html"
    выход.write_text(html(кадры), encoding="utf-8")
    print(f"Записан {выход} ({выход.stat().st_size/1024:.0f} КБ), кадров {len(кадры)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
