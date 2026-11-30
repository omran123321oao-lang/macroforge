"""MacroForge - offline global-hotkey macro automation for Windows.
Pure Python (tkinter + ctypes), zero dependencies. Build: run build.bat."""
import sys, os, json, uuid, queue, threading, ctypes, tkinter as tk
from tkinter import filedialog, messagebox, font as tkfont

APP = 'MacroForge'
IS_WIN = sys.platform == 'win32'
DATA_DIR = os.path.join(os.environ.get('APPDATA', os.path.expanduser('~')), APP)
DATA_FILE = os.path.join(DATA_DIR, 'macros.json')

# ---------- key tables ----------
VK = {c: ord(c.upper()) for c in 'abcdefghijklmnopqrstuvwxyz'}
VK.update({d: ord(d) for d in '0123456789'})
VK.update({'f%d' % i: 0x6F + i for i in range(1, 25)})
VK.update({'num%d' % i: 0x60 + i for i in range(10)})
VK.update(space=0x20, enter=0x0D, tab=0x09, esc=0x1B, backspace=8, shift=0x10, ctrl=0x11, alt=0x12,
          lshift=0xA0, rshift=0xA1, lctrl=0xA2, rctrl=0xA3, lalt=0xA4, ralt=0xA5, up=0x26, down=0x28,
          left=0x25, right=0x27, insert=0x2D, delete=0x2E, home=0x24, end=0x23, pageup=0x21,
          pagedown=0x22, capslock=0x14)
VK.update({';': 0xBA, '=': 0xBB, ',': 0xBC, '-': 0xBD, '.': 0xBE, '/': 0xBF, '`': 0xC0,
           '[': 0xDB, '\\': 0xDC, ']': 0xDD, "'": 0xDE})
NAME = {v: k for k, v in VK.items()}
EXT = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E, 0xA3, 0xA5, 0x6F}
RESERVED = {0x77: 'arm', 0x78: 'pause', 0x7B: 'estop'}      # F8, F9, F12
BTN = ['left', 'right', 'middle']
MODES = ['once', 'toggle', 'hold']
MODE_LABEL = {'once': 'Run once', 'toggle': 'Toggle on / off', 'hold': 'Repeat while held'}

# ---------- theme ----------
BG, PANEL, PANEL2, RED, RED_H = '#09090b', '#131317', '#1d1d23', '#e11d2e', '#ff3344'
TXT, MUTED = '#f2f2f5', '#8b8b97'
KEYC, TIMEC, LOOPC, MOUSEC = '#e11d2e', '#5d5d6b', '#f0603a', '#9b1c2c'
ROW, GAP, CAP, IND, PADX = 40, 4, 16, 28, 16

# title, colour, fields (name, kind, default, prefix, suffix)
BLOCKS = {
    'tap':   ('Tap key', KEYC, [('key', 'key', 'q', '', ''), ('ms', 'int', 20, 'hold', 'ms')]),
    'down':  ('Key down', KEYC, [('key', 'key', 'shift', '', '')]),
    'up':    ('Key up', KEYC, [('key', 'key', 'shift', '', '')]),
    'hold':  ('Hold key', KEYC, [('key', 'key', 'w', '', ''), ('ms', 'int', 500, 'for', 'ms')]),
    'delay': ('Wait', TIMEC, [('ms', 'int', 100, '', 'ms')]),
    'loop':  ('Repeat', LOOPC, [('n', 'int', 3, '', 'times  (0 = forever)')]),
    'click': ('Mouse click', MOUSEC, [('btn', 'btn', 'left', '', ''), ('n', 'int', 1, '\u00d7', '')]),
    'mdown': ('Mouse down', MOUSEC, [('btn', 'btn', 'left', '', '')]),
    'mup':   ('Mouse up', MOUSEC, [('btn', 'btn', 'left', '', '')]),
    'move':  ('Move mouse', MOUSEC, [('dx', 'int', 50, 'x', ''), ('dy', 'int', 0, 'y', 'px')]),
}
PALETTE = [('KEYBOARD', ['tap', 'down', 'up', 'hold']), ('TIMING', ['delay']),
           ('LOOPS', ['loop']), ('MOUSE', ['click', 'mdown', 'mup', 'move'])]

uid = lambda: uuid.uuid4().hex[:10]


def new_block(t):
    b = {'t': t}
    for n, _, dv, _, _ in BLOCKS[t][2]:
        b[n] = dv
    if t == 'loop':
        b['body'] = []
    return b


def clean_blocks(bl):
    out = []
    for b in bl if isinstance(bl, list) else []:
        if not isinstance(b, dict) or b.get('t') not in BLOCKS:
            continue
        nb = {'t': b['t']}
        for n, kind, dv, _, _ in BLOCKS[b['t']][2]:
            v = b.get(n, dv)
            if kind == 'int':
                try: v = int(v)
                except Exception: v = dv
            elif kind == 'key': v = v if v in VK else dv
            else: v = v if v in BTN else dv
            nb[n] = v
        if b['t'] == 'loop':
            nb['body'] = clean_blocks(b.get('body'))
        out.append(nb)
    return out


def clean_macro(m):
    m = m if isinstance(m, dict) else {}
    return {'id': uid(), 'name': str(m.get('name', 'Imported macro'))[:60], 'group': str(m.get('group', ''))[:40],
            'trigger': m.get('trigger') if m.get('trigger') in VK else '',
            'mode': m.get('mode') if m.get('mode') in MODES else 'once',
            'block': bool(m.get('block', True)), 'blocks': clean_blocks(m.get('blocks'))}


def example_macro():
    seq = []
    for k in ('q', 'space', 'q', 'space'):
        t = new_block('tap'); t['key'] = k; seq.append(t)
        d = new_block('delay'); d['ms'] = 30; seq.append(d)
    return {'id': uid(), 'name': 'Q combo (Q \u2192 Space \u2192 Q \u2192 Space)', 'group': 'Examples',
            'trigger': 'q', 'mode': 'once', 'block': True, 'blocks': seq[:-1]}


def load_macros():
    try:
        with open(DATA_FILE, encoding='utf-8') as f:
            ms = [clean_macro(m) for m in json.load(f).get('macros', [])]
        return ms or [example_macro()]
    except Exception:
        return [example_macro()]


# ---------- Windows layer ----------
if IS_WIN:
    from ctypes import wintypes, Structure, Union, POINTER, c_void_p, c_ssize_t, c_int
    user32 = ctypes.WinDLL('user32', use_last_error=True)
    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    ULP = ctypes.c_size_t

    class KBDLL(Structure):
        _fields_ = [('vk', wintypes.DWORD), ('scan', wintypes.DWORD), ('flags', wintypes.DWORD),
                    ('time', wintypes.DWORD), ('extra', ULP)]

    class KI(Structure):
        _fields_ = [('vk', wintypes.WORD), ('scan', wintypes.WORD), ('flags', wintypes.DWORD),
                    ('time', wintypes.DWORD), ('extra', ULP)]

    class MI(Structure):
        _fields_ = [('dx', wintypes.LONG), ('dy', wintypes.LONG), ('data', wintypes.DWORD),
                    ('flags', wintypes.DWORD), ('time', wintypes.DWORD), ('extra', ULP)]

    class HI(Structure):
        _fields_ = [('msg', wintypes.DWORD), ('l', wintypes.WORD), ('h', wintypes.WORD)]

    class _U(Union):
        _fields_ = [('ki', KI), ('mi', MI), ('hi', HI)]

    class INPUT(Structure):
        _anonymous_ = ('u',)
        _fields_ = [('type', wintypes.DWORD), ('u', _U)]

    HOOKPROC = ctypes.WINFUNCTYPE(c_ssize_t, c_int, wintypes.WPARAM, wintypes.LPARAM)
    user32.SetWindowsHookExW.argtypes = [c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
    user32.SetWindowsHookExW.restype = c_void_p
    user32.CallNextHookEx.argtypes = [c_void_p, c_int, wintypes.WPARAM, wintypes.LPARAM]
    user32.CallNextHookEx.restype = c_ssize_t
    user32.UnhookWindowsHookEx.argtypes = [c_void_p]
    user32.SendInput.argtypes = [wintypes.UINT, POINTER(INPUT), c_int]
    user32.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
    user32.GetMessageW.argtypes = [POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
    user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, POINTER(wintypes.DWORD)]
    kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    kernel32.GetModuleHandleW.restype = wintypes.HMODULE

    def fg_is_self():
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), ctypes.byref(pid))
        return pid.value == os.getpid()

    MOUSE_FLAGS = {'left': (2, 4), 'right': (8, 16), 'middle': (0x20, 0x40)}


class Runner(threading.Thread):
    """Executes one macro on its own thread; always releases held keys on exit."""
    def __init__(self, eng, m):
        super().__init__(daemon=True)
        self.eng, self.m, self.stop = eng, m, threading.Event()
        self.held, self.active = set(), True

    def wait(self, ms):
        self.stop.wait(max(0, ms) / 1000.0)

    def key(self, vk, down):
        if not vk: return
        (self.held.add if down else self.held.discard)(('k', vk))
        self.eng.send_key(vk, down)

    def mouse(self, btn, down):
        (self.held.add if down else self.held.discard)(('m', btn))
        self.eng.send_mouse(btn, down)

    def run(self):
        self.eng.q.put(('state',))
        try:
            while not self.stop.is_set():
                self.seq(self.m['blocks'])
                if self.m.get('mode', 'once') == 'once' or not self.m['blocks']:
                    break
                self.wait(1)
        finally:
            for kind, v in list(self.held):
                self.eng.send_key(v, False) if kind == 'k' else self.eng.send_mouse(v, False)
            self.active = False
            self.eng.q.put(('state',))

    def seq(self, blocks):
        for b in list(blocks):
            if self.stop.is_set(): return
            while self.eng.paused and not self.stop.is_set():
                self.stop.wait(0.05)
            t = b['t']
            if t == 'loop':
                n, i = int(b.get('n', 1)), 0
                while (n <= 0 or i < n) and b['body'] and not self.stop.is_set():
                    self.seq(b['body']); i += 1
                    if n <= 0: self.wait(1)
            elif t == 'delay':
                self.wait(b.get('ms', 0))
            else:
                self.act(b)

    def act(self, b):
        t, vk = b['t'], VK.get(b.get('key', ''), 0)
        if t == 'tap':   self.key(vk, True); self.wait(b.get('ms', 20)); self.key(vk, False)
        elif t == 'down': self.key(vk, True)
        elif t == 'up':   self.key(vk, False)
        elif t == 'hold': self.key(vk, True); self.wait(b.get('ms', 500)); self.key(vk, False)
        elif t == 'click':
            for _ in range(max(1, b.get('n', 1))):
                if self.stop.is_set(): break
                self.mouse(b['btn'], True); self.wait(12); self.mouse(b['btn'], False); self.wait(12)
        elif t == 'mdown': self.mouse(b['btn'], True)
        elif t == 'mup':   self.mouse(b['btn'], False)
        elif t == 'move':  self.eng.move(b.get('dx', 0), b.get('dy', 0))


class Engine:
    def __init__(self, q):
        self.q, self.table, self.runners = q, {}, {}
        self.armed, self.paused, self.capturing = True, False, False
        self.held, self.swallow, self.tid = set(), set(), 0

    def rebuild(self, macros):
        self.table = {VK[m['trigger']]: m for m in macros if m.get('trigger') in VK}

    # --- sending input (scan codes so DirectInput games respond) ---
    def _send(self, i):
        if IS_WIN: user32.SendInput(1, ctypes.byref(i), ctypes.sizeof(INPUT))

    def send_key(self, vk, down):
        if not IS_WIN: return
        sc = user32.MapVirtualKeyW(vk, 0)
        f = (0 if down else 2) | (8 if sc else 0) | (1 if vk in EXT else 0)
        self._send(INPUT(1, _U(ki=KI(vk, sc, f, 0, 0))))

    def send_mouse(self, btn, down):
        if IS_WIN: self._send(INPUT(0, _U(mi=MI(0, 0, 0, MOUSE_FLAGS[btn][0 if down else 1], 0, 0))))

    def move(self, dx, dy):
        if IS_WIN: self._send(INPUT(0, _U(mi=MI(dx, dy, 0, 1, 0, 0))))

    # --- control ---
    def fire(self, m):
        r = self.runners.get(m['id'])
        if r and r.active:
            if m.get('mode') == 'toggle': r.stop.set()
            return
        r = self.runners[m['id']] = Runner(self, m)
        r.start()

    def stop_all(self):
        for r in list(self.runners.values()): r.stop.set()

    def emergency(self):
        self.armed, self.paused = False, False
        self.stop_all(); self.q.put(('state',))

    def toggle_pause(self):
        self.paused = not self.paused; self.q.put(('state',))

    def toggle_arm(self):
        self.armed = not self.armed
        if not self.armed: self.stop_all()
        self.q.put(('state',))

    # --- global keyboard hook (blocks in GetMessage -> ~0% CPU idle) ---
    def start_hook(self):
        if IS_WIN: threading.Thread(target=self._hook_thread, daemon=True).start()

    def _hook_thread(self):
        self.tid = kernel32.GetCurrentThreadId()
        self._proc = HOOKPROC(self._cb)
        h = user32.SetWindowsHookExW(13, self._proc, kernel32.GetModuleHandleW(None), 0)
        if not h:
            self.q.put(('err', 'Could not install the keyboard hook.')); return
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0: pass
        user32.UnhookWindowsHookEx(h)

    def _cb(self, n, w, l):
        try:
            if n == 0:
                k = ctypes.cast(l, POINTER(KBDLL)).contents
                if not (k.flags & 0x12) and self.handle(k.vk, w in (0x100, 0x104)):
                    return 1
        except Exception:
            pass
        return user32.CallNextHookEx(None, n, w, l)

    def handle(self, vk, down):
        if not down and vk in self.swallow:
            self.swallow.discard(vk); return True
        if self.capturing:
            if down:
                self.capturing = False; self.swallow.add(vk); self.q.put(('cap', vk)); return True
            return False
        if down and vk in RESERVED:
            a = RESERVED[vk]
            if a == 'estop': self.emergency()
            elif a == 'pause': self.toggle_pause()
            else: self.toggle_arm()
            return False
        m = self.table.get(vk)
        if m is None or not self.armed or fg_is_self():
            return False
        block = m.get('block', True)
        if down:
            if vk in self.held: return block          # auto-repeat
            self.held.add(vk); self.fire(m)
        else:
            if vk not in self.held: return False
            self.held.discard(vk)
            if m.get('mode') == 'hold':
                r = self.runners.get(m['id'])
                if r: r.stop.set()
        return block

    def shutdown(self):
        self.stop_all()
        if IS_WIN and self.tid: user32.PostThreadMessageW(self.tid, 0x12, 0, 0)


# ---------- UI ----------
class App:
    def __init__(self):
        if IS_WIN:
            try: ctypes.windll.shcore.SetProcessDpiAwareness(1)
            except Exception: pass
            try: ctypes.windll.winmm.timeBeginPeriod(1)
            except Exception: pass
        self.root = r = tk.Tk()
        r.title(APP); r.geometry('1180x720'); r.minsize(980, 600); r.configure(bg=BG)
        self.q = queue.Queue(); self.eng = Engine(self.q)
        self.macros, self.cur, self.order = load_macros(), None, []
        self.widgets, self.rows, self.drag = [], [], None
        self.cap_cb = self.cap_cancel = self.save_job = None
        self.loading = False
        self.F = tkfont.Font(family='Segoe UI', size=10)
        self.FB = tkfont.Font(family='Segoe UI', size=10, weight='bold')
        self.build()
        self.refresh_list(); self.select(self.order[0])
        self.eng.rebuild(self.macros); self.eng.start_hook()
        if not IS_WIN:
            messagebox.showwarning(APP, 'Global hotkeys only work on Windows. Editor preview mode.')
        r.protocol('WM_DELETE_WINDOW', self.close)
        self.poll()

    # ----- widgets -----
    def btn(self, parent, text, cmd, bg=PANEL2, **kw):
        b = tk.Label(parent, text=text, bg=bg, fg=TXT, padx=12, pady=6, cursor='hand2', font=self.FB, **kw)
        b._bg = bg
        b.bind('<Button-1>', lambda e: cmd())
        b.bind('<Enter>', lambda e: b.config(bg=RED_H if b._bg == RED else '#2c2c35'))
        b.bind('<Leave>', lambda e: b.config(bg=b._bg))
        return b

    def setbg(self, b, c):
        b._bg = c; b.config(bg=c)

    def build(self):
        r = self.root
        h = tk.Frame(r, bg=BG); h.pack(fill='x', padx=18, pady=(14, 10))
        tk.Label(h, text='MACRO', fg=TXT, bg=BG, font=('Segoe UI', 20, 'bold')).pack(side='left')
        tk.Label(h, text='FORGE', fg=RED, bg=BG, font=('Segoe UI', 20, 'bold')).pack(side='left')
        self.b_emg = self.btn(h, '\u26a0 EMERGENCY STOP (F12)', self.eng.emergency, bg='#7a0f19')
        self.b_pause = self.btn(h, '\u23f8 Pause (F9)', self.eng.toggle_pause)
        self.b_stop = self.btn(h, '\u25a0 Stop all', self.eng.stop_all)
        self.b_arm = self.btn(h, '\u25cf ARMED (F8)', self.eng.toggle_arm, bg=RED)
        for b in (self.b_emg, self.b_pause, self.b_stop, self.b_arm): b.pack(side='right', padx=4)
        tk.Frame(r, bg=RED, height=2).pack(fill='x')

        self.foot = tk.Label(r, bg=PANEL, fg=MUTED, anchor='w', padx=16, pady=6, font=self.F)
        self.foot.pack(side='bottom', fill='x')
        body = tk.Frame(r, bg=BG); body.pack(fill='both', expand=True)

        # sidebar
        sb = tk.Frame(body, bg=PANEL, width=270); sb.pack(side='left', fill='y'); sb.pack_propagate(False)
        tk.Label(sb, text='MY MACROS', fg=MUTED, bg=PANEL, font=self.FB).pack(anchor='w', padx=14, pady=(14, 6))
        self.lb = tk.Listbox(sb, bg=PANEL, fg=TXT, selectbackground=RED, selectforeground='white', bd=0,
                             highlightthickness=0, activestyle='none', font=self.F, exportselection=False)
        self.lb.pack(fill='both', expand=True, padx=10)
        self.lb.bind('<<ListboxSelect>>', self.on_select)
        for row in ((('+ New', self.new_macro), ('Duplicate', self.dup_macro), ('Delete', self.del_macro)),
                    (('Import', self.import_), ('Export', self.export), ('Export all', self.export_all))):
            f = tk.Frame(sb, bg=PANEL); f.pack(fill='x', padx=8, pady=3)
            for t, c in row:
                self.btn(f, t, c, bg=RED if t == '+ New' else PANEL2).pack(side='left', expand=True, fill='x', padx=2)
        tk.Frame(sb, bg=PANEL, height=8).pack()

        # main
        main = tk.Frame(body, bg=BG); main.pack(side='left', fill='both', expand=True)
        bar = tk.Frame(main, bg=PANEL); bar.pack(fill='x', padx=12, pady=12)
        self.v_name, self.v_group, self.v_block = tk.StringVar(), tk.StringVar(), tk.BooleanVar()
        self.v_name.trace_add('write', lambda *a: self.meta('name', self.v_name.get()))
        self.v_group.trace_add('write', lambda *a: self.meta('group', self.v_group.get()))
        self.v_block.trace_add('write', lambda *a: self.meta('block', self.v_block.get(), False))
        def lab(t): tk.Label(bar, text=t, fg=MUTED, bg=PANEL, font=self.F).pack(side='left', padx=(12, 4), pady=10)
        def ent(v, w):
            e = tk.Entry(bar, textvariable=v, width=w, bg=BG, fg=TXT, insertbackground=TXT, relief='flat', font=self.F)
            e.pack(side='left', ipady=4); return e
        lab('Name'); ent(self.v_name, 24)
        lab('Folder'); ent(self.v_group, 12)
        lab('Trigger key')
        self.b_trig = self.btn(bar, '', self.set_trigger, bg=BG); self.b_trig.pack(side='left')
        self.b_trig.bind('<Button-3>', lambda e: self.clear_trigger())
        lab('Mode')
        self.b_mode = self.btn(bar, '', self.cycle_mode, bg=BG); self.b_mode.pack(side='left')
        tk.Checkbutton(bar, text='Block trigger key', variable=self.v_block, bg=PANEL, fg=TXT, selectcolor=BG,
                       activebackground=PANEL, activeforeground=TXT, font=self.F, bd=0,
                       highlightthickness=0).pack(side='left', padx=12)
        self.btn(bar, '\u25b6 Test', self.test, bg=RED).pack(side='right', padx=10)

        ed = tk.Frame(main, bg=BG); ed.pack(fill='both', expand=True, padx=12, pady=(0, 10))
        pal = tk.Frame(ed, bg=PANEL, width=190); pal.pack(side='left', fill='y'); pal.pack_propagate(False)
        tk.Label(pal, text='BLOCKS  (drag or click)', fg=MUTED, bg=PANEL, font=self.FB).pack(anchor='w', padx=12, pady=(12, 2))
        for sect, types in PALETTE:
            tk.Label(pal, text=sect, fg=MUTED, bg=PANEL, font=('Segoe UI', 8, 'bold')).pack(anchor='w', padx=12, pady=(10, 2))
            for t in types:
                l = tk.Label(pal, text=BLOCKS[t][0], bg=BLOCKS[t][1], fg='white', anchor='w', padx=12, pady=7,
                             font=self.FB, cursor='fleur')
                l.pack(fill='x', padx=10, pady=2)
                l.bind('<ButtonPress-1>', lambda e, t=t: self.press(e, typ=t))
                l.bind('<B1-Motion>', self.motion); l.bind('<ButtonRelease-1>', self.release)
        self.cv = tk.Canvas(ed, bg='#0e0e12', highlightthickness=0)
        sbar = tk.Scrollbar(ed, command=self.cv.yview); self.cv.configure(yscrollcommand=sbar.set)
        sbar.pack(side='right', fill='y'); self.cv.pack(side='left', fill='both', expand=True, padx=(8, 0))
        self.cv.bind('<ButtonPress-1>', self.cv_press)
        self.cv.bind('<B1-Motion>', self.motion); self.cv.bind('<ButtonRelease-1>', self.release)
        r = self.root
        r.bind_all('<MouseWheel>', lambda e: self.cv.yview_scroll(-int(e.delta / 120), 'units'))

    # ----- macro list -----
    def fmt(self, m):
        g = (m['group'] + ' \u203a ') if m.get('group') else ''
        t = '   [%s]' % m['trigger'].upper() if m.get('trigger') else ''
        return g + m['name'] + t

    def refresh_list(self):
        self.order = sorted(self.macros, key=lambda m: ((m.get('group') or '').lower(), m['name'].lower()))
        self.lb.delete(0, 'end')
        for i, m in enumerate(self.order):
            self.lb.insert('end', self.fmt(m))
            if m is self.cur: self.lb.selection_set(i)

    def on_select(self, e):
        s = self.lb.curselection()
        if s: self.select(self.order[s[0]])

    def select(self, m):
        self.cur = m; self.loading = True
        self.v_name.set(m['name']); self.v_group.set(m.get('group', '')); self.v_block.set(m.get('block', True))
        self.loading = False
        self.refresh_meta(); self.refresh_list(); self.render()

    def refresh_meta(self):
        m = self.cur
        self.b_trig.config(text=(m['trigger'].upper() if m['trigger'] else 'click to set'))
        self.b_mode.config(text=MODE_LABEL[m['mode']])

    def meta(self, k, v, relist=True):
        if self.loading or not self.cur: return
        self.cur[k] = v; self.changed(False)
        if relist: self.refresh_list()

    def new_macro(self):
        m = {'id': uid(), 'name': 'New macro', 'group': '', 'trigger': '', 'mode': 'once', 'block': True, 'blocks': []}
        self.macros.append(m); self.changed(False); self.select(m)

    def dup_macro(self):
        if not self.cur: return
        m = clean_macro(json.loads(json.dumps(self.cur))); m['name'] += ' copy'; m['trigger'] = ''
        self.macros.append(m); self.changed(False); self.select(m)

    def del_macro(self):
        if self.cur and messagebox.askyesno(APP, 'Delete "%s"?' % self.cur['name']):
            self.macros.remove(self.cur)
            if not self.macros: self.macros.append(clean_macro({'name': 'New macro'}))
            self.changed(False); self.refresh_list(); self.select(self.order[0])

    def import_(self):
        n = 0
        for f in filedialog.askopenfilenames(filetypes=[('MacroForge macros', '*.json'), ('All files', '*.*')]):
            try:
                with open(f, encoding='utf-8') as fh: d = json.load(fh)
                items = d['macros'] if isinstance(d, dict) and 'macros' in d else d if isinstance(d, list) else [d]
                for m in items:
                    c = clean_macro(m); self.macros.append(c); self.cur = c; n += 1
            except Exception as ex:
                messagebox.showerror(APP, 'Could not import %s\n%s' % (os.path.basename(f), ex))
        if n: self.changed(False); self.select(self.cur)

    def _export(self, ms, name):
        f = filedialog.asksaveasfilename(defaultextension='.json', initialfile=name, filetypes=[('MacroForge macros', '*.json')])
        if f:
            with open(f, 'w', encoding='utf-8') as fh:
                json.dump({'app': APP, 'version': 1, 'macros': ms}, fh, indent=2, ensure_ascii=False)

    def export(self):
        if self.cur: self._export([self.cur], self.cur['name'][:30])

    def export_all(self): self._export(self.macros, 'all-macros')

    # ----- key capture -----
    def capture(self, label, done):
        if self.cap_cancel: self.cap_cancel()
        old = label.cget('text'); label.config(text='press a key\u2026'); self.eng.capturing = True
        def restore():
            try: label.config(text=old)
            except tk.TclError: pass
        def cb(name):
            if name in (None, 'esc'): restore()
            else: done(name)
        self.cap_cb, self.cap_cancel = cb, restore

    def set_trigger(self):
        def done(n):
            if any(VK[n] == k for k in RESERVED):
                messagebox.showinfo(APP, 'F8 / F9 / F12 are reserved for Arm, Pause and Emergency Stop.')
            else:
                self.cur['trigger'] = n; self.changed(False); self.refresh_list()
            self.refresh_meta()
        self.capture(self.b_trig, done)

    def clear_trigger(self):
        self.cur['trigger'] = ''; self.changed(False); self.refresh_meta(); self.refresh_list()

    def cycle_mode(self):
        m = self.cur; m['mode'] = MODES[(MODES.index(m['mode']) + 1) % 3]
        self.changed(False); self.refresh_meta()

    # ----- run controls -----
    def test(self):
        m = self.cur
        self.foot.config(text='Test starts in 2 seconds \u2013 switch to your game window now.')
        self.root.after(2000, lambda: self.eng.fire(m))

    def update_status(self):
        e = self.eng
        self.setbg(self.b_arm, RED if e.armed else '#3a3a44')
        self.b_arm.config(text='\u25cf ARMED (F8)' if e.armed else '\u25cb DISARMED (F8)')
        self.b_pause.config(text='\u25b6 Resume (F9)' if e.paused else '\u23f8 Pause (F9)')
        names = [r.m['name'] for r in e.runners.values() if r.active]
        s = ('PAUSED \u2022 ' if e.paused else '') + ('Running: ' + ', '.join(names) if names else 'Idle')
        self.foot.config(text=s + '    |    Right-click the trigger button to clear it    |    Hotkeys work while minimized')

    def poll(self):
        try:
            while True:
                m = self.q.get_nowait()
                if m[0] == 'cap':
                    cb, self.cap_cb, self.cap_cancel = self.cap_cb, None, None
                    if cb: cb(NAME.get(m[1]))
                elif m[0] == 'state': self.update_status()
                elif m[0] == 'err': messagebox.showerror(APP, m[1])
        except queue.Empty:
            pass
        self.root.after(100, self.poll)

    # ----- persistence -----
    def changed(self, rerender=True):
        self.eng.rebuild(self.macros)
        if rerender: self.render()
        if self.save_job: self.root.after_cancel(self.save_job)
        self.save_job = self.root.after(400, self.save)

    def save(self):
        try:
            os.makedirs(DATA_DIR, exist_ok=True)
            tmp = DATA_FILE + '.tmp'
            with open(tmp, 'w', encoding='utf-8') as f: json.dump({'macros': self.macros}, f, indent=1, ensure_ascii=False)
            os.replace(tmp, DATA_FILE)
        except Exception: pass

    def close(self):
        self.save(); self.eng.shutdown(); self.root.destroy()

    # ----- block editor rendering -----
    def render(self):
        c = self.cv; c.delete('all')
        for w in self.widgets:
            try: w.destroy()
            except Exception: pass
        self.widgets, self.rows = [], []
        if not self.cur: return
        y = [14]
        def walk(lst, d):
            for i, b in enumerate(lst):
                x0, y0 = PADX + d * IND, y[0]
                xe = self.draw_block(b, y0, x0)
                self.rows.append(dict(y0=y0, y1=y0 + ROW, b=b, l=lst, i=i, d=d, k='head', x0=x0, xe=xe))
                y[0] = y0 + ROW + GAP
                if b['t'] == 'loop':
                    if not b['body']:
                        c.create_text(x0 + IND + 6, y[0] + 11, text='drop blocks inside the loop', anchor='w', fill=MUTED, font=self.F)
                        y[0] += 24
                    walk(b['body'], d + 1)
                    cy = y[0]
                    c.create_rectangle(x0, y0 + ROW, x0 + 12, cy, fill=LOOPC, outline='')
                    c.create_rectangle(x0, cy, x0 + 150, cy + CAP, fill=LOOPC, outline='')
                    self.rows.append(dict(y0=cy, y1=cy + CAP, b=b, l=lst, i=i, d=d, k='end'))
                    y[0] = cy + CAP + GAP
        walk(self.cur['blocks'], 0)
        if not self.cur['blocks']:
            c.create_text(PADX + 10, 40, anchor='w', fill=MUTED, font=('Segoe UI', 12),
                          text='Drag blocks here (or click a block on the left) to build your macro.')
        c.configure(scrollregion=(0, 0, 1600, y[0] + 240))

    def draw_block(self, b, y, x0):
        title, col, fields = BLOCKS[b['t']]; c = self.cv; mid = y + ROW // 2
        rect = c.create_rectangle(x0, y, x0 + 10, y + ROW, fill=col, outline='')
        c.create_rectangle(x0 + 14, y - GAP, x0 + 40, y, fill=col, outline='')
        xs = x0 + 14
        c.create_text(xs, mid, text=title, anchor='w', fill='white', font=self.FB)
        xs += self.FB.measure(title) + 12
        for name, kind, dflt, pre, suf in fields:
            if pre:
                c.create_text(xs, mid, text=pre, anchor='w', fill='#ffd9dd', font=self.F); xs += self.F.measure(pre) + 6
            val = b.get(name, dflt)
            if kind == 'int':
                w, wd = tk.Entry(c, width=5, bg=BG, fg='white', insertbackground='white', relief='flat',
                                 justify='center', font=self.F, bd=0), 58
                w.insert(0, str(val))
                w.bind('<KeyRelease>', lambda e, b=b, n=name, w=w: self.set_int(b, n, w))
            else:
                txt = str(val).upper()
                w = tk.Label(c, text=txt, bg=BG, fg='white', font=self.FB, cursor='hand2')
                wd = max(56, self.FB.measure(txt) + 24)
                if kind == 'key': w.bind('<Button-1>', lambda e, b=b, n=name, w=w: self.edit_key(b, n, w))
                else: w.bind('<Button-1>', lambda e, b=b, n=name, w=w: self.cycle_btn(b, n, w))
            self.widgets.append(w)
            c.create_window(xs, mid, window=w, anchor='w', width=wd, height=26); xs += wd + 6
            if suf:
                c.create_text(xs, mid, text=suf, anchor='w', fill='#ffd9dd', font=self.F); xs += self.F.measure(suf) + 6
        xe = xs + 30
        c.coords(rect, x0, y, xe, y + ROW)
        c.create_text(xe - 15, mid, text='\u2715', fill='white', font=self.F)
        return xe

    def set_int(self, b, n, w):
        try: b[n] = int(w.get())
        except ValueError: return
        self.changed(False)

    def edit_key(self, b, n, w):
        def done(k): b[n] = k; self.changed()
        self.capture(w, done)

    def cycle_btn(self, b, n, w):
        b[n] = BTN[(BTN.index(b[n]) + 1) % 3]; w.config(text=b[n].upper()); self.changed(False)

    # ----- drag & drop -----
    def slot_at(self, y):
        for r in self.rows:
            if y < (r['y0'] + r['y1']) / 2:
                if r['k'] == 'end': return r['b']['body'], len(r['b']['body']), r['y0'], r['d'] + 1
                return r['l'], r['i'], r['y0'], r['d']
        if self.rows:
            r = self.rows[-1]; return r['l'], r['i'] + 1, r['y1'] + GAP, r['d']
        return self.cur['blocks'], 0, 14, 0

    def inside(self, b, lst):
        return b['body'] is lst or any(x['t'] == 'loop' and self.inside(x, lst) for x in b['body'])

    def cv_press(self, e):
        x, y = self.cv.canvasx(e.x), self.cv.canvasy(e.y)
        for r in self.rows:
            if r['k'] == 'head' and r['y0'] <= y < r['y1'] and r['x0'] <= x <= r['xe']:
                if x >= r['xe'] - 30:
                    r['l'].pop(r['i']); self.changed()
                else:
                    self.press(e, blk=r['b'], src=(r['l'], r['i']))
                return

    def press(self, e, blk=None, src=None, typ=None):
        self.drag = dict(blk=blk, src=src, typ=typ, x=e.x_root, y=e.y_root, ghost=None)

    def motion(self, e):
        d = self.drag
        if not d: return
        if d['ghost'] is None:
            if abs(e.x_root - d['x']) + abs(e.y_root - d['y']) < 6: return
            t = d['typ'] or d['blk']['t']
            g = tk.Toplevel(self.root); g.overrideredirect(True); g.attributes('-topmost', True)
            g.attributes('-alpha', 0.85)
            tk.Label(g, text=BLOCKS[t][0], bg=BLOCKS[t][1], fg='white', font=self.FB, padx=14, pady=8).pack()
            d['ghost'] = g
        d['ghost'].geometry('+%d+%d' % (e.x_root + 12, e.y_root + 8))
        c = self.cv; c.delete('ind')
        cx, cy = e.x_root - c.winfo_rootx(), e.y_root - c.winfo_rooty()
        if 0 <= cx < c.winfo_width() and 0 <= cy < c.winfo_height():
            _, _, y, dep = self.slot_at(c.canvasy(cy)); x = PADX + dep * IND
            c.create_rectangle(x, y - 3, x + 320, y - 1, fill=RED_H, outline='', tags='ind')

    def release(self, e):
        d, self.drag = self.drag, None
        self.cv.delete('ind')
        if not d: return
        if d['ghost'] is None:                       # plain click on a palette block = append
            if d['typ'] and self.cur:
                self.cur['blocks'].append(new_block(d['typ'])); self.changed()
            return
        d['ghost'].destroy()
        c = self.cv; cx, cy = e.x_root - c.winfo_rootx(), e.y_root - c.winfo_rooty()
        if not (0 <= cx < c.winfo_width() and 0 <= cy < c.winfo_height()): return
        lst, idx, _, _ = self.slot_at(c.canvasy(cy)); blk = d['blk']
        if blk is None:
            blk = new_block(d['typ'])
        else:
            sl, si = d['src']
            if blk['t'] == 'loop' and self.inside(blk, lst): return
            sl.pop(si)
            if sl is lst and si < idx: idx -= 1
        lst.insert(idx, blk); self.changed()


if __name__ == '__main__':
    App().root.mainloop()
