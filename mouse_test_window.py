"""Run a bounded SendInput smoke test in a separate Tk window."""

import argparse
import ctypes as C
from ctypes import wintypes as W
import json
import logging
import time
import tkinter as tk

from mouse_controller import MouseController, execute_plan


def integration_test():
    from first_hs_match import CHECKPOINT
    from hs_observer.model_executor import run_mock_match
    from partial_agent.inference import PartialRecommender

    report = run_mock_match(PartialRecommender(CHECKPOINT))
    commands = []
    for event in report["events"]:
        name, payload = event["event"], event["payload"]
        if name == "observation":
            payload = {"frame": payload["frame_id"], "phase": payload["state"]["phase"]["value"],
                       "source": payload["source"]}
        elif name == "mouse_dry_run":
            commands.append(payload["command"]["kind"])
            if payload["input_sent"]:
                raise RuntimeError("Unexpected input in DRY_RUN")
        print(json.dumps({"stage": name, **payload}, ensure_ascii=False))
    passed = (report["outcome"] == "game_over"
              and set(commands) == {"click", "drag", "wait"}
              and report["summary"]["verified_actions"] == len(commands))
    print(f"{'PASS' if passed else 'FAIL'} DRY_RUN: {commands}")
    return passed, commands


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--live", action="store_true", help="Send input to this test window")
    modes.add_argument("--integration", action="store_true", help="Run the model integration in a test window")
    modes.add_argument("--integration-headless", action="store_true", help="Run the same integration without a window")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if args.integration_headless:
        passed, _ = integration_test()
        return 0 if passed else 1
    if args.integration:
        root = tk.Tk()
        root.title("AutoTavern AI to mouse | DRY_RUN")
        label = tk.Label(root, padx=20, pady=20, text="Running model on controlled observations…")
        label.pack()
        result = 1

        def show_result():
            nonlocal result
            try:
                passed, commands = integration_test()
                result = 0 if passed else 1
                label.configure(text=f"{'PASS' if passed else 'FAIL'} DRY_RUN\n" + " → ".join(commands))
            except Exception:
                logging.exception("Integration test failed")
                label.configure(text="FAIL. See console.")

        root.bind("<Escape>", lambda _: root.destroy())
        root.after(100, show_result)
        root.mainloop()
        return result
    plans = [
        {"kind": "click", "point": {"x": 60, "y": 70}},
        {"kind": "drag", "from": {"x": 80, "y": 140}, "to": {"x": 320, "y": 140}},
    ]
    if not args.live:
        controller = MouseController()
        for plan in plans:
            execute_plan(controller, plan)
        return 0

    user = C.WinDLL("user32", use_last_error=True)
    user.SetProcessDPIAware()
    user.GetAncestor.argtypes = [W.HWND, W.UINT]
    user.GetAncestor.restype = W.HWND
    root = tk.Tk()
    root.title("AutoTavern mouse test")
    canvas = tk.Canvas(root, width=420, height=210, highlightthickness=0)
    canvas.pack()
    canvas.create_text(210, 25, text="SendInput test | Escape stops")
    for x, y in ((60, 70), (80, 140), (320, 140)):
        canvas.create_oval(x - 12, y - 12, x + 12, y + 12, fill="skyblue")
    root.update_idletasks()
    controller = MouseController(user.GetAncestor(root.winfo_id(), 2), dry_run=False)
    events = []
    for sequence, label in (("<ButtonPress-1>", "down"), ("<ButtonRelease-1>", "up"),
                            ("<B1-Motion>", "drag")):
        canvas.bind(sequence, lambda event, kind=label: events.append((kind, event.x, event.y)))
    result = 1

    def stop():
        try:
            controller.emergency_stop()
        finally:
            root.destroy()

    def verify():
        nonlocal result
        expected = [("down", 60, 70), ("up", 60, 70), ("down", 80, 140), ("up", 320, 140)]
        buttons = [event for event in events if event[0] != "drag"]
        passed = len(buttons) == len(expected) and all(
            actual[0] == wanted[0] and abs(actual[1] - wanted[1]) <= 2
            and abs(actual[2] - wanted[2]) <= 2
            for actual, wanted in zip(buttons, expected)
        ) and any(event[0] == "drag" for event in events)
        logging.info("%s: %s", "PASS" if passed else "FAIL", events)
        result = 0 if passed else 1
        stop()

    def run_step(index=0):
        try:
            execute_plan(controller, plans[index])
        except (OSError, RuntimeError, ValueError):
            logging.exception("Mouse test failed")
            stop()
            return
        if index + 1 < len(plans):
            root.after(150, run_step, index + 1)
        else:
            root.after(150, verify)

    root.bind("<Escape>", lambda _: stop())
    root.protocol("WM_DELETE_WINDOW", stop)
    deadline = time.monotonic() + 8

    def wait_for_foreground():
        if controller.user.GetForegroundWindow() == controller.hwnd:
            run_step()
        elif time.monotonic() >= deadline:
            logging.error("Test window did not receive focus. No mouse input was sent.")
            stop()
        else:
            root.after(100, wait_for_foreground)

    root.lift()
    root.focus_force()
    root.after(250, wait_for_foreground)
    root.mainloop()
    return result


if __name__ == "__main__":
    raise SystemExit(main())
