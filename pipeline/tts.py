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
import subprocess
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


# ---- 感嘆詞「欸」：尾音拉長 ----
# 使用者 2026-12-23 試聽：「欸」的尾音要多拖一點。模型唸出來只有 0.25～0.3 秒，在文字上加刪節號、破折號、疊字
# 都控制不了長度（實測六種寫法，有的還把前後的字黏在一起），所以用後製：在「欸」前面切開分段合成，
# 「欸」就是後段開頭的第一個音，位置確定，再把它的尾段拉長
EI_LEAD = re.compile(r"(?<=[，；：、。！？])欸(?=[，！])")  # 感嘆詞：前後都是標點。句尾的語氣詞（「有夠大欸。」）不算
EI_HOLD = 2.2          # 尾段拉長的倍數；voice.json 的 ei_hold 可改，1 以下＝不拉長
EI_HEAD = 0.35         # 開頭這個比例不動（起音維持原樣）
EI_TAIL_SEC = 0.04     # 最後這段不動（自然收尾）
EI_GAP_SEC = 0.15      # 「但，」和「欸」之間的停頓（整句合成時實測約 0.13 秒）
EI_PAUSE_SEC = 0.25    # 句中的「欸」和後面的字最多停這麼久：分段合成時模型把它當句首，後面會停 0.7 秒，太拖
EI_MIN_SEC, EI_MAX_SEC = 0.1, 0.6  # 開頭第一個音的長度在這範圍內才當成「欸」；太長表示和後面的字黏在一起，不處理


def split_interjections(text: str) -> list[str]:
    """在感嘆詞「欸」前面切開，讓「欸」落在後段的開頭。前後任一段太短（單獨合成不穩）就不切。"""
    count = lambda t: len(re.findall(r"\w", t))
    parts, last = [], 0
    for m in EI_LEAD.finditer(text):
        if count(text[last:m.start()]) >= MIN_SENTENCE_CHARS and count(text[m.start():]) >= MIN_SENTENCE_CHARS:
            parts.append(text[last:m.start()])
            last = m.start()
    parts.append(text[last:])
    return parts


def _wsola(audio, sr: int, out_to_in):
    """變速不變調（WSOLA）。out_to_in(輸出取樣位置) → 輸入取樣位置；斜率 1 的區段會原樣複製。"""
    import numpy as np
    win = int(0.025 * sr) // 2 * 2
    hop, tol = win // 2, int(0.01 * sr)  # 容許挪動 10 毫秒，涵蓋 100 Hz 以上的一個基頻週期
    pad = win + tol
    x = np.concatenate([np.zeros(pad, dtype=np.float32), audio.astype(np.float32), np.zeros(pad + win, dtype=np.float32)])
    window = np.hanning(win + 1)[:win].astype(np.float32)
    total = 0
    while out_to_in(total) < len(audio):
        total += hop
    out = np.zeros(total + win, dtype=np.float32)
    prev = None
    for k in range(total // hop + 1):
        ideal = int(round(out_to_in(k * hop))) + pad - hop  # 視窗中心對準輸出位置
        pos = ideal
        if prev is not None:
            natural = prev + hop  # 上一格在輸入裡的自然延續
            if abs(natural - ideal) <= tol:
                pos = natural
            else:  # 在容許範圍內找和自然延續最像的位置，波形才接得上
                target = x[natural:natural + win]
                lo = max(0, ideal - tol)
                cands = np.lib.stride_tricks.sliding_window_view(x[lo:ideal + tol + win], win)
                score = cands @ target / (np.sqrt((cands ** 2).sum(axis=1)) + 1e-9)
                pos = lo + int(score.argmax())
        pos = max(0, min(pos, len(x) - win))
        out[k * hop:k * hop + win] += x[pos:pos + win] * window
        prev = pos
    return out[hop:hop + total]


def hold_interjection(audio, sr: int, factor: float, max_pause: float | None = None):
    """把開頭第一個音（「欸」）的尾段拉長 factor 倍；max_pause 有給時，它和下一個字之間的停頓最多留這麼久。
    找不到獨立的第一個音就原樣回傳。"""
    import numpy as np
    if factor <= 1:
        return audio
    energy, n = _frames(audio, sr)
    loud = energy > 0.06 * energy.max()
    idx = loud.nonzero()[0]
    if not len(idx):
        return audio
    start = idx[0]
    end = next((k for k in range(start + 1, len(loud) - 2) if not loud[k:k + 3].any()), None)  # 後面至少 60 毫秒沒聲音
    if end is None or not EI_MIN_SEC <= (end - start) * FRAME_SEC <= EI_MAX_SEC:
        return audio
    a = start * n + int(EI_HEAD * (end - start) * n)
    b = end * n - int(EI_TAIL_SEC * sr)
    if b - a < int(0.04 * sr):
        return audio
    seg = audio[start * n:end * n + n]  # 多帶一格當收尾
    a, b = a - start * n, b - start * n
    long_b = a + (b - a) * factor
    held = _wsola(seg, sr, lambda u: u if u <= a else a + (u - a) / factor if u <= long_b else b + (u - long_b))
    rest = audio[end * n + n:]
    if max_pause is not None:
        nxt = next((k for k in range(end + 1, len(loud)) if loud[k]), None)  # 下一個字從哪一格開始
        if nxt is not None and (nxt - end - 1) * FRAME_SEC > max_pause:
            # 拿掉停頓的中段：「欸」的收尾留 40 毫秒，其餘留在下一個字前面，氣音、擦音這類很小聲的字頭才不會被切掉
            keep = min(int(0.04 * sr), int(max_pause * sr))
            rest = np.concatenate([rest[:keep], audio[nxt * n - (int(max_pause * sr) - keep):]])
    return np.concatenate([audio[:start * n], held, rest]).astype(np.float32)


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
    hold = voice.get("ei_hold", EI_HOLD)
    parts = split_interjections(text) if hold > 1 else [text]
    chunks = []  # （文字, 和前一段之間的停頓）
    for p, part in enumerate(parts):
        if p + 1 < len(parts):
            part = part.rstrip("，；：、 ")  # 後面接「欸」：停頓由接音訊時另外加
        for k, sentence in enumerate(split_sentences(part)):
            mid = p > 0 and k == 0 and not re.search(r"[。！？][」』）”]*$", parts[p - 1].rstrip())
            chunks.append((sentence, EI_GAP_SEC if mid else SENTENCE_GAP_SEC))
    for sentence, gap in chunks:
        tts_text = to_tts_text(sentence, converter)
        spliced = None
        if checker and spoken_acronyms(tts_text):
            spliced = synthesize_with_acronyms(tts, voice, tts_text, prompt_text, seed, tries, checker)
        if spliced:
            sr, audio, result, attempts = spliced
        else:
            sr, audio, result, attempts = best_take(tts, voice, tts_text, prompt_text, seed, tries, checker)
        if report is not None and checker:
            entry = {"text": sentence, "tries": attempts, "score": result["score"],
                     "unclear": result["unclear"], "heard": result.get("heard", "")}
            if result.get("acronyms"):
                entry["acronyms"] = result["acronyms"]
            report.append(entry)
        mid = gap == EI_GAP_SEC  # 接在「但，」後面的「欸」：兩段各自帶的靜音去掉，停頓才不會疊成快 1 秒
        if hold > 1 and re.match(r"欸[，！]", sentence):
            audio = hold_interjection(audio, sr, hold, EI_PAUSE_SEC if mid else None)
        if mid and pieces:
            pieces[-1] = _trim(pieces[-1], sr, head=False)
            audio = _trim(audio, sr, tail=False)
        if pieces:
            pieces.append(np.zeros(int(gap * sr), dtype=np.float32))
        pieces.append(audio)
    if not pieces:
        raise RuntimeError(f"旁白是空的，無法合成：{text!r}")
    return sr, normalize(np.concatenate(pieces))


def best_take(tts, voice: dict, tts_text: str, prompt_text: str, seed: int, tries: int, checker=None):
    """同一句唸幾次、回聽，留最好的一版。回傳（取樣率、音訊、回聽結果、唸了幾次）。"""
    best, sr = None, 0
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
    return sr, best[0], best[1], attempt + 1


# ---- 英文縮寫：美式唸法轉成使用者的音色（P10，轉換在 acronym_voice.py） ----
# 使用者 2026-12-11 試聽：GPT-SoVITS 唸逐字母縮寫時每個字母都重音、語調亂跳；改用英文 TTS 在句中唸，
# 再用 Seed-VC 轉成使用者的音色，剪下縮寫接進中文句子。回聽字母不對就退回原本的整句合成
ACRONYM = re.compile(r"(?<![A-Za-z0-9])[A-Z]{2,5}(?![A-Za-z0-9])")
# 原本的唸法就好的（使用者：「AI 算正常」），以及唸成一個字的縮寫，照舊整句合成
ACRONYM_KEEP = {"AI", "NATO", "NASA", "OPEC", "APEC", "ASEAN", "COVID", "OK"}
ACRONYM_DIR = ROOT / "voice" / "acronyms"
SEEDVC_PY = Path(os.environ.get("SEEDVC_PY", Path.home() / "tools" / "seed-vc-env" / ".venv" / "Scripts" / "python.exe"))
ACRONYM_GAP_SEC = 0.04        # 縮寫和前後中文之間
ACRONYM_TAIL_GAP_SEC = 0.06   # 縮寫結尾被剪斷時和下一個字的停頓（使用者 2026-12-12：0.12、0.08 秒都太長、聽得出停頓）
ACRONYM_PAUSE_SEC = 0.25      # 縮寫和中文之間原本有逗號
ACRONYM_TRIES = 3             # 依音高排名，最多試幾個候選
MAX_NEW_ACRONYMS = 4          # 一次最多轉幾個新縮寫（實測 4 個共 23 分鐘）；其餘這次照舊整句合成，下次再轉
F0_CEILING_HZ = 200           # 使用者中文的音高上限；前後中文量到的比這還高時多半是音高偵測錯（實測 277 Hz）
PUNCT = "，、；：。！？,.;:!?"  # 縮寫和中文之間有這些才停頓；半形空格只是排版，照樣緊接
FRAME_SEC = 0.02


def spoken_acronyms(tts_text: str) -> list[str]:
    """這句裡要改用美式唸法的縮寫（已轉好、不在保留清單）。"""
    return [n for n in ACRONYM.findall(tts_text) if n not in ACRONYM_KEEP and any((ACRONYM_DIR / n).glob("*.wav"))]


def prepare_acronyms(texts: list[str]) -> None:
    """還沒轉過的縮寫交給 acronym_voice.py（Seed-VC 的虛擬環境，每個約 5 分鐘）；失敗就照舊整句合成。"""
    names = sorted({n for t in texts for n in ACRONYM.findall(to_tts_text(t, None))} - ACRONYM_KEEP)
    missing = [n for n in names if not (ACRONYM_DIR / n / "meta.json").exists()]  # 轉過（含失敗的）就不再轉
    if not missing:
        return
    if not SEEDVC_PY.exists():
        log(f"找不到 Seed-VC 的 python（{SEEDVC_PY}），縮寫 {'、'.join(missing)} 照舊整句合成")
        return
    if len(missing) > MAX_NEW_ACRONYMS:
        log(f"新的英文縮寫太多，{'、'.join(missing[MAX_NEW_ACRONYMS:])} 這次照舊整句合成")
        missing = missing[:MAX_NEW_ACRONYMS]
    log(f"新的英文縮寫 {'、'.join(missing)}：轉成美式唸法（每個約 6 分鐘）")
    try:
        proc = subprocess.Popen([str(SEEDVC_PY), str(Path(__file__).with_name("acronym_voice.py")), *missing],
                                cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                encoding="utf-8", errors="replace")
        try:
            out, _ = proc.communicate(timeout=3600)
        except subprocess.TimeoutExpired:
            # Windows 只殺子程序不會連帶殺掉它開的 Seed-VC，用 taskkill /T 把整棵程序樹收掉
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)
            proc.communicate()
            log("縮寫轉換超過 1 小時，已中止，照舊整句合成")
            return
        if proc.returncode != 0:
            log(f"縮寫轉換失敗，照舊整句合成：{out[-600:]}")
    except Exception as exc:  # 縮寫只是加分，不擋配音
        log(f"縮寫轉換失敗，照舊整句合成：{exc!r}")


def _frames(audio, sr: int):
    import numpy as np
    n = int(FRAME_SEC * sr)
    m = len(audio) // n
    return np.sqrt((audio[:m * n].reshape(m, n) ** 2).mean(axis=1) + 1e-12), n


def _trim(audio, sr: int, thr: float = 0.06, pad: float = 0.02, head: bool = True, tail: bool = True):
    """去掉前後的靜音（低於最大音量 6% 的部分），前後各留 20 毫秒。head／tail 設 False 就不動那一頭。"""
    energy, n = _frames(audio, sr)
    idx = (energy > thr * energy.max()).nonzero()[0]
    if not len(idx):
        return audio
    lo = max(0, idx[0] * n - int(pad * sr)) if head else 0
    hi = min(len(audio), (idx[-1] + 1) * n + int(pad * sr)) if tail else len(audio)
    return audio[lo:hi]


def _f0(audio, sr: int):
    import librosa
    import numpy as np
    f, _, _ = librosa.pyin(audio, fmin=60, fmax=500, sr=sr, frame_length=2048, hop_length=int(0.01 * sr))
    return f[~np.isnan(f)]


def _limit(clip, sr: int, ref):
    """先把縮寫的平均音量對齊中文，再逐段壓：任何 20 毫秒都不超過中文的第 90 百分位
    （使用者 2026-12-11：OTP 的 O 突然很大聲很嚇人）。"""
    import numpy as np
    from scipy.ndimage import minimum_filter1d, uniform_filter1d
    ref_e, _ = _frames(ref, sr)
    voiced = ref_e[ref_e > 0.1 * ref_e.max()]
    ce, n = _frames(clip, sr)
    cv = ce[ce > 0.1 * ce.max()]
    clip = clip * (np.sqrt((voiced ** 2).mean()) / np.sqrt((cv ** 2).mean()))
    ce, n = _frames(clip, sr)
    g = np.minimum(1.0, np.percentile(voiced, 90) / ce)
    g = uniform_filter1d(minimum_filter1d(g, 5), 5)  # 往前後擴、再平滑，避免增益抖動
    gain = np.repeat(g, n)
    gain = np.concatenate([gain, np.full(len(clip) - len(gain), g[-1])])
    return (clip * gain).astype(np.float32)


def _soften_onset(audio, sr: int, ref, span: float = 0.3, fade: float = 0.03):
    """縮寫後面那段中文是單獨合成的，開頭像新句子一樣重，緊接在縮寫後面會像突然爆出來
    （使用者 2026-12-12 試聽 OTP 後的「驗」）：前 0.3 秒每 20 毫秒不超過中文有聲段的中位數，再淡入 30 毫秒。"""
    import numpy as np
    from scipy.ndimage import minimum_filter1d, uniform_filter1d
    ref_e, _ = _frames(ref, sr)
    ceiling = np.percentile(ref_e[ref_e > 0.1 * ref_e.max()], 50)
    energy, n = _frames(audio, sr)
    k = min(int(span / FRAME_SEC), len(energy))
    g = np.ones_like(energy)
    g[:k] = np.minimum(1.0, ceiling / energy[:k])
    g = uniform_filter1d(minimum_filter1d(g, 3), 5)
    g[k:] = 1.0
    if k >= 5:  # 0.3 秒之後慢慢回到原音量，不要一格就跳回去
        g[k - 5:k] = np.minimum(g[k - 5:k], np.linspace(g[k - 5], 1.0, 5))
    gain = np.concatenate([np.repeat(g, n), np.ones(len(audio) - len(g) * n)])
    out = (audio * gain).astype(np.float32)
    f = min(int(fade * sr), len(out))
    out[:f] *= np.linspace(0, 1, f, dtype=np.float32)
    return out


# 英文唸法以母音開頭的字母（A＝ei、F＝ef、S＝es…）：發出聲音前不該有聲響
VOWEL_START = set("AEFHILMNORSX")


def _strip_noisy_lead(clip, sr: int, voiced) -> "object":
    """母音開頭的縮寫，在第一個有聲音框之前若有 60 毫秒以上、不小於最大音量 -15 dB 的聲響，就是轉換出來的雜訊
    （使用者 2026-12-12 試聽 OTP 有一版開頭 0.1 秒雜訊、聽起來有雜音），剪到發聲前 20 毫秒並淡入。"""
    import numpy as np
    first = int(np.argmax(voiced)) * int(0.01 * sr) if voiced.any() else 0
    if first < int(0.06 * sr):
        return clip
    energy, n = _frames(clip, sr)
    if 20 * np.log10(energy[:first // n].max() / energy.max()) < -15:
        return clip
    out = clip[max(0, first - int(0.02 * sr)):].copy()
    fade = int(0.01 * sr)
    out[:fade] *= np.linspace(0, 1, fade, dtype=np.float32)
    return out


def acronym_candidates(name: str, sr: int, ceiling: float) -> list[tuple[float, str, "object"]]:
    """讀出這個縮寫的候選，依音高扣分排序：超出中文音域、或相鄰 10 毫秒跳超過 0.15 個八度的扣分。
    meta.json 的 good（使用者試聽說好的）照列出的順序排最前面，bad（說有雜音的）不用。"""
    import librosa
    import numpy as np
    import soundfile as sf
    from scipy.signal import resample_poly
    meta_file = ACRONYM_DIR / name / "meta.json"
    meta = json.loads(meta_file.read_text(encoding="utf-8")) if meta_file.exists() else {}
    good, bad = list(meta.get("good") or []), set(meta.get("bad") or [])
    out = []
    for path in sorted((ACRONYM_DIR / name).glob("*.wav")):
        if path.stem in bad:
            continue
        clip, csr = sf.read(path, dtype="float32")
        if clip.ndim > 1:
            clip = clip.mean(axis=1)
        clip = _trim(resample_poly(clip, sr, csr).astype(np.float32), sr)
        f, voiced, _ = librosa.pyin(clip, fmin=60, fmax=500, sr=sr, frame_length=2048, hop_length=int(0.01 * sr))
        if name[0] in VOWEL_START:
            trimmed = _strip_noisy_lead(clip, sr, voiced)
            if len(trimmed) != len(clip):
                clip = trimmed
                f, voiced, _ = librosa.pyin(clip, fmin=60, fmax=500, sr=sr, frame_length=2048,
                                            hop_length=int(0.01 * sr))
        f0 = f[~np.isnan(f)]
        if len(f0) < 10:  # 幾乎抓不到音高：剪錯或轉壞
            continue
        jump = float(np.max(np.abs(np.diff(np.log2(f0)))))
        over = max(0.0, float(np.log2(np.percentile(f0, 98) / ceiling)))
        out.append((over + max(0.0, jump - 0.15), path.stem, clip))
    return sorted(out, key=lambda c: (good.index(c[1]) if c[1] in good else len(good), c[0]))


def split_acronym_segments(tts_text: str) -> tuple[list[list], set]:
    """切成 ["zh", 文字]／["en", 縮寫] 的串列；pauses 是縮寫和中文之間原本有標點的位置（前一段、後一段的索引）。
    縮寫旁的標點與空格從中文段拿掉，停頓由接音訊時另外加。"""
    segs: list[list] = []
    for i, tok in enumerate(re.split(f"({ACRONYM.pattern})", tts_text)):
        if i % 2 and tok in spoken_acronyms(tok):
            segs.append(["en", tok])
        elif segs and segs[-1][0] == "zh":
            segs[-1][1] += tok
        else:
            segs.append(["zh", tok])
    pauses = set()
    for i, seg in enumerate(segs):
        if seg[0] != "zh":
            continue
        text = seg[1]
        if i > 0:
            stripped = text.lstrip(PUNCT + " ")
            if stripped != text.lstrip(" "):
                pauses.add((i - 1, i))
            text = stripped
        if i + 1 < len(segs):
            stripped = text.rstrip(PUNCT + " ")
            if stripped != text.rstrip(" "):
                pauses.add((i, i + 1))
            text = stripped
        seg[1] = text
    return segs, pauses


def synthesize_with_acronyms(tts, voice: dict, tts_text: str, prompt_text: str, seed: int, tries: int, checker):
    """中文部分各自合成，縮寫用轉好的美式唸法，接成一句後回聽；英文字母都對才採用，否則回傳 None。"""
    import numpy as np
    segs, pauses = split_acronym_segments(tts_text)
    sr, attempts, zh_audio = 0, 0, {}
    for i, (kind, text) in enumerate(segs):
        if kind == "zh" and re.search(r"\w", text):
            sr, audio, result, n = best_take(tts, voice, text, prompt_text, seed, tries, checker)
            zh_audio[i] = _trim(audio, sr)
            attempts = max(attempts, n)  # 回報用：重唸最多的那段
    names = [t for k, t in segs if k == "en"]
    if not zh_audio:  # 整句只有縮寫（太短的句子會併到前一句，實際上不會發生）
        return None
    ref = np.concatenate(list(zh_audio.values()))
    f0 = _f0(ref, sr)
    ceiling = min(F0_CEILING_HZ, float(np.percentile(f0, 95))) if len(f0) else F0_CEILING_HZ
    cands = {n: acronym_candidates(n, sr, ceiling) for n in set(names)}
    if not all(cands.values()):
        log(f"縮寫 {'、'.join(n for n, c in cands.items() if not c)} 沒有可用的候選，這句照舊整句合成")
        return None
    best = None
    for rank in range(ACRONYM_TRIES):
        pieces, labels, soften = [], [], False
        for i, (kind, text) in enumerate(segs):
            if kind == "zh":
                if i in zh_audio:
                    pieces.append(_soften_onset(zh_audio[i], sr, ref) if soften else zh_audio[i])
                soften = False
            else:
                score, label, clip = cands[text][min(rank, len(cands[text]) - 1)]
                clip = _limit(clip, sr, ref)
                energy, _ = _frames(clip, sr)
                # 結尾沒自然收小（英文原句裡和下一個字連讀被剪斷）：補淡出、和下一個字多停一下，否則後面的字會擠上來
                abrupt = 20 * np.log10(energy.max() / energy[-2:].mean()) < 12
                if abrupt:
                    fade = int(0.06 * sr)
                    clip = clip.copy()
                    clip[-fade:] *= np.linspace(1, 0, fade) ** 2
                before = ACRONYM_PAUSE_SEC if (i - 1, i) in pauses else ACRONYM_GAP_SEC
                after = ACRONYM_PAUSE_SEC if (i, i + 1) in pauses else ACRONYM_TAIL_GAP_SEC if abrupt else ACRONYM_GAP_SEC
                # 前後是有聲的中文、或原本有標點（兩個縮寫之間的「、」）才加間隔；句首的縮寫前面不加
                if i > 0 and ((i - 1) in zh_audio or (i - 1, i) in pauses):
                    pieces.append(np.zeros(int(before * sr), dtype=np.float32))
                pieces.append(clip)
                if i + 1 < len(segs) and ((i + 1) in zh_audio or (i, i + 1) in pauses):
                    pieces.append(np.zeros(int(after * sr), dtype=np.float32))
                labels.append(f"{text}:{label}")
                soften = abrupt and (i, i + 1) not in pauses
        audio = np.concatenate(pieces).astype(np.float32)
        try:
            result = checker.check(tts_text, normalize(audio), sr)
        except Exception as exc:
            log(f"回聽失敗，縮寫這句照舊整句合成：{exc!r}")
            return None
        if result.get("latin_missed", 0) == 0 and (best is None or result["score"] < best[1]["score"]):
            best = (audio, {**result, "acronyms": labels})
            if result["score"] == 0:
                break
        if rank + 1 >= max(len(c) for c in cands.values()):
            break
    if best is None:
        log(f"縮寫 {'、'.join(names)} 接進句子後回聽字母不對，這句照舊整句合成")
        return None
    log(f"縮寫 {'、'.join(best[1]['acronyms'])} 用美式唸法")
    return sr, best[0], best[1], attempts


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
    if voice.get("check_tries", DEFAULT_TRIES) > 0:  # 縮寫接進句子後要回聽，沒有回聽就不用
        prepare_acronyms([text for _, text in segments])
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
