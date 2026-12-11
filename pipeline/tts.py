"""用 GPT-SoVITS 以使用者的聲音唸出 script.json 的每段旁白。

必須用 GPT-SoVITS 虛擬環境的 python 執行（模型與套件都在那裡）：
  ~/tools/GPT-SoVITS/.venv/Scripts/python.exe pipeline/tts.py <日期>

輸入：work/<日期>/script.json、config/voice.json（參考音與模型設定）
輸出：work/<日期>/audio/NN-段名.wav 與 manifest.json（video/scripts/build-props.mjs 會讀）、
      voice-check.json（每句的回聽結果：重唸幾次、哪些字仍不清楚）

逐句合成，每句用語音辨識回聽（voice_check.py），不清楚就重唸、挑最好的一版。
config/voice.json 的 check_tries 是每句最多唸幾次（預設 5；設 0 關閉回聽）。
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import FFMPEG_BIN, ROOT, log, run_date, work_dir  # noqa: E402

GSV_DIR = Path(os.environ.get("GSV_DIR", Path.home() / "tools" / "GPT-SoVITS"))


def load_engine(voice: dict):
    """載入 GPT-SoVITS（它用相對路徑找模型，所以要切到它的目錄）。"""
    if not FFMPEG_BIN.is_dir():
        raise RuntimeError(f"找不到 FFmpeg 共用程式庫：{FFMPEG_BIN}")
    os.add_dll_directory(str(FFMPEG_BIN))
    os.environ["PATH"] = str(FFMPEG_BIN) + os.pathsep + os.environ.get("PATH", "")
    os.chdir(GSV_DIR)
    sys.path[:0] = [str(GSV_DIR), str(GSV_DIR / "GPT_SoVITS")]
    from GPT_SoVITS.TTS_infer_pack.TTS import TTS, TTS_Config  # noqa: E402
    import tw_pinyin  # noqa: E402

    log(f"台灣讀音表：改寫 {tw_pinyin.apply()} 筆（中文前端預設是大陸讀音）")
    custom = {"device": "cpu", "is_half": False, "version": voice["version"]}
    # 微調後的模型（相對於 GSV_DIR，由 voice_train.py 寫入）；沒給就用預訓練模型
    for key in ("t2s_weights_path", "vits_weights_path"):
        if voice.get(key):
            custom[key] = voice[key]
    return TTS(TTS_Config({"custom": custom}))


# 只影響發音、不影響字幕的改寫。「HI! Pop News」實測（Whisper 辨識）會被唸成「Top News」：
# 全大寫 HI 像縮寫、驚嘆號後直接接英文會吃掉 Hi；改成「Hi, Pop News!」才唸得清楚
SPEAK_AS = {"HI! Pop News 來囉": "Hi, Pop News! 來囉"}

# 固定招呼語用預錄好的一段（模型只用中文訓練，英文每次合成不穩，曾唸成「Pop Muse」）。
# voice/greeting.wav 是「Hi, Pop News! 來囉。」以 seed 7 合成、經 Whisper 辨識確認的版本（不進 git）；
# 檔案不在時退回整句合成
GREETING = "HI! Pop News 來囉，"
GREETING_WAV = ROOT / "voice" / "greeting.wav"
GREETING_GAP_SEC = 0.12


def synthesize_intro(tts, voice: dict, text: str, converter, checker=None, report=None) -> tuple[int, "object"]:
    """開場段＝（選填的 hook）＋招呼語＋日期。招呼語用預錄的那段，前後的文字各自合成再接起來。"""
    if not (GREETING in text and GREETING_WAV.exists()):
        return synthesize(tts, voice, text, converter, checker, report)
    import numpy as np
    import soundfile as sf
    greet, gsr = sf.read(GREETING_WAV, dtype="float32")
    hook, rest_text = text.split(GREETING, 1)
    sr, rest = synthesize(tts, voice, rest_text, converter, checker, report)
    if gsr != sr or greet.ndim != 1:
        raise RuntimeError(f"{GREETING_WAV.name} 格式不符（{gsr} Hz、{greet.ndim} 聲道；需要 {sr} Hz 單聲道）")
    pieces = [greet, np.zeros(int(GREETING_GAP_SEC * sr), dtype=np.float32), rest]
    if hook.strip():
        hook_report: list = []
        _, hook_audio = synthesize(tts, voice, hook, converter, checker, hook_report)
        if report is not None:
            report[:0] = hook_report  # 回聽紀錄照唸的順序排
        pieces[:0] = [hook_audio, np.zeros(int(SENTENCE_GAP_SEC * sr), dtype=np.float32)]
    return sr, normalize(np.concatenate(pieces))


def to_tts_text(text: str, converter) -> str:
    """GPT-SoVITS 的中文前端以簡體訓練，轉成簡體再唸（字幕仍用原本的繁體）。"""
    for shown, spoken in SPEAK_AS.items():
        text = text.replace(shown, spoken)
    return converter.convert(text) if converter else text


SENTENCE_GAP_SEC = 0.3  # 句間停頓，與 GPT-SoVITS 自己切句時的預設相同
# 英文字母沒唸對的句子最多唸幾次（超過平常的次數後，只有英文還沒對才繼續）。模型只學過中文，逐字母唸的縮寫（美式唸法，ADR 唸 A-D-R）常有字母唸歪：
# 實測同一句各唸 6 次，ADR 唸對 3 次、OTP 只對 1 次（2026-12-11），所以多給幾次機會挑唸對的
LATIN_TRIES = 12
DEFAULT_TRIES = 5       # 每句最多唸幾次。實測「季報」8 次裡只有 2 次唸對，3 次不夠（2026-12-05）
MIN_SENTENCE_CHARS = 8  # 太短的句子單獨合成容易不穩，併到前一句


def split_sentences(text: str) -> list[str]:
    """在全形句號、驚嘆號、問號後切開；逗號不切（整句一起生成語調較連貫）。
    半形的 ! ? 不切，招呼語「HI! Pop News」才不會被拆開。"""
    merged: list[str] = []
    for part in re.split(r"(?<=[。！？])(?![」』）”])", text):  # 後面緊接下引號就不切，引號才不會落到下一句開頭
        if not part.strip():
            continue
        if merged and (len(part) < MIN_SENTENCE_CHARS or len(merged[-1]) < MIN_SENTENCE_CHARS):
            merged[-1] += part
        else:
            merged.append(part)
    return merged


def synthesize_once(tts, voice: dict, tts_text: str, prompt_text: str, seed: int) -> tuple[int, "object"]:
    """合成一句，回傳（取樣率、未調整音量的 float32）。"""
    import numpy as np
    inputs = {
        "text": tts_text,
        "text_lang": "zh",
        "ref_audio_path": str(ROOT / voice["ref_audio"]),
        "prompt_text": prompt_text,
        "prompt_lang": "zh",
        # cut3＝只在句號切；這裡已經逐句送，只是避免它再照逗號切
        "text_split_method": voice.get("text_split_method", "cut3"),
        "batch_size": 1,
        "speed_factor": voice.get("speed_factor", 1.0),
        "seed": seed,
        "parallel_infer": False,
        "top_k": voice.get("top_k", 15),
        "temperature": voice.get("temperature", 1.0),
    }
    sr, audio = next(tts.run(inputs))
    data = audio.astype(np.float32)
    if audio.dtype == np.int16:
        data /= 32768.0
    return sr, data


def synthesize(tts, voice: dict, text: str, converter, checker=None, report=None) -> tuple[int, "object"]:
    """逐句合成；有 checker 時每句回聽，分數不是 0 就重唸（最多 check_tries 次），留分數最低的一版。

    report 是 list，會附加每句的 {"text", "tries", "score", "unclear"}。
    """
    import numpy as np
    prompt_text = to_tts_text(voice["prompt_text"], converter)
    seed = voice.get("seed", 42)
    tries = max(1, voice.get("check_tries", DEFAULT_TRIES)) if checker else 1
    pieces, sr = [], 0
    for sentence in split_sentences(text):
        tts_text = to_tts_text(sentence, converter)
        best = None
        sentence_tries = max(tries, LATIN_TRIES) if checker and re.search(r"[A-Za-z]", tts_text) else tries
        for attempt in range(sentence_tries):
            sr, audio = synthesize_once(tts, voice, tts_text, prompt_text, seed + attempt)
            result = {"score": 0, "unclear": []}
            if checker:
                try:  # 回聽出錯就當作通過，不擋配音
                    result = checker.check(tts_text, normalize(audio), sr)
                except Exception as exc:
                    log(f"回聽失敗，這句不檢查：{exc!r}")
            rank = lambda r: (r.get("latin_missed", 0), r["score"])  # 先求英文字母唸對，再比其他
            if best is None or rank(result) < rank(best[1]):
                best = (audio, result)
            if result["score"] == 0:
                break
            if attempt + 1 >= tries and not best[1].get("latin_missed"):
                break  # 平常的次數用完，剩下的不是英文字母的問題
        if report is not None and checker:
            report.append({"text": sentence, "tries": attempt + 1, "score": best[1]["score"],
                           "unclear": best[1]["unclear"], "heard": best[1].get("heard", "")})
        if pieces:
            pieces.append(np.zeros(int(SENTENCE_GAP_SEC * sr), dtype=np.float32))
        pieces.append(best[0])
    if not pieces:
        raise RuntimeError(f"旁白是空的，無法合成：{text!r}")
    return sr, normalize(np.concatenate(pieces))


PEAK_DBFS = -1.0  # 合成音量偏小（實測峰值約 -14 dBFS），每段拉到同樣的峰值


def normalize(audio):
    import numpy as np
    data = audio.astype(np.float32)
    peak = float(np.max(np.abs(data))) if data.size else 0.0
    if peak > 0:
        data *= (10 ** (PEAK_DBFS / 20)) / peak
    return data


HUM_HIGHPASS_HZ = 100       # 這以下幾乎沒有人聲，只有哼聲
HUM_NOTCH_HZ = (120, 180)   # 60 Hz 的倍頻，落在人聲範圍內，用很窄的陷波只挖掉那一條
HUM_NOTCH_Q = 30


def dehum(audio, sr: int):
    """濾掉電源哼聲。訓練用的錄音帶著 60 Hz 哼聲（安靜處約 -47 dBFS，實測 2026-12-05），
    模型照樣學了進去；句間停頓又是全靜音，哼聲一開一關聽起來像雜音。"""
    from scipy import signal
    out = signal.sosfiltfilt(signal.butter(4, HUM_HIGHPASS_HZ, "highpass", fs=sr, output="sos"), audio)
    for hz in HUM_NOTCH_HZ:
        b, a = signal.iirnotch(hz, HUM_NOTCH_Q, fs=sr)
        out = signal.filtfilt(b, a, out)
    return out.astype("float32")


def main() -> int:
    day = run_date(sys.argv)
    out_dir = work_dir(day)
    script_file = out_dir / "script.json"
    if not script_file.exists():
        raise RuntimeError(f"找不到 {script_file}，請先跑 write_script.py")
    script = json.loads(script_file.read_text(encoding="utf-8"))
    voice = json.loads((ROOT / "config" / "voice.json").read_text(encoding="utf-8"))

    segments = [("intro", script["intro"])]
    segments += [(f"story{i + 1}", s["narration"]) for i, s in enumerate(script["stories"])]
    segments.append(("outro", script["outro"]))

    import soundfile as sf
    try:
        from opencc import OpenCC
        converter = OpenCC("t2s")
    except ImportError:
        converter = None
        log("找不到 opencc，旁白不轉簡體直接合成")

    t0 = time.time()
    tts = load_engine(voice)
    log(f"GPT-SoVITS 模型載入完成（{voice['version']}），{time.time() - t0:.0f} 秒")

    checker = None
    if voice.get("check_tries", DEFAULT_TRIES) > 0:
        try:  # 回聽只是加分，載不起來就照舊合成，不擋每日排程
            from voice_check import Checker
            checker = Checker()
        except Exception as exc:
            log(f"回聽檢查無法啟用，直接合成：{exc!r}")

    audio_dir = out_dir / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    manifest, checks = [], {}
    for i, (name, text) in enumerate(segments):
        t1 = time.time()
        speak = synthesize_intro if name == "intro" else synthesize
        report: list[dict] = []
        sr, audio = speak(tts, voice, text, converter, checker, report)
        audio = normalize(dehum(audio, sr))
        file = f"{i:02d}-{name}.wav"
        sf.write(audio_dir / file, audio, sr)
        dur = round(len(audio) / sr, 3)
        manifest.append({"file": file, "durationSec": dur})
        checks[file] = report
        note = ""
        if checker:
            retried = sum(r["tries"] > 1 for r in report)
            unclear = [u for r in report for u in r["unclear"]]
            note = f"；重唸 {retried} 句；" + ("仍不清楚：" + "、".join(unclear) if unclear else "回聽都對")
        log(f"合成 {file}：{len(text)} 字 → {dur} 秒（耗時 {time.time() - t1:.0f} 秒{note}）")

    (audio_dir / "manifest.json").write_text(
        json.dumps({"segments": manifest}, ensure_ascii=False, indent=1), encoding="utf-8")
    if checker:
        (audio_dir / "voice-check.json").write_text(
            json.dumps(checks, ensure_ascii=False, indent=1), encoding="utf-8")
    log(f"配音完成：{len(manifest)} 段，共 {sum(m['durationSec'] for m in manifest):.1f} 秒，總耗時 {time.time() - t0:.0f} 秒")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        log(f"tts 失敗：{exc!r}")
        raise
