"""英文配音（美國版，P5）：Kokoro 唸英文 → Seed-VC 轉成使用者本人的音色 → 修整音量 → 後製。用 seed-vc-env 的 python 執行。

  POPNEWS_REGION=us <seed-vc-env>/python pipeline/tts_en.py [代號] [--reuse-vc]

輸入：work/<地區>/<代號>/script.json；聲音設定在 config/regions/<地區>/region.json 的 voice。
輸出：audio/00-intro.wav、NN-storyN.wav、NN-outro.wav 與 manifest.json（格式同台灣版）。
各段串成一個檔一次轉換（只載一次模型），再依 Kokoro 的段落邊界切回去。--reuse-vc：只重做轉換之後的步驟。

聲音是使用者逐項試聽定下來的，改之前先看工作紀錄（2026-12-18～20）：
- 語速和台灣版一樣約 1.1 倍：Kokoro 的 speed=1.1 實測只短 6.5%（句間停頓不會跟著縮），後製再用 atempo 等速加快 3.3%。
- 不做去齒音：ffmpeg 的 deesser 會讓字尾 s 出現像爆音的雜音（使用者 12/20 對照試聽）。
- 不增亮、5kHz 略降、不壓縮；響度 -23.5 LUFS（英文停頓少、字較密，同樣數值聽起來比台灣版大聲，A/B 後選小 3 dB）。
- 轉換後修整音量：Seed-VC 會把用力的音節放大，整份一起轉時還會衝到滿刻度被削平（片尾 Subscribe 的爆音）。
  有削頂的段落單獨重轉一次再換回去；太突出的音節平滑地壓回一般音節的 1.8 倍以內。
"""
from __future__ import annotations

import json
import subprocess
import sys
import time

import numpy as np
import soundfile as sf

import acronym_voice as av
from common import FFMPEG_BIN, ROOT, log, region, run_date, work_dir

SR = av.KOKORO_SR
GAP = 1.0    # 段落之間的靜音（秒），切段與換段都靠它
EDGE = 0.12  # 切段時前後各留一點
CLIP_LEVEL, CLIP_SAMPLES, PEAK_RATIO = 0.99, 3, 1.8


def frame_rms(x: np.ndarray, sr: int) -> np.ndarray:
    w = int(sr * 0.05)
    return np.sqrt((x[: len(x) // w * w].reshape(-1, w) ** 2).mean(1) + 1e-12)


def main() -> int:
    args = [a for a in sys.argv if a != "--reuse-vc"]
    reuse = "--reuse-vc" in sys.argv
    key = run_date(args)
    voice = region()["voice"]
    tempo = voice["tempo"]
    post = (f"atempo={tempo},highpass=f=70,equalizer=f=300:t=q:w=1:g=-2.5,equalizer=f=5000:t=q:w=1.2:g=-2,"
            f"loudnorm=I={voice['lufs']}:TP=-1.5:LRA=11")
    ref = ROOT / voice["ref_audio"]
    if not ref.exists():
        raise RuntimeError(f"找不到參考錄音：{ref}")
    out = work_dir(key) / "audio"
    out.mkdir(parents=True, exist_ok=True)
    script = json.loads((work_dir(key) / "script.json").read_text(encoding="utf-8"))
    stories = script["stories"]
    texts = [("00-intro", script["intro"])] + [(f"{i:02d}-story{i}", s["narration"]) for i, s in enumerate(stories, 1)] \
        + [(f"{len(stories) + 1:02d}-outro", script["outro"])]

    from kokoro import KPipeline
    pipe = KPipeline(lang_code="a", repo_id="hexgrad/Kokoro-82M")
    parts, bounds, t = [], [], 0.0
    gap = np.zeros(int(GAP * SR), dtype=np.float32)
    t0 = time.time()
    for name, text in texts:
        audio = np.concatenate([r.audio.numpy() for r in pipe(text, voice=voice["kokoro_voice"], speed=voice["speed"])])
        bounds.append((name, t, t + len(audio) / SR))
        parts += [audio, gap]
        t += (len(audio) + len(gap)) / SR
    kokoro = np.concatenate(parts)
    src = out / "_kokoro.wav"
    sf.write(src, kokoro, SR)
    log(f"Kokoro 合成 {t:.1f} 秒的旁白，花 {time.time() - t0:.0f} 秒")

    t1 = time.time()
    old = sorted((out / "_vc").glob("*.wav")) if reuse else []
    vc = old[0] if old else av.convert(src, ref, out / "_vc", av.MODELS["v1"])
    log(f"Seed-VC 轉換完成，{time.time() - t1:.0f} 秒")

    v, vsr = sf.read(vc, dtype="float32")
    for name, s, e in bounds:
        i0, i1 = max(0, int((s - GAP / 2) * vsr)), int((e + GAP / 2) * vsr)
        clipped = int((np.abs(v[i0:i1]) > CLIP_LEVEL).sum())
        if clipped < CLIP_SAMPLES:
            continue
        redo_dir = out / "_redo" / name
        old = sorted(redo_dir.glob("*.wav")) if reuse else []
        if old:
            redo = old[0]
        else:
            piece = out / "_redo" / f"{name}_kokoro.wav"
            piece.parent.mkdir(parents=True, exist_ok=True)
            sf.write(piece, kokoro[max(0, int((s - GAP / 2) * SR)): int((e + GAP / 2) * SR)], SR)
            redo = av.convert(piece, ref, redo_dir, av.MODELS["v1"])
        r, rsr = sf.read(redo, dtype="float32")
        if rsr != vsr:
            raise RuntimeError(f"重轉的取樣率 {rsr} 和原本的 {vsr} 不同")
        n = min(len(r), i1 - i0)
        r = r[:n]
        a0, a1 = frame_rms(v[i0:i0 + n], vsr), frame_rms(r, vsr)
        both = (a0 > 0.02) & (a1 > 0.02)
        gain = float(np.median(a0[both] / a1[both])) if both.any() else 1.0  # 音量對齊原本那一段（中位數不受削頂的音節影響）
        r_clipped = int((np.abs(r) > CLIP_LEVEL).sum())  # 乘上音量後超出的部分，下面的音量修整會壓回去
        log(f"{name}：整份轉換時削頂 {clipped} 個取樣，單獨重轉後 {r_clipped} 個（音量 ×{gain:.2f}）")
        if r_clipped < clipped:
            v[i0:i0 + n] = r * gain  # 接點在段落之間 1 秒靜音的正中間

    from scipy.ndimage import maximum_filter1d, uniform_filter1d
    env = uniform_filter1d(maximum_filter1d(np.abs(v), int(vsr * 0.05)), int(vsr * 0.05))
    typical = float(np.percentile(env[env > 0.05], 75))
    level = uniform_filter1d(np.minimum(1.0, PEAK_RATIO * typical / np.maximum(env, 1e-6)), int(vsr * 0.04))
    log(f"音量修整：被壓的時間佔 {100 * (level < 0.98).mean():.1f}%，最多壓 {20 * np.log10(level.min()):.1f} dB")
    leveled = out / "_level.wav"
    sf.write(leveled, np.clip(v * level, -1, 1).astype(np.float32), vsr)

    posted = out / "_post.wav"
    subprocess.run([str(FFMPEG_BIN / "ffmpeg.exe"), "-hide_banner", "-loglevel", "error", "-y", "-i", str(leveled),
                    "-af", post, "-ar", "44100", "-ac", "1", str(posted)], check=True)
    a, sr = sf.read(posted, dtype="float32")
    segments = []
    for name, s, e in bounds:
        clip = a[max(0, int((s / tempo - EDGE) * sr)): int((e / tempo + EDGE) * sr)]
        sf.write(out / f"{name}.wav", clip, sr)
        segments.append({"file": f"{name}.wav", "durationSec": round(len(clip) / sr, 2)})
    (out / "manifest.json").write_text(json.dumps({"segments": segments}, indent=1), encoding="utf-8")
    log(f"配音完成：{len(segments)} 段，合計 {sum(s['durationSec'] for s in segments):.1f} 秒")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        log(f"tts_en 失敗：{exc!r}")
        raise
