"""英文配音（美國版，P5）：Gemini 語音模型（或 Kokoro）唸英文 → Seed-VC 轉成使用者本人的音色 → 修整音量 → 後製。用 seed-vc-env 的 python 執行。

  POPNEWS_REGION=us <seed-vc-env>/python pipeline/tts_en.py [代號] [--reuse-vc]

輸入：work/<地區>/<代號>/script.json；聲音設定在 config/regions/<地區>/region.json 的 voice。
輸出：audio/00-intro.wav、NN-storyN.wav、NN-outro.wav 與 manifest.json（格式同台灣版）。
各段串成一個檔一次轉換（只載一次模型），再依原聲的段落邊界切回去。--reuse-vc：只重做轉換之後的步驟。

誰唸英文（voice 的 engine）：
- gemini：Gemini 語音模型照 gemini_style 描述的語氣唸（現代新聞主播）。使用者 2026-12-25 說 Kokoro 唸起來像 1950 年代的人，
  對照試聽後選這個。語速由模型自己決定，不再另外加快。免費額度一天只有 10 次，所以整集一次唸完，
  再用語音辨識切回各段（align_en.py，在 GPT-SoVITS 的環境跑）。唸不出來或切不準就整集退回 Kokoro，不讓當集開天窗。
- kokoro（沒設 engine 時）：本機的 Kokoro，語調偏平、每分鐘約 145 字。

聲音是使用者逐項試聽定下來的，改之前先看工作紀錄（2026-12-18～20）：
- Kokoro 的語速和台灣版一樣約 1.1 倍：Kokoro 的 speed=1.1 實測只短 6.5%（句間停頓不會跟著縮），後製再用 atempo 等速加快 3.3%。
- 不做去齒音：ffmpeg 的 deesser 會讓字尾 s 出現像爆音的雜音（使用者 12/20 對照試聽）。
- 不增亮、5kHz 略降、不壓縮；響度 -23.5 LUFS（英文停頓少、字較密，同樣數值聽起來比台灣版大聲，A/B 後選小 3 dB）。
- 轉換後修整音量：Seed-VC 會把用力的音節放大，整份一起轉時還會衝到滿刻度被削平（片尾 Subscribe 的爆音）。
  有削頂的段落單獨重轉一次再換回去；太突出的音節平滑地壓回一般音節的 1.8 倍以內。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import soundfile as sf

import acronym_voice as av
from common import FFMPEG_BIN, ROOT, log, region, run_date, work_dir

SR = av.KOKORO_SR
GAP = 1.0    # 段落之間的靜音（秒），切段與換段都靠它
EDGE = 0.12  # 切段時前後各留一點
CLIP_LEVEL, CLIP_SAMPLES, PEAK_RATIO = 0.99, 3, 1.8
GSV_PY = Path(os.environ.get("GSV_DIR", Path.home() / "tools" / "GPT-SoVITS")) / ".venv" / "Scripts" / "python.exe"
BREAK = " <long pause> "    # 段落之間請 Gemini 停久一點，切段比較穩
SEC_PER_WORD = (0.15, 0.9)  # 一段聲音的長度除以字數落在這範圍外，表示唸漏或多唸了一大段


def frame_rms(x: np.ndarray, sr: int) -> np.ndarray:
    w = int(sr * 0.05)
    return np.sqrt((x[: len(x) // w * w].reshape(-1, w) ** 2).mean(1) + 1e-12)


def trim_silence(audio: np.ndarray, sr: int, pad: float = 0.05) -> np.ndarray:
    """去掉頭尾的靜音（各留一點），段落之間的停頓由 GAP 統一給。"""
    loud = np.flatnonzero(np.abs(audio) > 0.01)
    if not len(loud):
        raise RuntimeError("整段都是靜音")
    return audio[max(0, loud[0] - int(pad * sr)): loud[-1] + int(pad * sr)]


def gemini_parts(texts: list[tuple[str, str]], voice: dict, out) -> list[np.ndarray]:
    """整集一次請 Gemini 唸完，再切回各段。"""
    import gemini
    whole, script, cuts_file = out / "_gemini.wav", out / "_gemini_texts.json", out / "_gemini_cuts.json"
    whole.write_bytes(gemini.speak(BREAK.join(text for _, text in texts), voice["gemini_model"], voice["gemini_voice"],
                                   voice["gemini_style"]))
    script.write_text(json.dumps([text for _, text in texts]), encoding="utf-8")
    cuts_file.unlink(missing_ok=True)
    proc = subprocess.run([str(GSV_PY), str(Path(__file__).with_name("align_en.py")), str(whole), str(script), str(cuts_file)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900)
    if proc.returncode != 0 or not cuts_file.exists():
        raise RuntimeError(f"切段失敗：{(proc.stderr or proc.stdout).strip()[-300:]}")
    found = json.loads(cuts_file.read_text(encoding="utf-8"))
    audio, sr = sf.read(whole, dtype="float32")
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
    if sr != SR:
        raise RuntimeError(f"取樣率是 {sr}，不是 {SR}")
    edges = [0, *(int(c * sr) for c in found["cuts"]), len(audio)]
    parts = []
    for (name, text), i0, i1 in zip(texts, edges, edges[1:]):
        piece = trim_silence(audio[i0:i1], sr)
        per_word = len(piece) / sr / max(1, len(text.split()))
        if not SEC_PER_WORD[0] <= per_word <= SEC_PER_WORD[1]:
            raise RuntimeError(f"{name} 每個字 {per_word:.2f} 秒，長度不合理")
        parts.append(piece)
    log(f"Gemini 唸完整集 {len(audio) / sr:.1f} 秒，切成 {len(parts)} 段（聽出 {found['coverage']:.0%} 的字）")
    return parts


def reusable(out_dir: Path, source: Path) -> list[Path]:
    """--reuse-vc 可以沿用的轉換檔：由 source 轉出來、而且不比 source 舊。
    上次寫了新的原聲、轉換卻失敗時，資料夾裡留的是更早那次的轉換檔，邊界對不上，不能用。"""
    if not source.exists():
        return []
    return [f for f in av.converted(out_dir, source) if f.stat().st_mtime >= source.stat().st_mtime]


def kokoro_parts(texts: list[tuple[str, str]], voice: dict) -> list[np.ndarray]:
    from kokoro import KPipeline
    pipe = KPipeline(lang_code="a", repo_id="hexgrad/Kokoro-82M")
    return [np.concatenate([r.audio.numpy() for r in pipe(text, voice=voice["kokoro_voice"], speed=voice["speed"])])
            for _, text in texts]


def main() -> int:
    args = [a for a in sys.argv if a != "--reuse-vc"]
    reuse = "--reuse-vc" in sys.argv
    key = run_date(args)
    voice = region()["voice"]
    ref = ROOT / voice["ref_audio"]
    if not ref.exists():
        raise RuntimeError(f"找不到參考錄音：{ref}")
    out = work_dir(key) / "audio"
    out.mkdir(parents=True, exist_ok=True)
    script = json.loads((work_dir(key) / "script.json").read_text(encoding="utf-8"))
    stories = script["stories"]
    texts = [("00-intro", script["intro"])] + [(f"{i:02d}-story{i}", s["narration"]) for i, s in enumerate(stories, 1)] \
        + [(f"{len(stories) + 1:02d}-outro", script["outro"])]

    src, plan = out / "_source.wav", out / "_source.json"
    if reuse:  # Gemini 每次唸的長度不同，沿用轉換結果時一定要用當時的原聲與邊界，不能重唸
        if not (src.exists() and plan.exists()):
            raise RuntimeError(f"--reuse-vc 需要上次留下的 {src.name} 與 {plan.name}（這一集沒有，請不加 --reuse-vc 重做）")
        saved = json.loads(plan.read_text(encoding="utf-8"))
        bounds = [tuple(b) for b in saved["bounds"]]
        tempo = voice.get("gemini_tempo", 1.0) if saved["engine"] == "gemini" else voice["tempo"]  # 語速照現在的設定，可以只重做後製
        source, _ = sf.read(src, dtype="float32")
    else:
        t0 = time.time()
        engine, pieces = voice.get("engine", "kokoro"), None
        if engine == "gemini":
            try:
                pieces, tempo = gemini_parts(texts, voice, out), voice.get("gemini_tempo", 1.0)
            except Exception as exc:
                engine = "kokoro"
                log(f"Gemini 唸稿失敗，這一集改用 Kokoro：{exc!r}"[:400])
        if pieces is None:
            pieces, tempo = kokoro_parts(texts, voice), voice["tempo"]
        parts, bounds, t = [], [], 0.0
        gap = np.zeros(int(GAP * SR), dtype=np.float32)
        for (name, _), audio in zip(texts, pieces):
            bounds.append((name, t, t + len(audio) / SR))
            parts += [audio, gap]
            t += (len(audio) + len(gap)) / SR
        source = np.concatenate(parts)
        sf.write(src, source, SR)
        plan.write_text(json.dumps({"engine": engine, "tempo": tempo, "bounds": bounds}), encoding="utf-8")
        log(f"{engine} 合成 {t:.1f} 秒的旁白，花 {time.time() - t0:.0f} 秒")
    post = (f"atempo={tempo},highpass=f=70,equalizer=f=300:t=q:w=1:g=-2.5,equalizer=f=5000:t=q:w=1.2:g=-2,"
            f"loudnorm=I={voice['lufs']}:TP=-1.5:LRA=11")

    t1 = time.time()
    old = reusable(out / "_vc", src) if reuse else []
    vc = old[0] if old else av.convert(src, ref, out / "_vc", av.MODELS["v1"])
    log(f"Seed-VC 轉換完成，{time.time() - t1:.0f} 秒")

    v, vsr = sf.read(vc, dtype="float32")
    for name, s, e in bounds:
        i0, i1 = max(0, int((s - GAP / 2) * vsr)), int((e + GAP / 2) * vsr)
        clipped = int((np.abs(v[i0:i1]) > CLIP_LEVEL).sum())
        if clipped < CLIP_SAMPLES:
            continue
        redo_dir = out / "_redo" / name
        piece = out / "_redo" / f"{name}_source.wav"
        old = reusable(redo_dir, piece) if reuse else []
        if old:
            redo = old[0]
        else:
            piece.parent.mkdir(parents=True, exist_ok=True)
            sf.write(piece, source[max(0, int((s - GAP / 2) * SR)): int((e + GAP / 2) * SR)], SR)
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
