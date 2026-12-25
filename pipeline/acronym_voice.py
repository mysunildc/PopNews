"""英文縮寫的美式唸法，轉成使用者的音色（ARCHITECTURE.md 的 P10，外部方塊 X6）。

GPT-SoVITS 只用中文訓練，逐字母唸的縮寫（ADR、OTP）每個字母都重音、語調亂跳（使用者 2026-12-11 試聽：
「A 突然上揚」「O 突然很大聲」）。改成：
  1. Kokoro（英文 TTS，美式男聲）把縮寫放在三種英文句子中間唸，縮寫才有句中自然的語調；
     用它給的字詞時間點只剪出縮寫那一段。
  2. Seed-VC 用使用者的參考錄音把音色換掉；不帶音高與帶音高的兩種模型各轉一次，
     每個縮寫得到 6 個候選，存在 voice/acronyms/<縮寫>/（使用者的聲音，不進 git）。
  3. 挑哪一版、音量、接進中文句子、回聽檢查，都在 tts.py 做（要用到前後的中文）。

必須用 Seed-VC 的虛擬環境執行（tts.py 遇到新的縮寫會自動呼叫）：
  ~/tools/seed-vc-env/.venv/Scripts/python.exe pipeline/acronym_voice.py ADR OTP
Seed-VC：Plachtaa/seed-vc（GPL-3.0，已封存）commit 51383efd921027683c89e5348211d93ff12ac2a8，
程式在 ~/tools/seed-vc-src，模型下載到它的 checkpoints/。torch 2.6 以上 torch.load 預設只載權重。
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "voice" / "acronyms"
SEEDVC_SRC = Path(os.environ.get("SEEDVC_SRC", Path.home() / "tools" / "seed-vc-src"))
KOKORO_VOICE = "am_michael"
KOKORO_SR = 24000
# 縮寫放在句中、後面接一般名詞：縮寫結尾不會是句尾的降調，比較像中文句子裡的唸法（2026-12-11 試聽選定）
CARRIERS = ["We checked the {} numbers today.", "Analysts said {} figures matter.",
            "Officials discussed the {} rule again."]
CARRIER_GAP_SEC = 0.6
MARGIN_SEC = 0.03  # 剪下縮寫時前後多留一點，tts.py 會再依音量修掉
MODELS = {"v1": [], "f0": ["--f0-condition", "True", "--auto-f0-adjust", "True"]}
VC_TIMEOUT = 3600


def log(msg: str) -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from common import log as common_log
    common_log(msg)


def kokoro_source(names: list[str], out: Path) -> dict:
    """每個縮寫唸三句英文，串成一個檔；回傳每段縮寫在檔裡的起訖秒數。"""
    import numpy as np
    import soundfile as sf
    from kokoro import KPipeline
    pipe = KPipeline(lang_code="a", repo_id="hexgrad/Kokoro-82M")
    parts, marks, t = [], {}, 0.0
    gap = np.zeros(int(CARRIER_GAP_SEC * KOKORO_SR), dtype=np.float32)
    for name in names:
        for i, carrier in enumerate(CARRIERS):
            for r in pipe(carrier.format(name), voice=KOKORO_VOICE):
                tok = next((x for x in r.tokens if x.text == name and x.start_ts is not None), None)
                audio = r.audio.numpy()
                if tok is not None:
                    marks[f"{name}-{i}"] = [t + tok.start_ts, t + tok.end_ts]
                parts += [audio, gap]
                t += (len(audio) + len(gap)) / KOKORO_SR
    sf.write(out, np.concatenate(parts), KOKORO_SR)
    return marks


def convert(source: Path, ref: Path, out_dir: Path, extra: list[str]) -> Path:
    """在 Seed-VC 的目錄用子程序跑它的 inference.py（它用相對路徑找模型）。"""
    out_dir.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, str(Path(__file__).resolve()), "--seedvc", "--source", str(source), "--target", str(ref),
           "--output", str(out_dir), "--diffusion-steps", "30", "--fp16", "False", *extra]
    env = {**os.environ, "TORCH_FORCE_WEIGHTS_ONLY_LOAD": "1", "PYTHONIOENCODING": "utf-8"}
    proc = subprocess.run(cmd, cwd=SEEDVC_SRC, env=env, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=VC_TIMEOUT)
    wavs = converted(out_dir, source)
    if proc.returncode != 0 or not wavs:
        raise RuntimeError(f"Seed-VC 失敗（exit {proc.returncode}）：{(proc.stderr or proc.stdout)[-800:]}")
    return wavs[0]


def converted(out_dir: Path, source: Path) -> list[Path]:
    """out_dir 裡由 source 轉出來的檔（Seed-VC 的檔名是 vc_<來源檔名>_<參考音>_…）。
    同一個資料夾可能留著別的來源轉出來的舊檔（原聲檔改過名字），不能拿錯。"""
    return sorted(out_dir.glob(f"vc_{source.stem}_*.wav"))


def run_seedvc(args: list[str]) -> None:
    """包一層執行 Seed-VC 的 inference.py：torchaudio 新版存檔需要 torchcodec，改用 soundfile 存。"""
    import runpy
    import soundfile as sf
    import torchaudio
    torchaudio.save = lambda path, wav, sr, *a, **k: sf.write(str(path), wav.detach().cpu().numpy().T, sr)
    repo = Path.cwd()
    sys.path.insert(0, str(repo))
    sys.argv = [str(repo / "inference.py"), *args]
    runpy.run_path(str(repo / "inference.py"), run_name="__main__")


def main(names: list[str]) -> int:
    import soundfile as sf
    voice = json.loads((ROOT / "config" / "voice.json").read_text(encoding="utf-8"))
    ref = ROOT / voice["ref_audio"]
    names = list(dict.fromkeys(names))
    work = Path(tempfile.mkdtemp(prefix="popnews-acronym-"))  # 系統暫存目錄，用完整個刪掉
    try:
        t0 = time.time()
        source = work / "source.wav"
        marks = kokoro_source(names, source)
        log(f"縮寫配音：Kokoro 唸好 {len(marks)} 句（{'、'.join(names)}），{time.time() - t0:.0f} 秒")
        outputs = {}
        for model, extra in MODELS.items():
            t1 = time.time()
            outputs[model] = convert(source, ref, work / model, extra)
            log(f"縮寫配音：Seed-VC {model} 轉換完成，{time.time() - t1:.0f} 秒")
        for name in names:
            clips = []
            for model, wav in outputs.items():
                audio, sr = sf.read(wav, dtype="float32")
                if audio.ndim > 1:
                    audio = audio.mean(axis=1)
                for i in range(len(CARRIERS)):
                    if f"{name}-{i}" not in marks:
                        continue
                    start, end = marks[f"{name}-{i}"]
                    clip = audio[max(0, int((start - MARGIN_SEC) * sr)): int((end + MARGIN_SEC) * sr)]
                    clips.append((f"{model}-{i}.wav", clip, sr))
            if not clips:
                log(f"縮寫配音：Kokoro 沒有把 {name} 當成一個字，之後都照舊整句合成")
            folder = CACHE / name
            folder.mkdir(parents=True, exist_ok=True)
            for file, clip, sr in clips:
                sf.write(folder / file, clip, sr)
            # meta.json 代表轉過了（沒有候選也寫，tts.py 才不會每天重轉）
            (folder / "meta.json").write_text(json.dumps({
                "kokoro_voice": KOKORO_VOICE, "carriers": CARRIERS, "ref_audio": voice["ref_audio"],
                "clips": len(clips), "created": time.strftime("%Y-%m-%d %H:%M:%S")},
                ensure_ascii=False, indent=1), encoding="utf-8")
    finally:
        shutil.rmtree(work, ignore_errors=True)
    log(f"縮寫配音：{'、'.join(names)} 完成，共 {time.time() - t0:.0f} 秒")
    return 0


if __name__ == "__main__":
    if sys.argv[1:2] == ["--seedvc"]:
        run_seedvc(sys.argv[2:])
        sys.exit(0)
    if sys.platform == "win32":
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main([a for a in sys.argv[1:] if a.isascii() and a.isupper()]))
