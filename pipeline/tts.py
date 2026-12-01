"""用 GPT-SoVITS 以使用者的聲音唸出 script.json 的每段旁白。

必須用 GPT-SoVITS 虛擬環境的 python 執行（模型與套件都在那裡）：
  ~/tools/GPT-SoVITS/.venv/Scripts/python.exe pipeline/tts.py <日期>

輸入：work/<日期>/script.json、config/voice.json（參考音與模型設定）
輸出：work/<日期>/audio/NN-段名.wav 與 manifest.json（video/scripts/build-props.mjs 會讀）
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ROOT, log, run_date, work_dir  # noqa: E402

GSV_DIR = Path(os.environ.get("GSV_DIR", Path.home() / "tools" / "GPT-SoVITS"))
# torchcodec 需要 FFmpeg 共用程式庫（BtbN win64-gpl-shared 8.1）
FFMPEG_BIN = Path(os.environ.get("FFMPEG_SHARED_BIN", Path.home() / "tools" / "ffmpeg-8.1-shared" / "bin"))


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


def to_tts_text(text: str, converter) -> str:
    """GPT-SoVITS 的中文前端以簡體訓練，轉成簡體再唸（字幕仍用原本的繁體）。"""
    return converter.convert(text) if converter else text


def synthesize(tts, voice: dict, text: str, converter) -> tuple[int, "object"]:
    ref = ROOT / voice["ref_audio"]
    inputs = {
        "text": to_tts_text(text, converter),
        "text_lang": "zh",
        "ref_audio_path": str(ref),
        "prompt_text": to_tts_text(voice["prompt_text"], converter),
        "prompt_lang": "zh",
        # cut3＝只在句號切（整句一起生成，語調較連貫）；cut5＝每個標點都切
        "text_split_method": voice.get("text_split_method", "cut3"),
        "batch_size": 1,
        "speed_factor": voice.get("speed_factor", 1.0),
        "seed": voice.get("seed", 42),
        "parallel_infer": False,
        "top_k": voice.get("top_k", 15),
        "temperature": voice.get("temperature", 1.0),
    }
    sr, audio = next(tts.run(inputs))
    return sr, normalize(audio)


PEAK_DBFS = -1.0  # 合成音量偏小（實測峰值約 -14 dBFS），每段拉到同樣的峰值


def normalize(audio):
    import numpy as np
    data = audio.astype(np.float32)
    if audio.dtype == np.int16:
        data /= 32768.0
    peak = float(np.max(np.abs(data))) if data.size else 0.0
    if peak > 0:
        data *= (10 ** (PEAK_DBFS / 20)) / peak
    return data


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

    audio_dir = out_dir / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    manifest = []
    for i, (name, text) in enumerate(segments):
        t1 = time.time()
        sr, audio = synthesize(tts, voice, text, converter)
        file = f"{i:02d}-{name}.wav"
        sf.write(audio_dir / file, audio, sr)
        dur = round(len(audio) / sr, 3)
        manifest.append({"file": file, "durationSec": dur})
        log(f"合成 {file}：{len(text)} 字 → {dur} 秒（耗時 {time.time() - t1:.0f} 秒）")

    (audio_dir / "manifest.json").write_text(
        json.dumps({"segments": manifest}, ensure_ascii=False, indent=1), encoding="utf-8")
    log(f"配音完成：{len(manifest)} 段，共 {sum(m['durationSec'] for m in manifest):.1f} 秒，總耗時 {time.time() - t0:.0f} 秒")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        log(f"tts 失敗：{exc!r}")
        raise
