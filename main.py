# simple_near_exclude_handle_gate_fastdrag_scheduledvk.py
import ctypes
from ctypes import wintypes
import time, math
import tkinter as tk
from tkinter import ttk, messagebox
from PIL import Image, ImageTk
import numpy as np
import cv2
import mss
import win32gui
import win32api
import win32con

# =========================
# DPI 보정
# =========================
try:
    ctypes.windll.user32.SetProcessDpiAwarenessContext(-4)  # Per Monitor v2
except Exception:
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        ctypes.windll.user32.SetProcessDPIAware()

# =========================
# 창/경계 유틸
# =========================
DWMWA_EXTENDED_FRAME_BOUNDS = 9
dwmapi = ctypes.windll.dwmapi
user32 = ctypes.windll.user32

def get_window_bounds(hwnd):
    rect = wintypes.RECT()
    try:
        res = dwmapi.DwmGetWindowAttribute(
            wintypes.HWND(hwnd),
            ctypes.c_uint(DWMWA_EXTENDED_FRAME_BOUNDS),
            ctypes.byref(rect),
            ctypes.sizeof(rect),
        )
        if res == 0:
            return rect.left, rect.top, rect.right, rect.bottom
    except Exception:
        pass
    l, t, r, b = win32gui.GetWindowRect(hwnd)
    return l, t, r, b

def is_window_capturable(hwnd):
    if not win32gui.IsWindowVisible(hwnd):
        return False
    title = win32gui.GetWindowText(hwnd)
    if not title or not title.strip():
        return False
    cls = win32gui.GetClassName(hwnd)
    if cls in {"Shell_TrayWnd", "Progman", "Button", "MSCTFIME UI"}:
        return False
    return True

def list_windows():
    wins = []
    def enum_handler(hwnd, _):
        if is_window_capturable(hwnd):
            wins.append((win32gui.GetWindowText(hwnd), hwnd))
    win32gui.EnumWindows(enum_handler, None)
    wins.sort(key=lambda x: x[0].lower())
    return wins

# =========================
# 입력 유틸 (마우스/키보드)
# =========================
def move_mouse_to_window_rel(hwnd, relx, rely):
    l, t, r, b = get_window_bounds(hwnd)
    w, h = max(1, r - l), max(1, b - t)
    x = int(l + w * relx)
    y = int(t + h * rely)
    win32api.SetCursorPos((x, y))
    return x, y, l, t, r, b

def drag_vertical_to_bottom(hwnd, start_relx, start_rely, bottom_margin_px=20, steps=10, step_sleep=0.005):
    """
    타깃 지점에서 창 하단 - bottom_margin_px 까지 세로 드래그.
    - steps: 이동을 나눠 부드럽게
    """
    sx, sy, l, t, r, b = move_mouse_to_window_rel(hwnd, start_relx, start_rely)
    # 목적 y (창 하단 - margin)
    y_end = max(t + 1, min(b - bottom_margin_px, b - 1))
    # 시작점이 너무 아래면 최소 드래그 길이 확보
    if y_end <= sy:
        y_end = min(b - 1, sy + 10)
    win32api.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    # 부드럽게 이동
    dy = y_end - sy
    for i in range(1, max(1, steps) + 1):
        y = int(sy + dy * (i / float(steps)))
        win32api.SetCursorPos((sx, y))
        time.sleep(step_sleep)
    win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)

def send_vk_keybd_event(vk_code: int):
    """드롭다운 방식에서 잘 동작했던 keybd_event로 F키 전송."""
    sc = user32.MapVirtualKeyW(vk_code, 0)  # MAPVK_VK_TO_VSC
    win32api.keybd_event(vk_code, sc, 0, 0)
    time.sleep(0.01)
    win32api.keybd_event(vk_code, sc, win32con.KEYEVENTF_KEYUP, 0)

# =========================
# 커서 핸들 (칼 커서 확인)
# =========================
def get_cursor_handle_and_pos():
    try:
        flags, hcursor, (x, y) = win32gui.GetCursorInfo()
        return int(hcursor) if hcursor else None, (x, y)
    except Exception:
        return None, (0, 0)

# =========================
# 기하 유틸
# =========================
def dist_point_to_rect(px, py, rx, ry, rw, rh):
    """점-사각형 최소거리 (사각형 내부면 0)."""
    dx = max(rx - px, 0, px - (rx + rw))
    dy = max(ry - py, 0, py - (ry + rh))
    return math.hypot(dx, dy)

# =========================
# 앱 본체
# =========================
class App:
    def __init__(self, root):
        self.root = root
        self.root.title("Near-Exclude Sword-Handle Gate · Fast Drag · Dropdown F-Keys")
        self.root.minsize(1000, 680)

        # 상태
        self.sct = mss.mss()
        self.windows = list_windows()
        self.selected_hwnd = None
        self.capturing = tk.BooleanVar(value=False)

        # 배경차분(심플, 빠름)
        self.bg = cv2.createBackgroundSubtractorMOG2(history=220, varThreshold=16, detectShadows=False)
        self.morph = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5,5))

        # 파라미터
        self.update_interval_ms = 16           # ~60fps
        self.min_area = tk.IntVar(value=450)   # 최소 면적
        self.drag_interval_ms = tk.IntVar(value=90)  # 연속 드래그 간격 (기존 클릭 간격 대체)
        self.near_thresh_px = tk.IntVar(value=140)   # 배제영역 근접 임계(px)

        # 배제영역 (드래그)
        self.exclude_roi = None
        self.dragging_exclude = False
        self.drag_start = None
        self.drag_rect_preview = None

        # 커서 핸들 게이트
        self.registered_handle = None

        # 드래그 트리거 상태
        self.drag_active = False
        self.last_drag_ts = 0.0

        # 마지막 프레임 크기
        self.last_frame_w = None
        self.last_frame_h = None

        # --- 드롭다운 F키 / 주기 입력 타이머 ---
        self.fkey_var = tk.StringVar(value="F10")
        now_ms = time.time()*1000.0
        self.last_f10f11_ms = now_ms    # 600초마다 F10→F11
        self.last_f12_ms = now_ms       # 2000초마다 F12
        self.period_f10f11_ms = 600_000.0
        self.period_f12_ms = 2_000_000.0

        self.build_ui()
        self.root.after(self.update_interval_ms, self.loop)

    # ---------- UI ----------
    def build_ui(self):
        self.root.grid_rowconfigure(0, weight=0)
        self.root.grid_rowconfigure(1, weight=1)
        self.root.grid_rowconfigure(2, weight=0)
        self.root.grid_columnconfigure(0, weight=1)

        # 상단
        top = ttk.Frame(self.root, padding=10)
        top.grid(row=0, column=0, sticky="ew")

        ttk.Label(top, text="창 선택:").grid(row=0, column=0, sticky="w")
        self.combo = ttk.Combobox(top, values=[w[0] for w in self.windows], state="readonly", width=50)
        self.combo.grid(row=0, column=1, padx=6, sticky="w")
        self.combo.bind("<<ComboboxSelected>>", self.on_select_window)

        ttk.Button(top, text="새로고침", command=self.refresh_windows).grid(row=0, column=2, padx=6)
        ttk.Checkbutton(top, text="캡처 on/off", variable=self.capturing).grid(row=0, column=3, padx=10)

        ttk.Label(top, text="최소면적:").grid(row=0, column=4, padx=(16,4))
        ttk.Entry(top, textvariable=self.min_area, width=7).grid(row=0, column=5, sticky="w")

        ttk.Label(top, text="드래그 간격(ms):").grid(row=0, column=6, padx=(16,4))
        ttk.Entry(top, textvariable=self.drag_interval_ms, width=7).grid(row=0, column=7, sticky="w")

        ttk.Label(top, text="근접임계(px):").grid(row=0, column=8, padx=(16,4))
        ttk.Entry(top, textvariable=self.near_thresh_px, width=7).grid(row=0, column=9, sticky="w")

        # 미리보기
        mid = ttk.Frame(self.root, padding=(10, 0, 10, 6))
        mid.grid(row=1, column=0, sticky="nsew")
        mid.grid_rowconfigure(1, weight=1)
        mid.grid_columnconfigure(0, weight=1)

        self.preview_label = ttk.Label(mid, text="미리보기 (드래그로 '배제영역' 지정 → 근접 후보 + 칼 핸들이면 '세로 드래그' 반복)")
        self.preview_label.grid(row=0, column=0, sticky="w")

        self.canvas = tk.Label(mid, bg="#111111")
        self.canvas.grid(row=1, column=0, sticky="nsew")
        self.canvas.bind("<ButtonPress-1>", self.on_canvas_down)
        self.canvas.bind("<B1-Motion>", self.on_canvas_drag)
        self.canvas.bind("<ButtonRelease-1>", self.on_canvas_up)

        # 하단
        bottom = ttk.Frame(self.root, padding=10)
        bottom.grid(row=2, column=0, sticky="ew")

        ttk.Button(bottom, text="현재 커서 핸들 등록(칼모양일 때)", command=self.register_cursor_handle).pack(side=tk.LEFT)
        ttk.Button(bottom, text="배제영역 해제", command=self.clear_exclude_roi).pack(side=tk.LEFT, padx=(10,6))

        # 드롭다운 F키 + 보내기 버튼
        ttk.Label(bottom, text=" F키:").pack(side=tk.LEFT)
        ttk.Combobox(bottom, state="readonly",
                     values=[f"F{i}" for i in range(1,13)],
                     textvariable=self.fkey_var, width=4).pack(side=tk.LEFT, padx=(4,4))
        ttk.Button(bottom, text="보내기", command=self.send_selected_fkey).pack(side=tk.LEFT, padx=(4,0))

        ttk.Label(bottom, text="  * 600초마다 F10→F11, 2000초마다 F12 자동 입력 / 클릭 대신 '세로 드래그' 수행").pack(side=tk.LEFT, padx=12)

    # ---------- 창 선택/갱신 ----------
    def refresh_windows(self):
        self.windows = list_windows()
        self.combo["values"] = [w[0] for w in self.windows]

    def on_select_window(self, _evt=None):
        idx = self.combo.current()
        if 0 <= idx < len(self.windows):
            _, hwnd = self.windows[idx]
            self.selected_hwnd = hwnd
            self.bg = cv2.createBackgroundSubtractorMOG2(history=220, varThreshold=16, detectShadows=False)
            self.exclude_roi = None

    # ---------- 드롭다운 F키 보내기 ----------
    def send_selected_fkey(self):
        name = self.fkey_var.get().upper()  # 'F1'..'F12'
        try:
            n = int(name[1:])
            if not (1 <= n <= 12):
                raise ValueError
        except Exception:
            messagebox.showerror("오류", "유효한 F키가 아닙니다.")
            return
        vk = 0x70 + (n - 1)  # F1=0x70
        send_vk_keybd_event(vk)

    # ---------- 미리보기 좌표 → 프레임 좌표 ----------
    def preview_to_frame(self, px, py, im_w, im_h):
        cw = max(1, self.canvas.winfo_width())
        ch = max(1, self.canvas.winfo_height())
        scale = min(cw / im_w, ch / im_h)
        disp_w, disp_h = int(im_w * scale), int(im_h * scale)
        offx = (cw - disp_w) // 2
        offy = (ch - disp_h) // 2
        x = np.clip(px - offx, 0, disp_w - 1)
        y = np.clip(py - offy, 0, disp_h - 1)
        fx = int(x / max(1e-6, scale))
        fy = int(y / max(1e-6, scale))
        return fx, fy

    # ---------- 배제영역 드래그 ----------
    def on_canvas_down(self, ev):
        self.dragging_exclude = True
        self.drag_start = (ev.x, ev.y)
        self.drag_rect_preview = (ev.x, ev.y, ev.x, ev.y)

    def on_canvas_drag(self, ev):
        if not self.dragging_exclude or not self.drag_start:
            return
        x0, y0 = self.drag_start
        self.drag_rect_preview = (x0, y0, ev.x, ev.y)

    def on_canvas_up(self, ev):
        if not self.dragging_exclude or not self.drag_start:
            return
        frame = self.grab_window()
        if frame is not None:
            im_h, im_w = frame.shape[0], frame.shape[1]
            x0, y0, x1, y1 = self.drag_rect_preview
            fx0, fy0 = self.preview_to_frame(x0, y0, im_w, im_h)
            fx1, fy1 = self.preview_to_frame(x1, y1, im_w, im_h)
            x = min(fx0, fx1); y = min(fy0, fy1)
            w = abs(fx1 - fx0); h = abs(fy1 - fy0)
            if w >= 8 and h >= 8:
                self.exclude_roi = (x, y, w, h)
                self.preview_label.config(text="배제영역 설정 완료")
        self.dragging_exclude = False
        self.drag_start = None
        self.drag_rect_preview = None

    def clear_exclude_roi(self):
        self.exclude_roi = None
        self.preview_label.config(text="미리보기 (배제영역 해제됨)")

    # ---------- 칼 커서 핸들 ----------
    def register_cursor_handle(self):
        h, _ = get_cursor_handle_and_pos()
        if not h:
            messagebox.showerror("오류", "커서 핸들을 읽을 수 없습니다.")
            return
        self.registered_handle = h
        messagebox.showinfo("등록됨", f"커서 핸들 등록: {h} (칼 모양일 때 등록)")

    def is_sword_handle(self):
        if not self.registered_handle:
            return False
        h, _ = get_cursor_handle_and_pos()
        return h == self.registered_handle

    # ---------- 탐지 (여러 후보) ----------
    def detect_moving_objects(self, bgr):
        fg = self.bg.apply(bgr)
        fg = cv2.morphologyEx(fg, cv2.MORPH_OPEN, self.morph, iterations=1)
        fg = cv2.morphologyEx(fg, cv2.MORPH_DILATE, self.morph, iterations=2)
        _, mask = cv2.threshold(fg, 127, 255, cv2.THRESH_BINARY)

        cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        objs = []
        mn = int(self.min_area.get())
        H, W = mask.shape[:2]
        for c in cnts:
            x, y, w, h = cv2.boundingRect(c)
            area = w * h
            if area < mn:
                continue
            cx, cy = x + w // 2, y + h // 2
            objs.append((x, y, w, h, cx, cy, area))
        return objs, mask

    # ---------- 후보 선택: 배제영역 근접 + 임계 ----------
    def pick_target_near_exclude(self, objs):
        if not objs or self.exclude_roi is None:
            return None
        rx, ry, rw, rh = self.exclude_roi
        near = []
        for (x, y, w, h, cx, cy, area) in objs:
            d = dist_point_to_rect(cx, cy, rx, ry, rw, rh)
            if d <= int(self.near_thresh_px.get()):
                near.append((d, -area, (x, y, w, h, cx, cy, area)))
        if not near:
            return None
        near.sort(key=lambda t: (t[0], t[1]))  # 거리 우선, 동률이면 면적 큰 것
        return near[0][2]

    # ---------- 캡처 ----------
    def grab_window(self):
        if not self.selected_hwnd:
            return None
        try:
            l, t, r, b = get_window_bounds(self.selected_hwnd)
            w, h = max(0, r - l), max(0, b - t)
            if w < 5 or h < 5:
                return None
            bbox = {"left": int(l), "top": int(t), "width": int(w), "height": int(h)}
            return np.array(self.sct.grab(bbox))  # BGRA
        except Exception:
            return None

    # ---------- 주기 입력(F10/F11/F12) ----------
    def maybe_fire_scheduled_fn_keys(self):
        now = time.time() * 1000.0
        if now - self.last_f10f11_ms >= self.period_f10f11_ms:
            send_vk_keybd_event(0x79)  # F10
            time.sleep(0.05)
            send_vk_keybd_event(0x7A)  # F11
            self.last_f10f11_ms = now
        if now - self.last_f12_ms >= self.period_f12_ms:
            send_vk_keybd_event(0x7B)  # F12
            self.last_f12_ms = now

    # ---------- 메인 루프 ----------
    def loop(self):
        try:
            # 주기 입력은 항상 동작
            self.maybe_fire_scheduled_fn_keys()

            if self.capturing.get() and self.selected_hwnd:
                frame = self.grab_window()
                if frame is not None:
                    bgr = frame[:, :, :3]
                    H, W = bgr.shape[:2]
                    self.last_frame_w, self.last_frame_h = W, H

                    # 1) 움직임 후보
                    objs, _ = self.detect_moving_objects(bgr)
                    # 2) 배제영역 근접 후보만
                    target = self.pick_target_near_exclude(objs)

                    if target is not None:
                        x, y, w, h, cx, cy, area = target
                        relx = cx / max(1, W)
                        rely = cy / max(1, H)
                        # 마우스 이동 (시작점 정렬)
                        move_mouse_to_window_rel(self.selected_hwnd, relx, rely)
                        # 칼 핸들이면 빠른 '세로 드래그' 수행 가능 상태
                        self.drag_active = self.is_sword_handle()
                    else:
                        self.drag_active = False

                    # 반복 드래그(칼 핸들일 때만)
                    if self.drag_active:
                        now = time.time() * 1000.0
                        if now - self.last_drag_ts >= float(self.drag_interval_ms.get()):
                            # 현재 타깃 기준으로 드래그
                            drag_vertical_to_bottom(self.selected_hwnd, relx, rely, bottom_margin_px=20, steps=10, step_sleep=0.006)
                            self.last_drag_ts = now

                    # 미리보기(간단 표시)
                    vis = bgr.copy()
                    if target is not None:
                        x, y, w, h, cx, cy, area = target
                        cv2.rectangle(vis, (x, y), (x + w, y + h), (0, 255, 0), 2)
                        cv2.circle(vis, (cx, cy), 3, (0, 0, 255), -1)
                    if self.exclude_roi is not None:
                        ex, ey, ew, eh = self.exclude_roi
                        cv2.rectangle(vis, (ex, ey), (ex + ew, ey + eh), (180, 80, 80), 2)
                        cv2.putText(vis, "EXCLUDE (anchor)", (ex, max(0, ey - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (180,80,80), 2)
                    if self.drag_rect_preview is not None and self.last_frame_w and self.last_frame_h:
                        px0, py0, px1, py1 = self.drag_rect_preview
                        fx0, fy0 = self.preview_to_frame(px0, py0, self.last_frame_w, self.last_frame_h)
                        fx1, fy1 = self.preview_to_frame(px1, py1, self.last_frame_w, self.last_frame_h)
                        x0, y0 = min(fx0, fx1), min(fy0, fy1)
                        x1, y1 = max(fx0, fx1), max(fy0, fy1)
                        cv2.rectangle(vis, (x0, y0), (x1, y1), (255, 200, 0), 2)

                    vis_rgb = cv2.cvtColor(vis, cv2.COLOR_BGR2RGB)
                    im = Image.fromarray(vis_rgb)
                    cw = max(200, self.canvas.winfo_width())
                    ch = max(150, self.canvas.winfo_height())
                    im.thumbnail((cw, ch), Image.LANCZOS)
                    tk_im = ImageTk.PhotoImage(im)
                    self.canvas.image = tk_im
                    self.canvas.configure(image=tk_im, text="")
                else:
                    self.canvas.configure(image="", text="캡처 실패/창 최소화")
                    self.drag_active = False
            else:
                self.canvas.configure(image="", text="캡처 비활성")
                self.drag_active = False
        except Exception as e:
            self.canvas.configure(image="", text=f"오류: {e}")

        self.root.after(self.update_interval_ms, self.loop)

# =========================
# 실행
# =========================
def main():
    root = tk.Tk()
    try:
        style = ttk.Style()
        if "vista" in style.theme_names():
            style.theme_use("vista")
    except Exception:
        pass
    root.geometry("1000x680+100+100")
    app = App(root)
    root.mainloop()

if __name__ == "__main__":
    main()
