(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const viewParams = new URLSearchParams(location.search);
  if(viewParams.get('dock')) document.title = `Goal 4 [${viewParams.get('dock')}]`;
  const showcase = viewParams.get('showcase') === '1';
  const obsPage = location.pathname === '/obs';
  const output = obsPage || showcase || viewParams.get('output') === '1';
  const layout = viewParams.get('layout') || (obsPage ? 'full-game' : 'frame');
  const fullGame = output && (showcase || layout === 'full-game');
  const stream = output || viewParams.get('view') === 'stream';
  function fitScene() { document.documentElement.style.setProperty('--scene-scale', String(Math.min(innerWidth / 1920, innerHeight / 1080))); }
  fitScene();
  window.addEventListener('resize', fitScene);
  $('scene-fullscreen').addEventListener('click',async()=>{
    try {
      if(document.fullscreenElement) await document.exitFullscreen();
      else await document.documentElement.requestFullscreen();
    } catch(failure) { error(`Не удалось развернуть сцену: ${failure.message}`); }
  });
  document.addEventListener('fullscreenchange',()=>{
    document.body.classList.toggle('scene-is-fullscreen',!!document.fullscreenElement);
    $('scene-fullscreen').textContent = document.fullscreenElement ? 'Оконный режим' : 'На весь экран';
    fitScene();
  });
  document.body.classList.toggle('stream-mode', stream);
  document.body.classList.toggle('obs-mode', output || viewParams.get('obs') === '1');
  document.body.classList.toggle('broadcast-output', output);
  document.body.classList.toggle('full-game-output', fullGame);
  document.body.classList.toggle('side-panel-output', output && !fullGame);
  document.body.classList.toggle('chat-output', output && !fullGame && viewParams.get('chat') === '1');
  document.body.classList.toggle('showcase-mode', showcase);
  document.documentElement.classList.toggle('showcase-page', showcase);
  if(output) document.querySelector('main').inert = true;
  $('stream-options').onclick = () => {
    const open = $('stream-options').getAttribute('aria-expanded') !== 'true';
    $('stream-options').setAttribute('aria-expanded', String(open));
  };
  document.addEventListener('click', event => {
    if(!event.target.closest('.broadcast-toolbar')) $('stream-options').setAttribute('aria-expanded', 'false');
  });
  function updateObsLink() {
    const game = $('obs-layout').value === 'full-game';
    const url = new URL('/obs', location.origin);
    if(!game) url.searchParams.set('layout', 'frame');
    $('obs-url').value = url.href;
    $('obs-chat-setup').hidden = game;
    $('obs-game-placement').textContent = game
      ? 'Добавь «Захват окна» и выбери Mednafen. Если видна зелёная полоса, зажми Alt и потяни левый край источника внутрь. Нажми Ctrl+F, чтобы вписать игру в кадр.'
      : 'Для захвата Mednafen 1024 × 896 задай в OBS обрезку слева на 32 пикселя. Поставь X = 0, Y = 0 и впиши обрезанную игру в область 1195 × 1080 с сохранением пропорций.';
    $('obs-copy-status').textContent = '';
  }
  $('obs-layout').onchange = updateObsLink;
  $('obs-link').onclick = () => {
    updateObsLink();
    $('obs-dialog').showModal();
    $('obs-url').select();
  };
  $('obs-copy').onclick = async () => {
    try {
      await navigator.clipboard.writeText($('obs-url').value);
      $('obs-copy-status').textContent = 'Ссылка скопирована';
    } catch {
      $('obs-url').select();
      $('obs-copy-status').textContent = 'Нажмите Ctrl+C';
    }
  };
  const syncView = () => {
    $('view-toggle').textContent = document.body.classList.contains('stream-mode') ? 'Управление' : 'Рамка стрима';
    $('view-toggle').setAttribute('aria-pressed', String(document.body.classList.contains('stream-mode')));
    $('overlay-toggle').setAttribute('aria-pressed', String(document.body.classList.contains('obs-mode')));
    document.documentElement.classList.toggle('stream-page', document.body.classList.contains('stream-mode'));
    document.documentElement.classList.toggle('obs-page', document.body.classList.contains('obs-mode'));
    if(output) return;
    const url = new URL(location.href);
    url.searchParams.set('view', document.body.classList.contains('stream-mode') ? 'stream' : 'full');
    url.searchParams.set('obs', document.body.classList.contains('obs-mode') ? '1' : '0');
    history.replaceState(null, '', url);
  };
  $('view-toggle').onclick = () => {
    document.body.classList.toggle('stream-mode');
    $('stream-options').setAttribute('aria-expanded', 'false');
    syncView();
    $('stream-options').focus();
  };
  $('overlay-toggle').onclick = () => { document.body.classList.toggle('obs-mode'); syncView(); };
  function hidePanel() {
    const hidden = document.body.classList.toggle('panel-hidden');
    document.documentElement.classList.toggle('panel-hidden-page', hidden);
    $('restore-panel').hidden = !hidden;
  }
  $('hide-panel').onclick = hidePanel;
  $('restore-panel').onclick = hidePanel;
  document.addEventListener('keydown', event => {
    if(event.code === 'Escape') $('stream-options').setAttribute('aria-expanded', 'false');
    if(!output && event.code === 'KeyH' && !event.repeat && !event.ctrlKey && !event.altKey && !event.metaKey && !event.target.closest('input,textarea,select,[contenteditable]') && !document.querySelector('dialog[open]')) { event.preventDefault(); hidePanel(); }
  });
  syncView();
  document.documentElement.classList.add('tracker-page');
  const recapButtons = Array.from(document.querySelectorAll('.recap-tabs [data-recap]'));
  function renderRecapTab(tab) {
    document.body.dataset.recap = tab;
    for (const button of recapButtons) button.setAttribute('aria-pressed', String(button.dataset.recap === tab));
  }
  renderRecapTab('overview');
  for (const button of recapButtons) button.addEventListener('click', () => command('recap_tab', {tab: button.dataset.recap}));
  let state = null, token = '', busy = false, polling = false, expanded = false, stopped = false;
  const number = value => new Intl.NumberFormat('ru-RU', {maximumFractionDigits: 1}).format(Number(value) || 0);
  const pair = (value, fallback = 0) => Array.isArray(value) ? value : [fallback, fallback];
  const text = (id, value) => { $(id).textContent = value; };
  const node = (tag, className, content) => { const element = document.createElement(tag); if(className) element.className = className; if(content !== undefined) element.textContent = content; return element; };
  const minutes = seconds => { const n = Math.max(0, Number(seconds) || 0); return `${Math.floor(n / 60)}:${String(Math.floor(n % 60)).padStart(2, '0')}`; };
  let sideNamesDirty = false;
  for(const id of ['side-name-one','side-name-two']) $(id).addEventListener('input',()=>{sideNamesDirty = true; text('side-names-status','Не сохранено');});
  $('side-names-form').addEventListener('submit',async event=>{
    event.preventDefault();
    const names = [$('side-name-one').value.trim(),$('side-name-two').value.trim()];
    $('save-side-names').disabled = true;
    if(await command('side_names',{names})) {
      if($('side-name-one').value.trim() === names[0] && $('side-name-two').value.trim() === names[1]) {sideNamesDirty = false; text('side-names-status','Сохранено');}
    } else text('side-names-status','Не удалось сохранить');
    $('save-side-names').disabled = false;
  });
  function error(message) { $('error').hidden = !message; $('error').textContent = message || ''; }
  function setBusy(value) {
    busy = value;
    for (const id of ['swap-controller-teams','new','stream-new','finish','break','arena-break','arena-break-main','arena-resume','reconnect','exit','recover-next','stream-recover']) $(id).disabled = value;
    for (const button of recapButtons) button.disabled = value;
  }
  function rosterStat(kind, label, count) {
    const stat = node('b', kind);
    stat.title = `${label}: ${count}`;
    const icon = node('span', 'roster-stat-icon');
    icon.setAttribute('role', 'img');
    icon.setAttribute('aria-label', label);
    stat.append(icon, document.createTextNode(String(count)));
    return stat;
  }
  function renderArena(data) {
    const battle = data.minibattle || {}, totals = battle.totals || {}, live = data.live;
    const nations = live?.['команды']?.['имена'] || [];
    const wins = pair(totals.wins);
    text('arena-wins-one',number(wins[0])); text('arena-wins-two',number(wins[1]));
    const participants = battle.participants || {};
    const sideNames = battle.side_names || ['', ''];
    const seriesNames = [0, 1].map(index => sideNames[index] || `Команда ${index + 1}`);
    const gameNames = [0, 1].map(index => nations[index] || `Команда ${index + 1}`);
    text('air-name-one', seriesNames[0]);
    text('air-name-two', seriesNames[1]);
    document.querySelector('.side-one h3').textContent = sideNames[0] || 'Сторона 1';
    document.querySelector('.side-two h3').textContent = sideNames[1] || 'Сторона 2';
    for(const [index,id] of ['side-name-one','side-name-two'].entries()) {
      if(!sideNamesDirty && document.activeElement !== $(id)) {
        $(id).value = sideNames[index] || '';
      }
    }
    const players = live?.['карта']?.['игроки'] || live?.['игроки'] || [];
    const nameForPad = value => {
      const pad = Number(value);
      if(!Number.isInteger(pad) || pad < 1 || pad > 12) return '';
      const binding = participants[String(pad)];
      const manual = typeof binding === 'string' ? binding : binding?.name_source !== 'auto' ? binding?.name : '';
      return manual || players.find(player => Number(player['пад']) === pad)?.['ник'] || binding?.name || `Игрок ${pad}`;
    };
    const goals = live?.['голы'] || [];
    const lastGoal = goals[goals.length - 1];
    document.querySelector('.arena-last-goal').hidden = !lastGoal;
    const scoringSide = Number(lastGoal?.['команда']);
    const goalTeam = scoringSide === 1 || scoringSide === 2 ? gameNames[scoringSide-1] : '';
    text('last-goal-label',lastGoal ? `${lastGoal['автогол'] ? 'Автогол' : 'Последний гол'}${goalTeam ? ` · ${goalTeam}` : ''}` : 'Последний гол');
    text('last-goal-author',lastGoal ? nameForPad(lastGoal['пад_автора']) || 'Автор не определён' : 'Голов пока нет');
    const goalScore = lastGoal?.['счёт_после'];
    const [goalHome, goalAway] = Array.isArray(goalScore) && goalScore.length === 2 ? goalScore.map(number) : ['—', '—'];
    text('last-goal-score-home', goalHome);
    text('last-goal-score-away', goalAway);
    const assistName = lastGoal && !lastGoal['автогол'] ? nameForPad(lastGoal['ассистент']) : '';
    text('last-goal-assist',!lastGoal ? 'Событие появится по ходу матча' : lastGoal['автогол'] ? 'Мяч в свои ворота' : assistName ? `Передача: ${assistName}` : 'Ассистент не определён');
    const matchLabel = live?.['матч_номер'] ? `Матч ${live['матч_номер']}` : 'Текущий матч';
    text('arena-match-label',live ? matchLabel : 'Ожидание матча');
    const goalsByPad = new Map();
    for(const goal of live?.['голы'] || []) {
      const pad = Number(goal['пад_автора']);
      if(!goal['автогол'] && Number.isInteger(pad) && pad >= 1 && pad <= 12) goalsByPad.set(pad,(goalsByPad.get(pad) || 0) + 1);
    }
    for(const side of [1,2]) {
      const seen = new Set(), rows = [];
      for(const player of [...players].sort((a,b) => Number(a['пад']) - Number(b['пад']))) {
        const pad = Number(player['пад']);
        if(Number(player['команда']) !== side || !Number.isInteger(pad) || pad < 1 || pad > 12 || seen.has(pad) || player['контроллер'] === 'бот') continue;
        seen.add(pad);
        const binding = participants[String(pad)];
        const manualName = typeof binding === 'string' ? binding : binding?.name_source !== 'auto' ? binding?.name : '';
        const name = manualName || player['ник'] || binding?.name ||
          (player['контроллер'] === 'человек' ? `Игрок ${pad}` : '');
        if(!name) continue;
        const item = node('li');
        const label = node('span','roster-name',name);
        const stats = node('span','roster-stats');
        const goals = Number(live?.['голы_по_падам']?.[String(pad)] ?? goalsByPad.get(pad)) || 0;
        if(goals) stats.append(rosterStat('roster-goals', 'Голы', goals));
        const ownGoals = Number(live?.['автоголы_по_падам']?.[String(pad)]) || 0;
        if(ownGoals) stats.append(rosterStat('roster-own-goals', 'Автоголы', ownGoals));
        item.title = `Контроллер ${pad}`;
        item.append(node('small','roster-pad',String(pad)),label,stats); rows.push(item);
      }
      $(`arena-roster-${side === 1 ? 'one' : 'two'}`).replaceChildren(...(rows.length ? rows : [node('li','unassigned',live ? 'Ники не заданы' : 'Ожидание участников')]));
      text(`arena-team-${side === 1 ? 'one' : 'two'}`, gameNames[side-1]);
    }
    const rotation = battle.rotation;
    const nextOrder = rotation && battle.status !== 'finished' ?
      ` · следующий матч: ${rotation.next_swapped ? '2–1' : '1–2'} · до смены ${rotation.remaining}` : '';
    text('arena-series-meta',`Матчей: ${number(totals.completed)} · ничьих: ${number(totals.draws)}${nextOrder}`);
    const hasScore = live && Number(live['кадров']) > 0;
    const homeScore = hasScore ? number(live['счёт']?.['команда_1']) : '—';
    const awayScore = hasScore ? number(live['счёт']?.['команда_2']) : '—';
    text('arena-score-home', homeScore);
    text('arena-score-away', awayScore);
    if(fullGame) {
      document.querySelector('.game-hud').hidden = !hasScore;
      text('game-hud-match',matchLabel);
      text('game-hud-home',gameNames[0]);
      text('game-hud-score-home',homeScore);
      text('game-hud-score-away',awayScore);
      text('game-hud-away',gameNames[1]);
    }
    text('arena-break',battle.status === 'break' ? 'Продолжить' : 'Перерыв');
    $('arena-break').disabled = busy || battle.status === 'finished';
    $('arena-break-main').disabled = busy || battle.status === 'finished';
    $('arena-resume').disabled = busy || battle.status === 'finished';
    text('recap-meta',`${sideNames[0] || 'Сторона 1'} — ${sideNames[1] || 'Сторона 2'} · ${number(totals.completed)} завершённых · ${number(totals.current)} в игре`);
    if(battle.status !== 'break') return;
    text('recap-side-one',sideNames[0] || 'Сторона 1');
    text('recap-side-two',sideNames[1] || 'Сторона 2');
    text('recap-wins-one',number(wins[0]));
    text('recap-wins-two',number(wins[1]));
    text('recap-series-note',Number(totals.completed) ? `Завершено: ${number(totals.completed)} · ничьих: ${number(totals.draws)}` : 'Завершённых матчей пока нет');
    text('recap-coverage',`Показатели за наблюдаемую часть серии${Number(totals.current) ? ' · текущий матч включён' : ''}`);
    const recent = [...(battle.matches || [])].slice(-4).reverse().map(match => {
      const item = node('li');
      const teams = pair(match.teams,'Команда'), score = pair(match.score);
      item.append(node('span','recap-match-state',`Матч ${match.number || '—'} · ${match.interrupted ? 'Прерван' : match.final ? (match.partial ? 'Неполные данные' : 'Завершён') : 'В игре'}`));
      const result = node('div','recap-match-result');
      result.append(node('span','',teams[0]),node('b','',`${number(score[0])} : ${number(score[1])}`),node('span','',teams[1]));
      item.append(result);
      return item;
    });
    $('recap-recent-matches').replaceChildren(...(recent.length ? recent : [node('li','empty','Результаты появятся после начала игры.')]));
    const charts = [];
    for(const [key,label,suffix,note] of [
      ['goals','Голы','','За всю серию'],['possession','Владение','%','По времени контроля мяча'],
      ['passes','Успешные пасы','','По наблюдаемым переходам мяча'],['shots','Удары','','Оценка по движению мяча'],
      ['on_target','В створ','','Оценка по наблюдениям игры'],['saves','Сейвы','','Оценка по наблюдениям игры']]) {
      const raw = pair(totals[key],null);
      const values = raw.map(value => value === null || value === undefined ? null : Math.max(0,Number(value) || 0));
      const total = values.reduce((a,b)=>a+(b || 0),0);
      const chart = node('figure','recap-chart');
      chart.style.margin = '0';
      chart.append(node('h3','',label));
      const numbers = node('div','chart-values');
      values.forEach(value=>numbers.append(node('span','',value === null ? '—' : `${number(value)}${suffix}`)));
      const track = node('div',`chart-track${total ? '' : ' no-data'}`);
      track.setAttribute('aria-hidden','true');
      values.forEach(value=>{ const bar = node('span'); bar.style.width = `${total ? 100*(value || 0)/total : 0}%`; track.append(bar); });
      chart.append(numbers,track,node('figcaption','chart-note',note)); charts.push(chart);
    }
    $('recap-charts').replaceChildren(...charts);
  }
  function comparison(label, values, suffix = '') {
    const row = node('div','comparison-row');
    row.append(node('span','comparison-value', `${number(values[0])}${suffix}`),node('span','comparison-label',label),node('span','comparison-value',`${number(values[1])}${suffix}`));
    return row;
  }
  function safeLink(url, label) {
    if(typeof url !== 'string' || !url.startsWith('/') || url.startsWith('//') || url.includes('\\')) return null;
    const a = node('a', '', label); a.href = url; a.target = '_blank'; a.rel = 'noopener'; return a;
  }
  function renderFacts(battle) {
    const facts = Array.isArray(battle.facts) ? battle.facts : [];
    const open = battle.status === 'break' || expanded;
    const visible = open ? facts : facts.slice(0, 3);
    const items = visible.map(fact => { const item = node('article','fact'); item.append(node('span','fact-scope','За текущий минибатл'),node('p','',String(fact))); return item; });
    $('facts').replaceChildren(...(items.length ? items : [node('p','empty','Для первых фактов нужны события игры. Начните матч в Mednafen.')]));
    text('facts-toggle',open ? 'Свернуть' : 'Показать все');
    $('facts-toggle').setAttribute('aria-expanded',String(open));
    $('facts-toggle').hidden = battle.status === 'break' || facts.length <= 3;
  }
  function renderParticipants(players) {
    const rows = players.map(player => {
      const row = node('tr');
      const label = node('td');
      const name = node('span','player-name'); name.append(node('span',`side-indicator${player.side === 2 ? ' two' : ''}`),document.createTextNode(player.name || 'Участник'));
      label.append(name,node('span','player-detail',`Сторона ${player.side || '—'} · PAD ${(player.pads || []).join(', ') || '—'}`));
      row.append(label);
      [player.matches,player.goals,player.assists,player.passes,player.receptions,player.takeaways,player.interceptions,player.losses].forEach(value => row.append(node('td','',number(value))));
      row.append(node('td','',minutes(player.possession_seconds)));
      return row;
    });
    if(!rows.length) { const row = node('tr'); const cell = node('td','empty','Статистика участников появится после начала игры.'); cell.colSpan = 10; row.append(cell); rows.push(row); }
    $('players').replaceChildren(...rows);
  }
  function renderHistory(matches) {
    const items = [...matches].reverse().map(match => {
      const item = node('li');
      const top = node('div','history-top'); top.append(node('span','',`Матч ${match.number || '—'}`),node('span','',match.interrupted ? 'Наблюдение прервано' : match.final ? (match.partial ? 'Завершён · неполные данные' : 'Завершён') : 'В игре · включён в итоги'));
      const result = node('div','history-result'); const teams = pair(match.teams,'Команда'); const score = pair(match.score);
      result.append(node('span','',teams[0]),node('strong','',`${number(score[0])} : ${number(score[1])}`),node('span','',teams[1]));
      item.append(top,result);
      const links = node('div','history-links');
      for(const [url,label] of [[match.report_url,'Отчёт'],[match.replay_url,'Реплей']]) { const a = safeLink(url,label); if(a) links.append(a); }
      if(links.children.length) item.append(links);
      return item;
    });
    $('history').replaceChildren(...(items.length ? items : [node('li','empty','Матчей пока нет. Результаты сохранятся здесь автоматически.')]));
  }
  const frameClock = new Intl.DateTimeFormat('ru-RU', {hour:'2-digit', minute:'2-digit', second:'2-digit'});
  function renderPreflight(data, battle, recordingLabel) {
    const frameAt = Number(data.last_frame_at);
    const hasFrame = Number.isFinite(frameAt) && frameAt > 0;
    const age = hasFrame ? Math.max(0, Math.floor(Date.now() / 1000 - frameAt)) : null;
    const waiting = data.connected && (age === null || age >= 8);
    const connection = data.connected
      ? (age === null ? 'Подключён · ждём кадры' : waiting ? 'Кадры задерживаются' : 'Подключён')
      : 'Нет подключения';
    text('preflight-connection',connection);
    $('preflight-connection').dataset.state = data.connected ? (waiting ? 'waiting' : 'ok') : 'offline';
    text('stream-recording',waiting && ['ready','recording'].includes(data.recording) ? connection : recordingLabel || '');
    const seriesState = {break:'перерыв', finished:'завершена'}[battle.status];
    text('preflight-series',(battle.title || 'Минибатл') + (seriesState ? ` · ${seriesState}` : ''));
    text('preflight-frame',hasFrame ? `${frameClock.format(frameAt * 1000)} · ${age} с назад` : 'Кадров пока нет');
    const saved = data.last_saved_match;
    if(!saved) {
      text('preflight-saved','В этой серии завершённых матчей пока нет');
      return;
    }
    const label = `${saved.number ? `Матч ${saved.number} · ` : ''}${saved.score.map(number).join(' : ')}${saved.partial ? ' · частичное наблюдение' : ''}`;
    const previous = $('preflight-saved').firstElementChild;
    const link = safeLink(saved.report_url,label);
    if(link && previous?.href === link.href) previous.textContent = label;
    else $('preflight-saved').replaceChildren(link || label);
  }
  function render(data) {
    const previousSeries = state?.minibattle?.id;
    state = data; token = data.token || token;
    const battle = data.minibattle || {}, totals = battle.totals || {}, matches = battle.matches || [];
    if(previousSeries && previousSeries !== battle.id) {
      sideNamesDirty = false;
      $('side-name-one').value = battle.side_names?.[0] || '';
      $('side-name-two').value = battle.side_names?.[1] || '';
      text('side-names-status','');
      if($('participants-dialog').open) $('participants-dialog').close();
    }
    const environment = battle.environment || {}, liveEnvironment = data.live || {};
    const weather = liveEnvironment['погода'] || {}, ball = liveEnvironment['мяч'] || {};
    const surface = liveEnvironment['поверхность'] || {};
    text('environment-current', data.live ? `Поле: ${liveEnvironment['поле']?.['название'] || '—'}. Поверхность: ${surface['состояние'] || '—'}, влажность ${number(surface['влажность_процент'])}%. Погода: ${weather['погода'] || '—'}. Ветер: ${weather['ветер_направление'] || 'штиль'}, сила ${number(weather['сила_ветра'])}. Мяч: ${ball['состояние'] || '—'}${ball['супер_сейчас'] ? `; супер ${ball['номер_супера']}, подтип ${ball['подтип_супера']}` : ''}.` : 'Ожидание данных игры.');
    for(const [id, values] of [['weather-history',environment.weather_seconds],['ball-history',environment.ball_seconds]]) {
      const rows = Object.entries(values || {}).sort((a,b) => b[1]-a[1]).map(([name,seconds]) => node('li','',`${name}: ${number(seconds)} с`));
      $(id).replaceChildren(...(rows.length ? rows : [node('li','empty','Нет наблюдений')]));
    }
    text('environment-effects',`Молний: ${number(environment.lightning)}. Смерчей: ${number(environment.tornadoes)}.`);
    text('super-count',`Суперы: ${number(environment.super_detections)} за минибатл`);
    const superRows = (environment.super_events || []).map(event => node('li','',`Матч ${event.match_number || '—'}, ${minutes(event.time)} — ${event.name || 'Неизвестный супер'}`));
    $('super-history').replaceChildren(...(superRows.length ? superRows : [node('li','empty','Суперы пока не зафиксированы')]));
    const status = battle.status || 'active', inBreak = status === 'break';
    document.body.classList.toggle('break-mode',inBreak);
    renderRecapTab(inBreak ? data.recap_tab || 'overview' : 'overview');
    text('title',battle.title || 'Минибатл'); document.title = `${battle.title || 'Минибатл'} — Goal 4${viewParams.get('dock') ? ' [' + viewParams.get('dock') + ']' : ''}`;
    text('status',({active:'Идёт серия',break:'Перерыв',finished:'Завершён'})[status] || 'Ожидание');
    $('status').classList.toggle('break',inBreak);
    text('break',inBreak ? 'Продолжить' : 'Перерыв'); $('break').disabled = busy || status === 'finished'; $('finish').disabled = busy || status === 'finished';
    $('break-note').hidden = !inBreak;
    $('recovery-note').hidden = !battle.recovery_pending;
    $('stream-recover').hidden = data.recording !== 'recovery';
    const recordingLabel = ({
      ready:'Готово к записи · можно начинать матч', recording:'Матч записывается в серию',
      demo:'Фоновая демонстрация · ожидаем матч',
      next:'Новая серия ждёт следующую игру', disconnected:'Ожидаем подключение Mednafen',
      recovery:'Запись серии приостановлена · «Настройки» → «Возобновить запись»',
      finished:'Серия завершена', finishing:'Серия завершится после текущего матча'
    })[data.recording];
    renderPreflight(data,battle,recordingLabel);
    text('recover-next', data.match_phase === 'playing' ? 'Записывать со следующей игры' : 'Возобновить запись');
    text('recovery-message',battle.recovery_note || 'Предыдущее наблюдение прервано. Сохранённая часть матча остаётся в итогах. Чтобы не посчитать её повторно, возобновите сбор со следующего матча.');
    text('connection',data.message || (data.connected ? 'Mednafen подключён' : 'Ожидание Mednafen'));
    const heartbeat = data.last_frame_at || data.updated_at;
    const stale = data.connected && (!heartbeat || Date.now() / 1000 - Number(heartbeat) > 8);
    $('connection-dot').classList.toggle('connected',!!data.connected && !stale);
    document.body.classList.toggle('stale-data', !!stale || !data.connected);
    if(stale) text('connection','Данные задерживаются · последнее наблюдение');
    text('stream-connection', $('connection').textContent);
    const completed = Number(totals.completed) || 0;
    text('match-count',`${completed} завершённых · ${Number(totals.current) || 0} в игре${totals.interrupted ? ` · ${totals.interrupted} прерванных` : ''}`);
    text('coverage',recordingLabel || battle.coverage_note || 'Общая статистика всей серии, включая текущий матч');
    $('empty-note').hidden = status !== 'finished' && !battle.waiting_for_next_match;
    if(status === 'finished') { $('empty-note').hidden = false; text('empty-note','Минибатл завершён и сохранён. Начните новый минибатл, чтобы вести следующую серию.'); }
    else text('empty-note',battle.waiting_for_next_match ? 'Минибатл начнётся со следующего матча. Текущая игра останется в прежней серии.' : 'Начните матч в Mednafen. Здесь появятся итоги минибатла, участники и история игр.');
    const goals = pair(totals.goals), wins = pair(totals.wins);
    text('wins-one',number(wins[0])); text('wins-two',number(wins[1])); text('goals-one',`${number(goals[0])} голов за серию`); text('goals-two',`${number(goals[1])} голов за серию`); text('draws',`Ничьих: ${number(totals.draws)}`);
    const rows = [comparison('Голы',goals),comparison('Успешные пасы',pair(totals.passes)),comparison('Владение мячом',pair(totals.possession),'%'),comparison('Удары / в створ',pair(totals.shots))];
    const shotRow = rows[3]; const shots = pair(totals.shots), onTarget = pair(totals.on_target); shotRow.children[0].textContent = `${number(shots[0])} / ${number(onTarget[0])}`; shotRow.children[2].textContent = `${number(shots[1])} / ${number(onTarget[1])}`;
    function percentRow(label,values) { const row = comparison(label,[0,0]); row.children[0].textContent = values[0] === null || values[0] === undefined ? '—' : `${number(values[0])}%`; row.children[2].textContent = values[1] === null || values[1] === undefined ? '—' : `${number(values[1])}%`; return row; }
    rows.push(percentRow('Реализация ударов · оценка',pair(totals.conversion,null)),percentRow('Точность ударов · оценка',pair(totals.shot_accuracy,null)),comparison('Сейвы · оценка',pair(totals.saves)),comparison('Отборы · оценка',pair(totals.takeaways)),comparison('Перехваты · оценка',pair(totals.interceptions)),comparison('Потери · оценка',pair(totals.losses)));
    if(inBreak || expanded) rows.push(comparison('Подборы · оценка',pair(totals.recoveries)));
    rows.push(percentRow('На чужой половине · оценка',pair(totals.opponent_half,null)));
    if(inBreak || expanded) {
      for(const [key,label] of [['own','Своя треть'],['center','Центральная треть'],['opponent','Чужая треть']])
        rows.push(percentRow(`${label} · оценка`,pair(totals.territory,null).map(value => value?.[key] ?? null)));
    }
    $('comparison').replaceChildren(...rows);
    const live = data.live;
    if(live && Number(live['кадров']) > 0) {
      const teams = live['команды']?.['имена'] || ['Команда 1','Команда 2'];
      text('live-team-one',teams[0] || 'Команда 1');text('live-team-two',teams[1] || 'Команда 2');
      text('live-score',`${number(live['счёт']?.['команда_1'])} : ${number(live['счёт']?.['команда_2'])}`);
      text('live-phase',live['фаза']?.['имя'] || (live['идёт'] ? 'Игра идёт' : 'Пауза'));
      text('live-meta',`Матч ${live['матч_номер'] || '—'}${data.connected ? '' : ' · последние полученные данные'}`);
    } else {
      text('live-team-one','Команда 1'); text('live-team-two','Команда 2'); text('live-score','— : —'); text('live-phase','Ожидание игры'); text('live-meta',data.message || 'Подключитесь к Mednafen и начните матч.');
    }
    text('history-count',`${matches.length}`); renderHistory(matches); renderParticipants(battle.players || []); renderFacts(battle);
    const updated = Number(data.updated_at || battle.updated_at);
    text('updated',Number.isFinite(updated) && updated > 0 ? `Обновлено в ${new Date(updated * 1000).toLocaleTimeString('ru-RU')}` : 'Данные получены');
    renderArena(data);
    if(output) document.body.classList.add('scene-ready');
  }
  async function refresh() {
    if(polling || stopped) return;
    polling = true;
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 7000);
    try {
      const response = await fetch('/api/state',{cache:'no-store',signal:controller.signal});
      if(!response.ok) throw new Error(`Трекер вернул ошибку ${response.status}`);
      render(await response.json()); error('');
    } catch(failure) { error(`Нет связи с трекером. Последние данные сохранены на экране. Нажмите «Обновить» для повторной попытки. ${failure.message}`); text('connection','Нет связи с трекером'); text('stream-recording','Связь с трекером потеряна'); text('preflight-connection','Связь не проверена'); $('preflight-connection').dataset.state = 'offline'; text('stream-connection','Нет связи с трекером · последние данные'); document.body.classList.add('stale-data'); $('connection-dot').classList.remove('connected'); }
    finally { clearTimeout(timeout); polling = false; }
  }
  async function command(action,payload = {}) {
    if(output || busy) return false;
    if(action === 'side_names' || action === 'participants' || action === 'recap_tab') payload.series_id = state?.minibattle?.id;
    setBusy(true);
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 15000);
    try {
      const response = await fetch('/api/command',{method:'POST',headers:{'Content-Type':'application/json','X-Tracker-Token':token},body:JSON.stringify({action,...payload}),signal:controller.signal});
      let result = {}; try { result = await response.json(); } catch(_) {}
      if(!response.ok || result.error) throw new Error(result.error || `Ошибка ${response.status}`);
      error(''); if(action === 'exit') stopped = true; else await refresh(); return true;
    } catch(failure) { error(`Не удалось выполнить действие: ${failure.message}`); return false; }
    finally { clearTimeout(timeout); setBusy(false); if(state) { $('break').disabled = state.minibattle?.status === 'finished'; $('finish').disabled = state.minibattle?.status === 'finished'; } }
  }
  $('refresh').addEventListener('click',refresh);
  $('break').addEventListener('click',() => command(state?.minibattle?.status === 'break' ? 'resume' : 'break'));
  $('arena-break').addEventListener('click',() => command(state?.minibattle?.status === 'break' ? 'resume' : 'break'));
  document.addEventListener('keydown', event => {
    if(output || !document.body.classList.contains('stream-mode') || event.repeat ||
      event.code !== 'F9' || !event.ctrlKey || !event.shiftKey || event.altKey || event.metaKey ||
      document.querySelector('dialog[open]') || $('arena-break').disabled || !state) return;
    event.preventDefault();
    $('arena-break').click();
  });
  $('arena-break-main').addEventListener('click',() => command('break'));
  function askAction({title, description = '', label, initialTitle = null}) {
    const dialog = $('action-dialog');
    const input = $('action-series-title');
    text('action-title', title);
    text('action-description', description);
    $('action-description').hidden = !description;
    text('action-accept', label);
    $('action-title-field').hidden = initialTitle === null;
    input.value = initialTitle ?? '';
    dialog.returnValue = '';
    dialog.showModal();
    if (initialTitle !== null) {
      input.focus();
      input.select();
    }
    return new Promise(resolve => dialog.addEventListener('close', () => {
      resolve(dialog.returnValue === 'accept' ? {title: input.value.trim()} : null);
    }, {once: true}));
  }
  $('swap-controller-teams').addEventListener('click', async () => {
    if (await askAction({title: 'Сменить стороны?', description: 'Порядок команд поменяется со следующего матча.',
                         label: 'Сменить стороны'})) command('swap_controller_teams');
  });
  $('arena-resume').addEventListener('click',() => command('resume'));
  async function newSeries() {
    const duringGame = state?.match_phase === 'playing';
    const willClose = state?.minibattle?.status !== 'finished' && (state?.minibattle?.matches || []).length;
    const description = duringGame ? 'Игра уже идёт. Новая серия начнётся со следующего матча.'
      : willClose ? 'Текущая серия завершится.' : '';
    const result = await askAction({title: 'Новая серия', description, label: 'Создать',
      initialTitle: `Минибатл ${new Date().toLocaleDateString('ru-RU')}`});
    if (result) command('new', {title: result.title || 'Минибатл'});
  }
  for(const id of ['new','stream-new']) $(id).addEventListener('click',newSeries);
  $('finish').addEventListener('click', async () => {
    if (await askAction({title: 'Завершить серию?', label: 'Завершить',
      description: 'Если матч идёт, трекер сохранит его итог и закроет серию после него.'})) command('finish');
  });
  $('reconnect').addEventListener('click',() => command('reconnect'));
  for(const id of ['recover-next','stream-recover']) $(id).addEventListener('click',() => command('recover_next'));
  $('exit').addEventListener('click', async () => {
    if (await askAction({title: 'Закрыть трекер?', label: 'Сохранить и выйти'}) && await command('exit')) {
      text('connection', 'Трекер остановлен');
      error('Трекер закрыт. Результаты сохранены. Эту страницу можно закрыть.');
    }
  });
  $('facts-toggle').addEventListener('click',() => { expanded = !expanded; if(state) render(state); });
  $('comparison-toggle').addEventListener('click', () => {
    const toggle = $('comparison-toggle');
    const expand = toggle.getAttribute('aria-expanded') !== 'true';
    toggle.setAttribute('aria-expanded', String(expand));
    toggle.textContent = expand ? 'Свернуть показатели' : 'Все показатели';
    $('comparison').classList.toggle('expanded', expand);
  });
  function editParticipants() {
    const existing = state?.minibattle?.participants || {};
    const fields = [];
    for(let pad=1;pad<=12;pad++) {
      const label = node('label','participant-field'); label.append(node('span','',`PAD ${pad}`));
      const binding = existing[String(pad)];
      const input = node('input'); input.name = String(pad); input.maxLength = 80; input.placeholder = 'Ник не найден — впишите'; input.autocomplete = 'off'; input.value = typeof binding === 'string' ? binding : binding?.name || '';
      input.readOnly = binding?.name_source === 'auto';
      input.title = input.readOnly ? 'Ник подтянут из игры' : input.value ? 'Введено вручную. Автоподстановка не изменит имя.' : 'Ник не найден. Можно ввести вручную.';
      label.append(input,node('small','nickname-source',input.readOnly ? 'Из игры' : input.value ? 'Вручную · защищён' : 'Можно вписать')); fields.push(label);
    }
    $('participant-fields').replaceChildren(...fields); $('participant-error').hidden = true; $('participants-dialog').showModal();
  }
  $('edit-participants').addEventListener('click',editParticipants);
  $('arena-edit-participants').addEventListener('click',editParticipants);
  for(const id of ['close-participants','cancel-participants']) $(id).addEventListener('click',() => $('participants-dialog').close());
  $('participants-form').addEventListener('submit',async event => { event.preventDefault(); const existing = state?.minibattle?.participants || {}; const participants = Object.fromEntries([...new FormData(event.target).entries()].filter(([key])=>!event.target.elements.namedItem(key)?.readOnly).map(([key,value]) => [key,String(value).trim()]).filter(([key,value]) => value || existing[key])); if(await command('participants',{participants})) $('participants-dialog').close(); else { $('participant-error').hidden = false; $('participant-error').textContent = 'Состав не сохранён. Проверьте сообщение об ошибке и повторите попытку.'; } });
  if(showcase) {
    let goal = false;
    const show = inBreak => {
      const now = Date.now() / 1000;
      const teams = ['Япония', 'Германия'];
      const scores = [[2, 1], [1, 3], [3, 1], [goal ? 2 : 1, 1]];
      const matches = scores.map((score, index) => ({
        number: index + 1, teams, score, final: index < 3
      }));
      render({
        connected: true, updated_at: now, last_frame_at: now,
        live: {
          'кадров': 1, 'матч_номер': 4, 'команды': {'имена': teams},
          'счёт': {'команда_1': scores[3][0], 'команда_2': scores[3][1]},
          'табло': goal ? '1:25' : '1:32', 'фаза': {'имя': 'Второй тайм'}
        },
        minibattle: {
          title: 'Goal 4 Tracker', status: inBreak ? 'break' : 'active',
          side_names: ['Север', 'Восток'], matches,
          totals: {
            completed: 3, current: 1, draws: 0, wins: [2, 1],
            goals: [goal ? 8 : 7, 6], possession: [54, 46],
            passes: [41, 36], shots: [goal ? 19 : 18, 15], on_target: [goal ? 13 : 12, 10], saves: [4, 5]
          }
        }
      });
      $('showcase-match').setAttribute('aria-pressed', String(!inBreak));
      $('showcase-break').setAttribute('aria-pressed', String(inBreak));
      $('showcase-goal').disabled = inBreak;
      text('showcase-goal',goal ? 'Сбросить эпизод' : 'Показать гол');
      $('showcase-pitch').classList.toggle('showcase-scored', goal);
    };
    $('showcase-controls').hidden = false;
    $('showcase-caption').hidden = false;
    $('showcase-pitch').hidden = false;
    $('showcase-match').onclick = () => show(false);
    $('showcase-goal').onclick = () => { goal = !goal; show(false); };
    $('showcase-break').onclick = () => show(true);
    $('showcase-fullscreen').onclick = () => $('scene-fullscreen').click();
    document.addEventListener('fullscreenchange', () => {
      text('showcase-fullscreen', document.fullscreenElement ? 'Выйти из полного экрана' : 'На весь экран');
    });
    show(false);
  } else {
    refresh();
    setInterval(refresh,1200);
  }
})();
