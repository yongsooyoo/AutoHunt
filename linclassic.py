# click_macro_fixed_win32_pulse.py
# - F10: 현재 마우스 좌표 캡쳐 (+ 전체 스크린샷 저장)
# - 저장: 캡쳐 좌표를 작업 리스트에 추가
# - PageUp: 실행 시작
# - PageDown: 실행 중지
# - 작업 간 기본 딜레이: 20ms (0.02s)
# - 클릭이 씹힐 때 대비: 1회 작업당 클릭 펄스(pulses) 여러 번 발생

import os
import time
import threading
import tkinter as tk
from tkinter import ttk, messagebox

import keyboard
from PIL import ImageGrab

import ctypes
import win32api
import win32con

# =========================
# DPI 보정 (Per Monitor v2)
# =========================
try:
    ctypes.windll.user32.SetProcessDpiAwarenessContext(-4)  # Per Monitor v2
except Exception:
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass

# =========================
# 전역 상태
# =========================
current_position = None
task_list = []
running = False

DELAY_DEFAULT = 0.02  # 20ms

# =========================
# 클릭 펄스 (여러 번 DOWN/UP)
# =========================
def win32_click_pulse(
    x: int,
    y: int,
    pulses: int = 3,            # 한 작업당 down/up 반복 횟수
    down_up_gap: float = 0.002, # down->up 간격
    pulse_gap: float = 0.004,   # 펄스 간 간격
    jitter_px: int = 0          # 0이면 고정, 1~2면 미세 흔들림
):
    x = int(x)
    y = int(y)
    pulses = max(1, int(pulses))

    # 최초 이동
    win32api.SetCursorPos((x, y))

    for i in range(pulses):
        if jitter_px > 0:
            # 아주 약간 흔들어 "사람 입력"처럼 만들기(일부 앱에서 도움이 됨)
            jx = x + (jitter_px if (i % 2 == 0) else 0)
            jy = y + (jitter_px if (i % 2 == 1) else 0)
            win32api.SetCursorPos((jx, jy))

        win32api.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        time.sleep(max(0.0, float(down_up_gap)))
        win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        time.sleep(max(0.0, float(pulse_gap)))

# =========================
# UI thread-safe helper
# =========================
def safe_ui(root: tk.Tk, fn, *args, **kwargs):
    root.after(0, lambda: fn(*args, **kwargs))

# =========================
# UI 구성
# =========================
root = tk.Tk()
root.title("자동 클릭 매크로 (Win32 Pulse)")
root.geometry("560x620")

pos_var = tk.StringVar(value="좌표: 없음")
status_var = tk.StringVar(value="상태: 대기")
delay_var = tk.StringVar(value=str(DELAY_DEFAULT))

# 클릭 펄스 옵션
pulses_var = tk.StringVar(value="3")          # 권장 3~5
downup_gap_var = tk.StringVar(value="0.002")  # 2ms
pulse_gap_var = tk.StringVar(value="0.004")   # 4ms
jitter_var = tk.StringVar(value="0")          # 0~2

repeat_var = tk.BooleanVar(value=True)

ttk.Label(root, textvariable=pos_var).pack(pady=(12, 4))
ttk.Label(root, textvariable=status_var).pack(pady=(0, 10))

hint = ttk.Label(
    root,
    text="핫키: F10=좌표 캡쳐(+스크린샷) / [저장]=리스트 추가 / PageUp=시작 / PageDown=중지",
    foreground="#444",
)
hint.pack(pady=(0, 10))

# 옵션 프레임
opt = ttk.LabelFrame(root, text="옵션", padding=10)
opt.pack(fill="x", padx=12, pady=6)

# 작업 간 딜레이 (기본 20ms)
ttk.Label(opt, text="작업 간 딜레이(초):").grid(row=0, column=0, sticky="w")
ttk.Entry(opt, textvariable=delay_var, width=10).grid(row=0, column=1, sticky="w", padx=(8, 18))

ttk.Checkbutton(opt, text="반복 실행(중지할 때까지)", variable=repeat_var).grid(
    row=0, column=2, sticky="w"
)

# 클릭 펄스 옵션
ttk.Label(opt, text="클릭 펄스 횟수:").grid(row=1, column=0, sticky="w", pady=(10, 0))
ttk.Entry(opt, textvariable=pulses_var, width=10).grid(row=1, column=1, sticky="w", padx=(8, 18), pady=(10, 0))

ttk.Label(opt, text="Down→Up 간격(초):").grid(row=2, column=0, sticky="w", pady=(6, 0))
ttk.Entry(opt, textvariable=downup_gap_var, width=10).grid(row=2, column=1, sticky="w", padx=(8, 18), pady=(6, 0))

ttk.Label(opt, text="펄스 간 간격(초):").grid(row=3, column=0, sticky="w", pady=(6, 0))
ttk.Entry(opt, textvariable=pulse_gap_var, width=10).grid(row=3, column=1, sticky="w", padx=(8, 18), pady=(6, 0))

ttk.Label(opt, text="지터(px,0~2):").grid(row=4, column=0, sticky="w", pady=(6, 0))
ttk.Entry(opt, textvariable=jitter_var, width=10).grid(row=4, column=1, sticky="w", padx=(8, 18), pady=(6, 0))

# 리스트
listbox = tk.Listbox(root, height=18)
listbox.pack(fill=tk.BOTH, expand=True, padx=12, pady=10)

# 버튼들
btns = ttk.Frame(root)
btns.pack(fill="x", padx=12, pady=6)

def get_mouse_position():
    x, y = win32api.GetCursorPos()
    pos_var.set(f"좌표: {x}, {y}")

def capture_position():
    global current_position
    x, y = win32api.GetCursorPos()
    current_position = (int(x), int(y))

    def _ui():
        pos_var.set(f"캡쳐 좌표: {current_position[0]}, {current_position[1]}")
        status_var.set("상태: 캡쳐 완료")
    safe_ui(root, _ui)

    # 스크린샷 저장
    try:
        os.makedirs("captures", exist_ok=True)
        screenshot = ImageGrab.grab()
        screenshot.save(f"captures/capture_{x}_{y}.png")
        print(f"[OK] 캡쳐 저장: captures/capture_{x}_{y}.png")
    except Exception as e:
        print(f"[WARN] 스크린샷 저장 실패: {e}")

def save_task():
    if not current_position:
        messagebox.showwarning("안내", "먼저 F10으로 좌표를 캡쳐하세요.")
        return
    task_list.append(current_position)
    listbox.insert(tk.END, f"Click at {current_position[0]}, {current_position[1]}")
    status_var.set(f"상태: 작업 추가됨 (총 {len(task_list)}개)")

def delete_selected():
    sel = listbox.curselection()
    if not sel:
        return
    idx = sel[0]
    listbox.delete(idx)
    try:
        task_list.pop(idx)
    except Exception:
        pass
    status_var.set(f"상태: 삭제됨 (총 {len(task_list)}개)")

def clear_all():
    task_list.clear()
    listbox.delete(0, tk.END)
    status_var.set("상태: 전체 삭제됨")

ttk.Button(btns, text="마우스 위치 확인", command=get_mouse_position).pack(side="left")
ttk.Button(btns, text="저장", command=save_task).pack(side="left", padx=6)
ttk.Button(btns, text="선택 삭제", command=delete_selected).pack(side="left", padx=6)
ttk.Button(btns, text="전체 삭제", command=clear_all).pack(side="left", padx=6)

# =========================
# 파싱 유틸
# =========================
def parse_float(var: tk.StringVar, default: float, min_v: float = 0.0, max_v: float = 10.0) -> float:
    try:
        v = float(var.get().strip())
        if v < min_v:
            return min_v
        if v > max_v:
            return max_v
        return v
    except Exception:
        return default

def parse_int(var: tk.StringVar, default: int, min_v: int = 0, max_v: int = 50) -> int:
    try:
        v = int(var.get().strip())
        if v < min_v:
            return min_v
        if v > max_v:
            return max_v
        return v
    except Exception:
        return default

# =========================
# 실행 로직
# =========================
def run_tasks_loop():
    global running

    if not task_list:
        safe_ui(root, lambda: messagebox.showwarning("안내", "작업 리스트가 비어있습니다."))
        running = False
        return

    delay = parse_float(delay_var, DELAY_DEFAULT, 0.0, 5.0)  # 작업 간 딜레이
    pulses = parse_int(pulses_var, 3, 1, 20)
    downup_gap = parse_float(downup_gap_var, 0.002, 0.0, 0.05)
    pulse_gap = parse_float(pulse_gap_var, 0.004, 0.0, 0.05)
    jitter = parse_int(jitter_var, 0, 0, 3)

    safe_ui(
        root,
        lambda: status_var.set(
            f"상태: 실행중 (delay={delay:.3f}s, pulses={pulses}, d/u={downup_gap:.3f}s, pg={pulse_gap:.3f}s, jitter={jitter})"
        ),
    )

    try:
        if repeat_var.get():
            while running:
                for (x, y) in task_list:
                    if not running:
                        break
                    win32_click_pulse(
                        x, y,
                        pulses=pulses,
                        down_up_gap=downup_gap,
                        pulse_gap=pulse_gap,
                        jitter_px=jitter
                    )
                    time.sleep(delay)  # 기본 20ms
        else:
            for (x, y) in task_list:
                if not running:
                    break
                win32_click_pulse(
                    x, y,
                    pulses=pulses,
                    down_up_gap=downup_gap,
                    pulse_gap=pulse_gap,
                    jitter_px=jitter
                )
                time.sleep(delay)

    except Exception as e:
        safe_ui(root, lambda: status_var.set(f"상태: 오류 - {e}"))
    finally:
        running = False
        safe_ui(root, lambda: status_var.set("상태: 대기"))

def start_execution():
    global running
    if running:
        return
    if not task_list:
        messagebox.showwarning("안내", "작업 리스트가 비어있습니다.")
        return
    running = True
    t = threading.Thread(target=run_tasks_loop, daemon=True)
    t.start()

def stop_execution():
    global running
    running = False
    safe_ui(root, lambda: status_var.set("상태: 중지 요청됨"))

# =========================
# 전역 핫키 등록 (UI 직접 조작 금지)
# =========================
def register_hotkeys():
    try:
        keyboard.add_hotkey("F10", lambda: capture_position())
        keyboard.add_hotkey("page up", lambda: start_execution())
        keyboard.add_hotkey("page down", lambda: stop_execution())
        status_var.set("상태: 대기 (핫키 등록 완료)")
    except Exception as e:
        status_var.set("상태: 핫키 등록 실패")
        messagebox.showerror(
            "핫키 등록 실패",
            f"keyboard 훅 등록이 실패했습니다.\n"
            f"- 관리자 권한으로 실행이 필요할 수 있습니다.\n"
            f"- 오류: {e}"
        )

register_hotkeys()

def on_close():
    global running
    running = False
    try:
        keyboard.unhook_all_hotkeys()
    except Exception:
        pass
    root.destroy()

root.protocol("WM_DELETE_WINDOW", on_close)
root.mainloop()