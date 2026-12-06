"""Windows dashboard for the existing match collector and mini-battle store."""
from __future__ import annotations

import os
from math import isqrt
from queue import Empty, Queue
import subprocess
import threading
import time
import tkinter as tk
from tkinter import font, messagebox, ttk
import webbrowser

import run_tracker as rt


BG = '#17181c'
PANEL = '#25272e'
PANEL_HIGH = '#2d3038'
TEXT = '#eef0f5'
MUTED = '#b7bdca'
LINE = '#505666'
OUTLINE = '#767d8e'
HOME = '#76acff'
AWAY = '#ff7985'
GOOD = '#9dc2a8'
PRIMARY = '#bfc5d2'
ON_PRIMARY = '#22252d'
SCORE_SURFACE = PANEL_HIGH
ON_SCORE = MUTED
SELECTED = '#383c47'
ON_SELECTED = '#e2e5ed'
FIELD = '#1e2025'


def use_dark_title_bar(window):
    if os.name == 'nt' and window.winfo_exists():
        import ctypes
        from ctypes import wintypes

        dark = wintypes.BOOL(True)
        hwnd = wintypes.HWND(int(window.wm_frame(), 16))
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(dark), ctypes.sizeof(dark))


def number(value):
    return '—' if value is None else f'{value:g}'


class Dashboard:
    def __init__(self, root, app, address, options):
        self.root, self.app, self.address, self.options = root, app, address, options
        self.state, self.matches = {}, {}
        self.table_values = {}
        self.processes = ()
        self.closing = False
        self.request = Queue()
        self.results = Queue()
        self.snapshot_pending = False
        self.command_pending = False
        self.stream = None
        self.game_process = None

        root.title('Goal 4 Tracker')
        root.geometry('1150x760')
        root.minsize(860, 620)
        root.configure(background=BG)
        root.bind('<Map>', lambda event: use_dark_title_bar(root) if event.widget is root else None, add='+')
        root.protocol('WM_DELETE_WINDOW', self.close)
        self.style = ttk.Style(root)
        self.style.theme_use('clam')
        self.style.configure('.', font=('Segoe UI', 11), background=BG, foreground=TEXT)
        self.button_images = []
        self.style_buttons('TButton', BG, PRIMARY, OUTLINE, PANEL_HIGH, SELECTED)
        self.style_buttons('Filled.TButton', PRIMARY, ON_PRIMARY, PRIMARY, '#d2d7e2', '#aab1c0')
        for field in ('TEntry', 'TCombobox'):
            self.style.configure(field, padding=(8, 6), fieldbackground=PANEL, bordercolor=OUTLINE,
                                 selectbackground=SELECTED, selectforeground=ON_SELECTED,
                                 insertcolor=TEXT, arrowcolor=TEXT, background=PANEL,
                                 lightcolor=PANEL, darkcolor=PANEL)
            self.style.map(field, fieldbackground=[('readonly', PANEL), ('disabled', PANEL)],
                           bordercolor=[('disabled', LINE), ('focus', PRIMARY)],
                           foreground=[('disabled', MUTED), ('readonly', TEXT)],
                           background=[('active', PANEL_HIGH), ('disabled', PANEL)],
                           arrowcolor=[('disabled', MUTED)])
        root.option_add('*TCombobox*Listbox.background', PANEL)
        root.option_add('*TCombobox*Listbox.foreground', TEXT)
        root.option_add('*TCombobox*Listbox.selectBackground', SELECTED)
        root.option_add('*TCombobox*Listbox.selectForeground', ON_SELECTED)
        self.style.configure('TNotebook', borderwidth=0, tabmargins=(0, 0, 0, 2),
                             lightcolor=BG, darkcolor=BG, bordercolor=BG)
        self.style.configure('TNotebook.Tab', padding=(20, 10), background=PANEL, bordercolor=BG,
                             lightcolor=PANEL, darkcolor=PANEL, foreground=MUTED)
        self.style.map('TNotebook.Tab', background=[('selected', SELECTED), ('active', PANEL_HIGH)],
                       foreground=[('selected', ON_SELECTED)],
                       padding=[('selected', (20, 10))],
                       lightcolor=[('selected', SELECTED), ('!selected', PANEL)],
                       darkcolor=[('selected', SELECTED), ('!selected', PANEL)])
        self.style.configure('Treeview', rowheight=36, fieldbackground=PANEL, background=PANEL, borderwidth=0)
        self.style.configure('Treeview.Heading', background=PANEL_HIGH, padding=8, font=('Segoe UI', 10, 'bold'))
        self.style.map('Treeview', background=[('selected', SELECTED)], foreground=[('selected', ON_SELECTED)])
        self.heading_font = font.Font(root=root, font=self.style.lookup('Treeview.Heading', 'font'))

        shell = ttk.Frame(root, padding=(22, 16))
        shell.pack(fill='both', expand=True)
        header = ttk.Frame(shell)
        header.pack(fill='x', pady=(0, 10))
        self.label(header, ' G4 ', 13, ON_PRIMARY, True, bg=PRIMARY, padx=7, pady=6).pack(side='left')
        self.label(header, 'Goal 4 Tracker', 23).pack(side='left', padx=10)
        ttk.Button(header, text='Демо для выставки',
                   command=self.open_showcase).pack(side='right')
        ttk.Button(header, text='Окно стрима', command=self.open_stream).pack(side='right', padx=8)
        ttk.Button(header, text='Как настроить OBS',
                   command=lambda: self.tabs.select(self.pages['obs'])).pack(side='right')
        attach = ttk.Frame(shell)
        attach.pack(fill='x', pady=(0, 14))
        self.connection = self.label(attach, 'Ожидание Mednafen', 11, MUTED, wraplength=330, justify='right')
        self.connection.pack(side='right', padx=(12, 0))
        self.pid = ttk.Combobox(attach, width=19, state='readonly')
        self.pid.pack(side='left')
        self.pid.bind('<<ComboboxSelected>>', self.select_process)
        self.reconnect = ttk.Button(attach, text='Переподключить', command=self.app.reconnect_event.set)
        self.reconnect.pack(side='left', padx=8)
        self.launch = ttk.Button(attach, text='Запустить Goal 3 NST', style='Filled.TButton',
                                 command=self.launch_game)
        self.launch.pack(side='left')
        self.notice = self.label(shell, '', 10, MUTED)
        self.notice.pack(side='bottom', anchor='w', pady=(8, 0))

        self.tabs = ttk.Notebook(shell)
        self.tabs.pack(fill='both', expand=True)
        self.tabs.enable_traversal()
        self.pages = {}
        for key, title in [('live', 'Матч'), ('series', 'Серия'), ('players', 'Участники'),
                           ('history', 'История'), ('obs', 'Настройка OBS')]:
            page = ttk.Frame(self.tabs, padding=(0, 14, 0, 0))
            self.tabs.add(page, text=title)
            self.pages[key] = page
        self.make_live()
        self.make_series()
        self.make_obs_setup()
        page = self.pages['players']
        ttk.Button(page, text='Изменить ники', command=self.edit_players).pack(anchor='w', pady=(0, 10))
        self.players = self.table(page, [
            ('Участник', 210), ('Пады', 90), ('Матчи', 62), ('Голы', 60),
            ('Ассисты', 72), ('Пасы', 60), ('Отборы', 65), ('Перехваты', 92), ('Потери', 64),
        ])
        page = self.pages['history']
        tools = ttk.Frame(page)
        tools.pack(fill='x', pady=(0, 10))
        for label, action in [('Отчёт', lambda: self.open_match('report_url')),
                              ('Повтор', lambda: self.open_match('replay_url')),
                              ('Архив серий', lambda: webbrowser.open(self.address + 'archive'))]:
            ttk.Button(tools, text=label, command=action).pack(side='left', padx=(0, 8))
        self.history = self.table(page, [('Матч', 95), ('Команды', 365), ('Счёт', 100), ('Статус', 180)])
        self.history.bind('<Double-1>', lambda event: self.open_match('report_url') if self.history.identify_row(event.y) else None)
        self.history.bind('<Return>', lambda _: self.open_match('report_url'))

        self.worker = threading.Thread(target=self.read_state, daemon=True)
        self.worker.start()
        self.poll()
        self.update_processes()
        self.refresh_map()

    def style_buttons(self, style, fill, ink, outline, hover, pressed):
        # Stretch the center strip and keep the pill ends at the native DPI.
        radius = round(15 * self.root.tk.call('tk', 'scaling'))
        size = 2 * radius + 1

        def pill(color, stroke, border=1):
            image = tk.PhotoImage(master=self.root, width=size, height=size)
            image.put(BG, to=(0, 0, size, size))
            for row in range(size):
                half = isqrt(radius ** 2 - (row - radius) ** 2)
                image.put(stroke, to=(radius - half, row, radius + half + 1, row + 1))
                inside = (radius - border) ** 2 - (row - radius) ** 2
                if inside >= 0:
                    inner = isqrt(inside)
                    image.put(color, to=(radius - inner, row, radius + inner + 1, row + 1))
            self.button_images.append(image)
            return image

        element = style + '.pill'
        self.style.element_create(element, 'image', pill(fill, outline),
                                  ('disabled', pill(PANEL, LINE)),
                                  ('pressed', pill(pressed, PRIMARY)),
                                  ('focus', 'active', pill(hover, PRIMARY, 2)),
                                  ('focus', pill(fill, PRIMARY, 2)),
                                  ('active', pill(hover, outline)),
                                  border=radius, padding=0, sticky='nsew')
        self.style.layout(style, [(element, {'sticky': 'nsew', 'children': [
            ('Button.padding', {'sticky': 'nsew', 'children': [
                ('Button.label', {'sticky': 'nsew'})]})]})])
        self.style.configure(style, padding=(16, 7), foreground=ink, anchor='center')
        self.style.map(style, foreground=[('disabled', MUTED)],
                       background=[('disabled', BG), ('pressed', BG), ('active', BG)])

    def label(self, parent, text='', size=10, color=TEXT, bold=False, **options):
        return tk.Label(parent, text=text, fg=color, bg=options.pop('bg', BG),
                        font=('Segoe UI', size, 'bold' if bold else 'normal'), **options)

    def scoreboard(self, page, title):
        card = tk.Frame(page, bg=SCORE_SURFACE, padx=18, pady=12, highlightbackground=LINE,
                        highlightthickness=1)
        card.pack(fill='x', pady=(0, 10))
        for column in (0, 2):
            card.columnconfigure(column, weight=1, uniform='sides')
        self.label(card, title, 12, ON_SCORE, bg=SCORE_SURFACE).grid(row=0, column=1)
        left = self.label(card, 'Команда 1', 18, HOME, True, bg=SCORE_SURFACE, wraplength=240)
        score = self.label(card, '— : —', 42, TEXT, True, bg=SCORE_SURFACE, width=8)
        right = self.label(card, 'Команда 2', 18, AWAY, True, bg=SCORE_SURFACE, wraplength=240)
        for column, widget in enumerate((left, score, right)):
            widget.grid(row=1, column=column, sticky='ew')
        meta = self.label(card, '', 11, ON_SCORE, bg=SCORE_SURFACE, wraplength=690)
        meta.grid(row=2, columnspan=3)
        return left, score, right, meta

    def make_live(self):
        page = self.pages['live']
        self.live_score = self.scoreboard(page, 'Текущий матч')
        content = ttk.Frame(page)
        content.pack(fill='both', expand=True)
        rail = tk.Frame(content, bg=PANEL, padx=14, pady=12)
        rail.pack(side='right', fill='y', padx=(12, 0))
        self.label(rail, 'События матча', 13, bold=True, bg=PANEL).pack(anchor='w')
        self.live_facts = self.label(rail, 'Ожидание начала игры', 12, TEXT, anchor='nw',
                                     justify='left', wraplength=215, width=24, bg=PANEL)
        self.live_facts.pack(anchor='w', pady=(8, 0))
        self.label(content, 'Позиции на поле', 13, bold=True).pack(anchor='w', pady=(2, 8))
        self.map_status = self.label(content, '', 10, MUTED)
        self.map_status.pack(side='bottom', anchor='w', pady=(6, 0))
        self.pitch = tk.Canvas(content, bg=FIELD, highlightthickness=0, width=450, height=230)
        self.pitch.pack(fill='both', expand=True)

    def make_series(self):
        page = self.pages['series']
        actions = ttk.Frame(page)
        actions.pack(fill='x', pady=(0, 10))
        for text, command in [('Новая серия', self.new_series), ('Названия команд', self.edit_sides),
                              ('Сменить стороны вручную', self.swap_sides)]:
            ttk.Button(actions, text=text, command=command).pack(side='left', padx=(0, 8))
        self.pause = ttk.Button(actions, text='Перерыв', style='Filled.TButton', command=self.toggle_break)
        self.pause.pack(side='left', padx=(0, 8))
        self.finish = ttk.Button(actions, text='Завершить', command=self.finish_series)
        self.finish.pack(side='left')
        self.recover = ttk.Button(actions, text='Возобновить запись', command=lambda: self.command('recover_next'))
        self.rotation = self.label(page, '', 10, MUTED)
        self.rotation.pack(anchor='w', pady=(0, 8))
        self.series_score = self.scoreboard(page, 'Победы в серии')
        self.comparison = self.table(page, [('Сторона 1', 100), ('Показатель', 300), ('Сторона 2', 100)])

    def make_obs_setup(self):
        page = self.pages['obs']
        self.label(page, 'Компактное табло для OBS', 16, bold=True).pack(anchor='w')
        self.label(page, 'Во время матча поверх сцены видно компактное табло. В перерыве можно показать итоги серии.',
                   11, MUTED, wraplength=730, justify='left').pack(anchor='w', pady=(2, 10))

        address = self.address + 'obs'
        links = ttk.Frame(page)
        links.pack(fill='x', pady=(0, 4))
        url = ttk.Entry(links, width=52)
        url.insert(0, address)
        url.configure(state='readonly')
        url.pack(side='left', fill='x', expand=True)
        feedback = self.label(page, '', 10, GOOD)

        def copy_address():
            self.root.clipboard_clear()
            self.root.clipboard_append(address)
            feedback.configure(text='Адрес скопирован')

        ttk.Button(links, text='Скопировать адрес', style='Filled.TButton',
                   command=copy_address).pack(side='left', padx=8)
        ttk.Button(links, text='Открыть сцену', command=lambda: webbrowser.open(address)).pack(side='left')
        feedback.pack(anchor='w')

        steps = (
            ('1. Добавь захват игры',
             'Запусти Goal 3 NST. В OBS добавь источник «Захват окна» и выбери окно Mednafen с игрой. '
             'В OBS впиши захват Mednafen в кадр через Ctrl+F. Если видна зелёная полоса, '
             'для захвата 1024 × 896 задай обрезку слева на 32 пикселя и снова впиши захват в кадр.'),
            ('2. Подключи табло',
             'Открой свойства источника «Браузер» или добавь его. Сними отметку «Локальный файл», '
             'вставь скопированный адрес с /obs в поле URL и задай 1920 × 1080. '
             'Поставь источник выше захвата игры. Если видна старая страница, обнови кэш источника в его свойствах.'),
            ('3. При необходимости добавь боковую панель и чат',
             'В «Окне стрима» открой «Ссылка для OBS», выбери «Игра слева, панель справа» '
             'и скопируй адрес. Там же указаны размеры игры и положение виджета чата для этой сцены.'),
            ('4. Проверь перед эфиром',
             'В «Окне стрима» проверь связь с Mednafen. С началом матча в OBS появятся названия команд и счёт. '
             'Чтобы увидеть счёт и экран перерыва без игры, открой «Демо для выставки» в главном окне.'),
            ('5. Покажи итоги в перерыве',
             'В главном окне открой «Серия» → «Перерыв». В OBS итоги займут весь кадр. '
             'Вкладки статистики в «Окне стрима» переключают раздел и в OBS. '
             'Кнопка «Продолжить» вернёт игровую сцену с табло. Оставь трекер запущенным на время эфира.'),
        )
        guide = ttk.Frame(page)
        guide.pack(fill='both', expand=True, pady=(4, 0))
        instructions = tk.Text(guide, height=1, width=1, wrap='word', padx=14, pady=12,
                               borderwidth=0, highlightthickness=0, bg=PANEL, fg=MUTED,
                               font=('Segoe UI', 12), spacing2=3)
        scroll = ttk.Scrollbar(guide, orient='vertical', command=instructions.yview)
        instructions.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right', fill='y')
        instructions.pack(side='left', fill='both', expand=True)
        instructions.tag_configure('heading', foreground=TEXT, font=('Segoe UI', 13, 'bold'), spacing3=5)
        for title, detail in steps:
            instructions.insert('end', title + '\n', 'heading')
            instructions.insert('end', detail + '\n\n')
        instructions.configure(state='disabled')

    def table(self, parent, columns):
        container = ttk.Frame(parent)
        container.pack(fill='both', expand=True)
        ids = [str(i) for i in range(len(columns))]
        table = ttk.Treeview(container, columns=ids, show='headings', selectmode='browse')
        vertical = ttk.Scrollbar(container, orient='vertical', command=table.yview)
        horizontal = ttk.Scrollbar(container, orient='horizontal', command=table.xview)
        table.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        container.columnconfigure(0, weight=1)
        container.rowconfigure(0, weight=1)
        table.grid(row=0, column=0, sticky='nsew')
        vertical.grid(row=0, column=1, sticky='ns')
        horizontal.grid(row=1, column=0, sticky='ew')
        for key, (name, width) in zip(ids, columns):
            table.heading(key, text=name)
            header_width = self.heading_font.measure(name) + 16
            table.column(key, width=max(width, header_width), minwidth=header_width,
                         stretch=width >= 100, anchor='w' if width >= 200 else 'center')
        return table

    def fill(self, table, rows):
        if self.table_values.get(table) == rows:
            return
        self.table_values[table] = rows
        selected = table.selection()
        for item in table.get_children():
            if item not in rows:
                table.delete(item)
        for index, (key, values) in enumerate(rows.items()):
            if table.exists(key):
                table.item(key, values=values)
                table.move(key, '', index)
            else:
                table.insert('', index, iid=key, values=values)
        if selected and table.exists(selected[0]):
            table.selection_set(selected)

    def read_state(self):
        while True:
            task = self.request.get()
            if task is None:
                return
            action, payload = task
            try:
                if action:
                    self.app.command(action, payload)
                self.results.put((action, self.app.snapshot(), None))
            except Exception as error:
                self.results.put((action, None, str(error)))

    def poll(self):
        self.root.after(120, self.poll)
        if self.closing:
            return
        try:
            action, snapshot, error = self.results.get_nowait()
        except Empty:
            pass
        else:
            if action:
                self.command_pending = False
            else:
                self.snapshot_pending = False
            if error:
                self.notice.configure(text=error)
                if action:
                    messagebox.showerror('Goal 4 Tracker', error, parent=self.root)
            elif snapshot:
                self.render(snapshot)
        now = time.monotonic()
        if not self.snapshot_pending and now >= getattr(self, 'next_snapshot', 0):
            self.snapshot_pending = True
            self.next_snapshot = now + .8
            self.request.put((None, {}))

    def update_processes(self):
        if self.closing:
            return
        if self.options.dashboard:
            self.pid.configure(state='disabled')
            self.launch.configure(state='disabled')
            self.reconnect.configure(state='disabled')
            return
        try:
            self.processes = tuple(sorted(rt.пиды_эмулятора()))
        except (OSError, RuntimeError):
            self.processes = ()
        selected = getattr(self.options, '_desktop_pid', self.options.pid)
        pids = list(self.processes)
        if selected is not None and selected not in pids:
            pids.append(selected)
        labels = ['Автовыбор'] + [f'PID {pid}' for pid in pids]
        if tuple(self.pid['values']) != tuple(labels):
            self.pid.configure(values=labels)
            self.pid.set('Автовыбор' if selected is None else f'PID {selected}')
        self.launch.configure(state='disabled' if self.processes or
                              (self.game_process and self.game_process.poll() is None) else 'normal')
        self.root.after(1200, self.update_processes)

    def select_process(self, _):
        value = self.pid.get()
        self.options._desktop_pid = int(value.split()[1]) if value.startswith('PID ') else None
        self.app.reconnect_event.set()

    def launch_game(self):
        emulator = self.options.emu.resolve()
        rom = self.options.rom.resolve()
        if not (emulator / 'mednafen.exe').is_file() or not rom.is_file():
            messagebox.showerror('Запуск игры', f'Проверьте папку Mednafen и файл игры.\n{emulator}\n{rom}', parent=self.root)
            return
        try:
            env = {**os.environ, 'MEDNAFEN_HOME': str(emulator)}
            self.game_process = subprocess.Popen([str(emulator / 'mednafen.exe'), str(rom)],
                cwd=emulator, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        except OSError as error:
            messagebox.showerror('Запуск игры', str(error), parent=self.root)
            return
        self.options._desktop_pid = None
        self.pid.set('Автовыбор')
        self.launch.configure(state='disabled')
        self.app.reconnect_event.set()

    def open_stream(self):
        from stream_window import StreamWindow

        if self.stream and self.stream.thread and self.stream.thread.is_alive():
            return
        stream = StreamWindow()
        try:
            if stream.start(self.address, self.options.export, self.state.get('emulator_pid'), self.app.toggle_break):
                self.stream = stream
                return
            webbrowser.open(self.address + '?view=stream')
        except OSError as error:
            messagebox.showerror('Окно стрима', str(error), parent=self.root)

    def open_showcase(self):
        if not webbrowser.open(self.address + '?showcase=1'):
            messagebox.showerror('Демо для выставки', 'Не удалось открыть браузер.', parent=self.root)

    def command(self, action, **payload):
        if not self.closing and not self.command_pending:
            self.command_pending = True
            self.request.put((action, payload))

    def new_series(self):
        message = ''
        if self.state.get('match_phase') == 'playing':
            message = 'Игра уже идёт. Новая серия начнётся со следующего матча.'
        elif self.matches and self.state.get('minibattle', {}).get('status') != 'finished':
            message = 'Текущая серия завершится.'
        self.editor('Новая серия', [('Название', 'Минибатл')],
                    lambda values: self.command('new', title=values[0] or 'Минибатл'),
                    message=message, accept='Создать', max_length=None)

    def finish_series(self):
        self.editor('Завершить серию?', [], lambda _: self.command('finish'),
                    message='Если матч идёт, трекер сохранит его итог и закроет серию после него.',
                    accept='Завершить')

    def toggle_break(self):
        self.command('resume' if self.state.get('minibattle', {}).get('status') == 'break' else 'break')

    def swap_sides(self):
        self.editor('Сменить стороны?', [], lambda _: self.command('swap_controller_teams'),
                    message='Порядок команд поменяется со следующего матча.', accept='Сменить стороны')

    def edit_sides(self):
        battle = self.state.get('minibattle', {})
        names = battle.get('side_names') or ['', '']
        self.editor('Названия команд', list(zip(['Сторона 1', 'Сторона 2'], names)),
                    lambda values: self.command('side_names', names=values, series_id=battle.get('id')))

    def edit_players(self):
        battle = self.state.get('minibattle', {})
        bindings = battle.get('participants') or {}
        names = [bindings.get(str(pad), '') for pad in range(1, 13)]
        names = [value.get('name', '') if isinstance(value, dict) else value for value in names]

        def save(values):
            changed = {str(pad): name for pad, (before, name) in enumerate(zip(names, values), 1) if before != name}
            if changed:
                self.command('participants', participants=changed, series_id=battle.get('id'))

        self.editor('Ники участников', [(f'PAD {pad}', name) for pad, name in enumerate(names, 1)], save)

    def editor(self, title, fields, save, *, message='', accept='Сохранить', max_length=80):
        dialog = tk.Toplevel(self.root, background=BG)
        dialog.title(title)
        dialog.transient(self.root)
        dialog.resizable(False, False)
        dialog.bind('<Map>', lambda event: use_dark_title_bar(dialog) if event.widget is dialog else None, add='+')
        form = ttk.Frame(dialog, padding=24)
        form.pack()
        self.label(form, title, 20).grid(row=0, columnspan=4, sticky='w', pady=(0, 12))
        first_row = 1
        if message:
            self.label(form, message, 11, MUTED, wraplength=380, justify='left').grid(
                row=first_row, columnspan=4, sticky='w', pady=(0, 8))
            first_row += 1
        entries = []
        for index, (label, value) in enumerate(fields):
            column, row = divmod(index, 6)
            ttk.Label(form, text=label).grid(row=row + first_row, column=column * 2, padx=5, pady=4, sticky='w')
            entry = ttk.Entry(form, width=24)
            entry.insert(0, value)
            entry.grid(row=row + first_row, column=column * 2 + 1, padx=5, pady=4)
            entries.append(entry)

        def submit(_=None):
            values = [entry.get().strip() for entry in entries]
            if max_length is not None and any(len(value) > max_length for value in values):
                messagebox.showerror(title, f'Введите до {max_length} символов в каждом поле.', parent=dialog)
                return
            dialog.destroy()
            save(values)

        actions = ttk.Frame(form)
        actions.grid(row=min(len(fields), 6) + first_row, columnspan=4, sticky='e', pady=(16, 0))
        cancel = ttk.Button(actions, text='Отмена', command=dialog.destroy)
        cancel.pack(side='left', padx=(0, 8))
        confirm = ttk.Button(actions, text=accept, style='Filled.TButton', command=submit)
        confirm.pack(side='left')
        for widget in (*entries, confirm):
            widget.bind('<Return>', submit)
        cancel.bind('<Return>', lambda _: dialog.destroy())
        dialog.bind('<Escape>', lambda _: dialog.destroy())
        dialog.wait_visibility()
        dialog.grab_set()
        focus = entries[0] if entries else cancel
        focus.focus_set()

    def score(self, widgets, names, scores, meta):
        for widget, value in zip(widgets, (names[0], ' : '.join(map(number, scores)), names[1], meta)):
            widget.configure(text=value)

    def render(self, data):
        self.state = data
        live = data.get('live') or {}
        battle = data['minibattle']
        totals = battle['totals']
        connected = data['connected']
        pid = data.get('emulator_pid')
        heartbeat = data.get('last_frame_at')
        fresh = heartbeat and time.time() - heartbeat < 8
        text = f'Mednafen · PID {pid} · ' + ('Чтение ОЗУ' if fresh else 'Ожидание кадров') if connected else data['message']
        self.connection.configure(text=text, fg=GOOD if connected and fresh else MUTED)
        recording = data.get('recording')
        self.notice.configure(text={
            'ready': 'Готово к записи · можно начинать матч',
            'recording': 'Матч записывается в серию',
            'demo': 'Фоновая демонстрация · ожидаем матч',
            'next': 'Новая серия ждёт следующую игру',
            'disconnected': 'Запустите Mednafen и дождитесь готовности к записи',
            'recovery': 'Запись приостановлена · откройте «Серия» → «Возобновить запись»',
            'finished': 'Серия завершена',
            'finishing': 'Серия завершится после текущего матча',
        }.get(recording, ''))
        if battle['recovery_pending'] and battle['status'] != 'finished':
            self.recover.configure(text='Записывать со следующей игры' if data.get('match_phase') == 'playing' else 'Возобновить запись')
            self.recover.pack(side='left', padx=(8, 0))
        else:
            self.recover.pack_forget()
        self.pause.configure(text='Продолжить' if battle['status'] == 'break' else 'Перерыв')
        for button in (self.pause, self.finish):
            button.configure(state='disabled' if battle['status'] == 'finished' else 'normal')
        if battle.get('finishing'):
            self.finish.configure(state='disabled')
        series_status = {'active': 'Идёт серия', 'break': 'Перерыв', 'finished': 'Серия завершена'}[battle['status']]
        rotation = battle['rotation']
        order = '2–1' if rotation['next_swapped'] else '1–2'
        self.rotation.configure(text=f"Следующий матч · порядок команд {order} · до смены {rotation['remaining']}"
                                if battle['status'] != 'finished' else '')
        self.score(self.series_score, [name or f'Сторона {i}' for i, name in enumerate(battle['side_names'], 1)],
                   totals['wins'], f"{battle['title']} · {series_status} · "
                   f"Матчей {totals['completed']} · Ничьих {totals['draws']} · Прервано {totals['interrupted']}")
        nations = (live.get('команды') or {}).get('имена') or []
        live_names = [(nations[i] if i < len(nations) else '') or f'Команда {i + 1}' for i in range(2)]
        self.score(self.live_score, live_names,
                   [(live.get('счёт') or {}).get(f'команда_{i}') for i in (1, 2)],
                   ((live.get('фаза') or {}).get('имя') or 'Ожидание матча') +
                   (f" · {live['табло']}" if live.get('табло') else '') +
                   (' · последние данные' if live and (not connected or not fresh) else ''))
        weather = (live.get('погода') or {}).get('погода')
        ground = (live.get('поле') or {}).get('название')
        events = live.get('события') or {}
        self.live_facts.configure(text='\n'.join([
            f"Матч {live['матч_номер']} · Тайм {live.get('тайм') or '—'}",
            f"Поле  {ground or '—'}", f"Погода  {weather or '—'}", '',
            *[f"{label}  {pair.get('1', 0)} : {pair.get('2', 0)}"
              for event, label in [('удары', 'Удары'), ('удары_в_створ', 'В створ'),
                                   ('пасы', 'Пасы'), ('сейвы', 'Сейвы')]
              for pair in [events.get(event) or {}]],
        ]) if live else 'Ожидание начала игры')
        rows = {}
        for key, name, suffix in [('goals', 'Голы', ''), ('possession', 'Владение мячом', '%'),
                                  ('passes', 'Успешные пасы', ''), ('shots', 'Удары · оценка', ''),
                                  ('on_target', 'В створ · оценка', ''), ('saves', 'Сейвы · оценка', ''),
                                  ('takeaways', 'Отборы · оценка', ''), ('interceptions', 'Перехваты · оценка', ''),
                                  ('opponent_half', 'На чужой половине · оценка', '%')]:
            values = [number(value) + (suffix if value is not None else '') for value in totals[key]]
            rows[key] = (values[0], name, values[1])
        self.fill(self.comparison, rows)
        self.fill(self.players, {f"{p['side']}-{p['id']}": (
            p['name'], ', '.join(p['pads']), p['matches'], p['goals'], p['assists'],
            p['passes'], p['takeaways'], p['interceptions'], p['losses']) for p in battle['players']})
        self.matches = {match['uid']: match for match in reversed(battle['matches'])}
        self.fill(self.history, {key: (match['number'], ' — '.join(match['teams']),
            ' : '.join(map(number, match['score'])),
            ('Прерван' if match['interrupted'] else 'Завершён' if match['final'] else 'В игре')
            + (' · частично' if match['partial'] and not match['interrupted'] else ''))
            for key, match in self.matches.items()})

    def open_match(self, key):
        selection = self.history.selection()
        if selection and selection[0] in self.matches:
            webbrowser.open(self.address.rstrip('/') + self.matches[selection[0]][key])

    def refresh_map(self):
        self.root.after(100, self.refresh_map)
        if self.closing or self.tabs.select() != str(self.pages['live']):
            return
        frame = self.app.positions_snapshot() or {}
        current = self.state.get('connected') and time.time() - (frame.get('обновлено') or 0) < 8
        width, height = self.pitch.winfo_width(), self.pitch.winfo_height()
        signature = (width, height, current, frame.get('доступна'), frame.get('обновлено') if current else None)
        if signature == getattr(self, 'map_signature', None):
            return
        self.map_signature = signature
        self.pitch.delete('all')
        scale = min(width / 896, height / 400)
        left, top = (width - 896 * scale) / 2, (height - 400 * scale) / 2

        def point(x, y):
            return left + (x - 64) * scale, top + y * scale

        def bounds(x1, y1, x2, y2):
            return (*point(x1, y1), *point(x2, y2))

        self.pitch.create_rectangle(*bounds(128, 48, 896, 336), outline=OUTLINE, width=1)
        self.pitch.create_line(*bounds(512, 48, 512, 336), fill=OUTLINE)
        self.pitch.create_oval(*bounds(464, 144, 560, 240), outline=OUTLINE)
        if not current or not frame.get('доступна'):
            self.pitch.create_text(width / 2, height / 2, text='Карта недоступна' if current else 'Ожидание игры',
                                   font=('Segoe UI', 12, 'bold'), fill=TEXT)
            self.map_status.configure(text=(frame.get('ошибка') or 'Ожидание координат')[:98] if current else '')
            return
        self.map_status.configure(text='Координаты из WRAM · разметка поля условная')
        for player in frame.get('игроки', []):
            x, y = point(player['x'], player['y'])
            self.pitch.create_oval(x-8, y-8, x+8, y+8, fill=HOME if player['команда'] == 1 else AWAY, outline=BG)
            if player.get('пад'):
                self.pitch.create_text(x, y, text=player['пад'], fill=BG, font=('Segoe UI', 7, 'bold'))
        ball = frame.get('мяч')
        if ball:
            x, y = point(ball['x'], ball['y'])
            self.pitch.create_oval(x-4, y-4, x+4, y+4, fill=TEXT, outline=BG)

    def close(self):
        if self.closing:
            return
        self.closing = True
        self.app.exit_event.set()
        self.connection.configure(text='Сохраняем результаты…', fg=MUTED)


def run(app, address, options, collect):
    root = tk.Tk()
    dashboard = Dashboard(root, app, address, options)
    failures = []

    def capture():
        try:
            collect(options, app)
        except Exception as error:
            failures.append(error)

    collector = threading.Thread(target=capture, name='match-collector')
    collector.start()

    def wait_for_capture():
        if collector.is_alive():
            root.after(150, wait_for_capture)
            return
        if failures:
            messagebox.showerror('Goal 4 Tracker', str(failures[0]), parent=root)
        root.destroy()

    root.after(150, wait_for_capture)
    try:
        root.mainloop()
    finally:
        app.exit_event.set()
        collector.join()
        dashboard.request.put(None)
        dashboard.worker.join()
        if dashboard.stream:
            dashboard.stream.close()
    if failures:
        raise failures[0]
    return 0
