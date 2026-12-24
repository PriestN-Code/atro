"""reeltest plug 用：一次回應四個動作（調色、音量、整支設定、跳轉）＝一個復原點；bad＝回不開放的指令（要被擋掉）。"""
import plugin_sdk as sdk


@sdk.verb("apply")
def apply(req):
    return sdk.result(message="ok", ops=[
        {"cmd": "reel.set_param", "args": {"path": "clip.color.brightness", "value": 0.2}},
        {"cmd": "reel.set_param", "args": {"path": "clip.gain", "value": 3}},
        {"cmd": "reel.set_param", "args": {"path": "settings.audio.duck_db", "value": -20}},
        {"cmd": "reel.seek", "args": {"t": 1.0}}])


@sdk.verb("bad")
def bad(req):
    return sdk.result(message="bad", ops=[{"cmd": "flow.runAll", "args": {}}, {"cmd": "reel.set_param", "args": {"path": "logic.cut.th", "value": 1}}])


sdk.main()
