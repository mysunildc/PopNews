"""用使用者的錄音微調 GPT-SoVITS（few-shot），讓聲音與口音更像本人。

必須用 GPT-SoVITS 虛擬環境的 python 執行：
  ~/tools/GPT-SoVITS/.venv/Scripts/python.exe pipeline/voice_train.py prepare
  （檢查、修正 work/voice-train/list.txt 的逐字稿）
  ~/tools/GPT-SoVITS/.venv/Scripts/python.exe pipeline/voice_train.py train

prepare：voice/第N段.wav（沒有就用 sample*.wav）→ 語音辨識切成短句 → work/voice-train/wavs/ 與 list.txt（繁體，可人工修）
train  ：GPT-SoVITS 官方前處理（文字、HuBERT、說話人向量、語意 token）→ SoVITS 與 GPT 訓練
         → 把新模型路徑寫進 config/voice.json
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ROOT, log  # noqa: E402

GSV_DIR = Path(os.environ.get("GSV_DIR", Path.home() / "tools" / "GPT-SoVITS"))
FFMPEG_BIN = Path(os.environ.get("FFMPEG_SHARED_BIN", Path.home() / "tools" / "ffmpeg-8.1-shared" / "bin"))
# 錄音與朗讀稿所在的資料夾；重錄的新一批放 voice/v2，用 VOICE_DIR=voice/v2 指定
VOICE_DIR = ROOT / os.environ.get("VOICE_DIR", "voice")
# 實驗名稱。用 VOICE_EXP 指定別的名字（例 popnews2）時，切段、模型與設定檔都另外存，
# 不會蓋掉每日排程正在用的模型，也不會改 config/voice.json（結果寫到 config/voice.<名稱>.json，試聽滿意再換）
EXP_NAME = os.environ.get("VOICE_EXP", "popnews")
IS_DEFAULT_EXP = EXP_NAME == "popnews"
TRAIN_DIR = ROOT / "work" / ("voice-train" if IS_DEFAULT_EXP else f"voice-train-{EXP_NAME}")
VOICE_CONFIG_OUT = ROOT / "config" / ("voice.json" if IS_DEFAULT_EXP else f"voice.{EXP_NAME}.json")
VERSION = "v2ProPlus"
SPEAKER = "popnews"
SR = 32000
MIN_CLIP = 1.5    # 短於此秒數的切段不用

SOVITS_EPOCHS = int(os.environ.get("POPNEWS_SOVITS_EPOCHS", 8))   # webui 預設值
GPT_EPOCHS = int(os.environ.get("POPNEWS_GPT_EPOCHS", 15))        # webui 預設值
BATCH_SIZE = int(os.environ.get("POPNEWS_TRAIN_BATCH", 4))       # CPU、32 GB RAM：webui 算出 8，非半精度再減半


PUNCT = set("，。、！？；：「」『』（）…,.!?;:()\"' \n\t—-～~")
MATCH_OK = 0.6  # 辨識結果與朗讀稿相似度達此值，就改用稿子上的文字


def section_number(text: str) -> int:
    import cn2an
    return int(text) if text.isdigit() else int(cn2an.cn2an(text, "smart"))


def script_sections(with_title: bool = False) -> dict[int, str]:
    """朗讀稿各段正文：{段號: 文字}（標題「## 第N段：…」，N 可為國字或數字）。

    with_title：連標題一起（分段錄音時使用者常把標題也唸出來）。
    """
    md = (VOICE_DIR / "朗讀稿.md").read_text(encoding="utf-8")
    body = md.split("\n---\n", 1)[-1]
    # 第 0 段＝第一個「第N段」標題之前的文字（舊版稿子可能沒有段落標題）
    texts, titles, num = {0: ""}, {0: ""}, 0
    for ln in body.splitlines():
        m = re.match(r"#+\s*第(.+?)段", ln)
        if m:
            num = section_number(m.group(1).strip())
            if num in texts:
                raise RuntimeError(f"朗讀稿第 {num} 段的標題出現兩次")
            texts[num], titles[num] = "", ln.lstrip("#").strip() + "。"
        elif ln.strip() and not ln.startswith("#"):
            texts[num] += ln.strip()
    # 只有標題、沒有內文的段落不算
    return {k: (titles[k] if with_title else "") + v for k, v in texts.items() if v}


def recordings() -> list[tuple[Path, str, str]]:
    """要拿來訓練的錄音：[(檔案, 切段檔名前綴, 對照的稿子)]。

    分段錄的「第N段.wav」只對照該段稿子；沒有分段檔才用舊的 sample*.wav 對照整份稿子。
    """
    sections = script_sections(with_title=True)
    out = []
    for f in VOICE_DIR.glob("第*段.wav"):
        if len(f.stem) <= 2:
            raise RuntimeError(f"{f.name}：檔名缺段號")
        n = section_number(f.stem[1:-1].strip())
        if n not in sections:
            raise RuntimeError(f"{f.name}：朗讀稿沒有第 {n} 段")
        if any(prefix == f"s{n:02d}" for _, prefix, _ in out):
            raise RuntimeError(f"第 {n} 段有兩個錄音檔（例：第1段.wav 與 第一段.wav），請只留一個")
        out.append((f, f"s{n:02d}", sections[n]))
    if out:
        return sorted(out, key=lambda r: r[1])
    full = "".join(v for _, v in sorted(script_sections().items()))
    if not full:
        raise RuntimeError("voice/朗讀稿.md 的 --- 之後沒有稿子文字")
    return [(f, f.stem, full) for f in sorted(VOICE_DIR.glob("sample*.wav"))]


MAX_GAP = 20  # 兩句之間沒對到的稿子字數上限；超過視為使用者跳過沒唸


def plain_asr(asr: str, t2s) -> str:
    """辨識結果 → 數字轉中文、去標點、轉簡體（與朗讀稿用同樣方式比對）。"""
    import cn2an
    return "".join(c for c in t2s.convert(cn2an.transform(asr, "an2cn")) if c not in PUNCT)


def find_in_script(target: str, plain: str, cursor: int):
    """在朗讀稿（去標點、簡體）裡從游標附近找最像 target 的片段，回傳 (相似度, 起點, 長度)。"""
    from difflib import SequenceMatcher
    n = len(target)
    best = (0.0, cursor, 0)
    if n == 0:
        return best
    for start in range(max(0, cursor - 15), min(len(plain), cursor + 300)):
        for length in range(max(1, int(n * 0.7)), int(n * 1.3) + 2):
            if start + length > len(plain):
                break
            r = SequenceMatcher(None, target, plain[start:start + length], autojunk=False).ratio()
            if r > best[0]:
                best = (r, start, length)
    return best


def matched_chars(a: str, b: str) -> int:
    from difflib import SequenceMatcher
    return sum(m.size for m in SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks())


def align_clips(asrs: list[str], script: str, t2s):
    """把每句辨識結果對到朗讀稿的一段文字；回傳每句的 (稿子文字或 None, 相似度)。

    辨識常漏掉句尾或句首幾個字，所以兩句之間沒對到的稿子文字（MAX_GAP 以內）
    會分給前後兩句：選讓兩句與辨識結果最吻合的切點。
    """
    idx = [i for i, c in enumerate(script) if c not in PUNCT]
    plain = "".join(script[i] for i in idx)
    simp = t2s.convert(plain)
    if len(simp) == len(plain):
        plain = simp
    targets = [plain_asr(a, t2s) for a in asrs]

    spans, cursor = [], 0  # 每句 [起點, 終點) 或 None
    for tgt in targets:
        ratio, start, length = find_in_script(tgt, plain, cursor)
        if ratio >= MATCH_OK:
            spans.append([start, start + length, ratio])
            cursor = start + length
        else:
            spans.append(None)

    hits = [i for i, s in enumerate(spans) if s]
    for i, j in zip(hits, hits[1:]):
        if j != i + 1:
            continue
        a, b = spans[i], spans[j]
        gap = b[0] - a[1]
        if not 0 < gap <= MAX_GAP:
            continue
        prev_ends_sentence = script[idx[a[1] - 1] + 1:idx[a[1]]].strip() not in ("", "、")
        best = None
        for k in range(gap + 1):
            score = (matched_chars(targets[i], plain[a[0]:a[1] + k])
                     + matched_chars(targets[j], plain[a[1] + k:b[1]]))
            # 同分時：前一句已在句號、逗號結束就把字給後一句，否則給前一句
            tie = -k if prev_ends_sentence else k
            if best is None or (score, tie) > best[0]:
                best = ((score, tie), k)
        k = best[1]
        a[1] += k
        b[0] = a[1]

    out = []
    for s in spans:
        if not s:
            out.append((None, 0.0))
            continue
        lo, hi = idx[s[0]], idx[s[1] - 1] + 1
        text = script[lo:hi]
        if hi < len(script) and script[hi] in "，。！？、；：…":  # 帶上句尾標點，語調較準
            text += script[hi]
        out.append((text, s[2]))
    return out


def prepare() -> int:
    import numpy as np
    import soundfile as sf
    import librosa
    from faster_whisper import WhisperModel
    from opencc import OpenCC

    sys.path[:0] = [str(GSV_DIR), str(GSV_DIR / "tools")]
    from tools.slicer2 import Slicer

    wav_dir = TRAIN_DIR / "wavs"
    asr_file = TRAIN_DIR / "asr.json"
    if os.environ.get("POPNEWS_REUSE_ASR") and asr_file.exists():  # 只重跑對稿，不重切、不重新辨識
        clips = json.loads(asr_file.read_text(encoding="utf-8"))
    else:
        samples = recordings()
        if not samples:
            raise RuntimeError("voice/ 底下沒有 第N段.wav 或 sample*.wav")
        wav_dir.mkdir(parents=True, exist_ok=True)
        for old in wav_dir.glob("*.wav"):
            old.unlink()
        s2t = OpenCC("s2twp")
        # 與 webui 預設切音參數相同
        slicer = Slicer(sr=SR, threshold=-34, min_length=4000, min_interval=300, hop_size=10, max_sil_kept=500)
        model = WhisperModel("large-v3-turbo", device="cpu", compute_type="int8", cpu_threads=4)
        clips = []
        for sample, prefix, _script in samples:
            audio, _ = librosa.load(sample, sr=SR, mono=True)
            for n, (chunk, _s, _e) in enumerate(slicer.slice(audio)):
                dur = len(chunk) / SR
                if dur < MIN_CLIP:
                    continue
                peak = float(np.abs(chunk).max())
                if peak > 0:  # webui 的音量處理：_max=0.9、alpha=0.25
                    chunk = chunk / peak * (0.9 * 0.25) + 0.75 * chunk
                name = f"{prefix}_{n:03d}.wav"  # ASCII 檔名，避免訓練工具處理中文路徑出錯
                sf.write(wav_dir / name, chunk, SR, subtype="PCM_16")
                segs, _ = model.transcribe(str(wav_dir / name), language="zh", vad_filter=False,
                                           initial_prompt="以下是台灣新聞的繁體中文句子。")
                clips.append({"name": name, "dur": round(dur, 2),
                              "asr": s2t.convert("".join(s.text for s in segs).strip())})
            log(f"{sample.name}：切完，目前 {len(clips)} 句")
        asr_file.write_text(json.dumps(clips, ensure_ascii=False, indent=1), encoding="utf-8")

    # 同一份錄音的切段（檔名前綴相同）依序對照該錄音的稿子
    scripts = {prefix: script for _, prefix, script in recordings()}
    t2s, groups = OpenCC("t2s"), {}
    for c in clips:
        groups.setdefault(c["name"].rsplit("_", 1)[0], []).append(c)
    clips, aligned = [], []
    for prefix, group in groups.items():
        if prefix not in scripts:
            raise RuntimeError(f"asr.json 的 {prefix} 找不到對應錄音，請不設 POPNEWS_REUSE_ASR 重跑")
        clips += group
        aligned += align_clips([c["asr"] for c in group], scripts[prefix], t2s)
    rows, review, total = [], [], 0.0
    for c, (text, ratio) in zip(clips, aligned):
        mark = "稿" if text else "辨識"
        rows.append(f"{c['name']}|{SPEAKER}|ZH|{text or c['asr']}")
        review.append(f"{c['name']}\t{c['dur']:5.1f}s\t{mark}\t{ratio:.2f}\t辨識：{c['asr']}\t採用：{text or c['asr']}")
        total += c["dur"]

    (TRAIN_DIR / "list.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")
    (TRAIN_DIR / "review.tsv").write_text("\n".join(review) + "\n", encoding="utf-8")
    log(f"訓練資料：{len(rows)} 句，共 {total:.0f} 秒 → {TRAIN_DIR / 'list.txt'}（對照表 review.tsv）")
    return 0


def gsv_env(**extra) -> dict:
    env = os.environ.copy()
    env["PATH"] = str(FFMPEG_BIN) + os.pathsep + env.get("PATH", "")
    env["PYTHONPATH"] = os.pathsep.join([str(GSV_DIR), str(GSV_DIR / "GPT_SoVITS")])
    env.update({"_CUDA_VISIBLE_DEVICES": "0", "is_half": "False", "version": VERSION,
                "i_part": "0", "all_parts": "1", "PYTHONIOENCODING": "utf-8"})
    env.update({k: str(v) for k, v in extra.items()})
    return env


def run_step(title: str, args: list[str], env: dict) -> None:
    t0 = time.time()
    log(f"{title} 開始")
    proc = subprocess.run([sys.executable, "-s", *args], cwd=GSV_DIR, env=env)
    if proc.returncode != 0:
        raise RuntimeError(f"{title} 失敗（exit {proc.returncode}）")
    log(f"{title} 完成，{time.time() - t0:.0f} 秒")


def train() -> int:
    import yaml
    from opencc import OpenCC

    src = TRAIN_DIR / "list.txt"
    if not src.exists():
        raise RuntimeError("找不到 work/voice-train/list.txt，請先跑 prepare")
    # GPT-SoVITS 中文前端以簡體為主，與 tts.py 推論時一致轉成簡體
    t2s = OpenCC("t2s")
    rows, skipped = [], 0
    for ln in src.read_text(encoding="utf-8").splitlines():
        if ln.strip():
            name, spk, lang, text = ln.split("|", 3)
            # 中文前端（chinese2.replace_punctuation）會刪掉英文字母，聲音卻有唸，對不上就不拿來訓練
            if re.search(r"[A-Za-z]", text):
                skipped += 1
                continue
            rows.append(f"{name}|{spk}|{lang}|{t2s.convert(text)}")
    log(f"訓練句數 {len(rows)}（含英文略過 {skipped} 句）")
    inp_text = TRAIN_DIR / "list-s.txt"
    inp_text.write_text("\n".join(rows) + "\n", encoding="utf-8")

    exp_dir = GSV_DIR / "logs" / EXP_NAME
    if exp_dir.exists():  # 舊的特徵與 checkpoint 會讓訓練接續上次而不是重練
        shutil.rmtree(exp_dir)
    exp_dir.mkdir(parents=True)
    pm = GSV_DIR / "GPT_SoVITS" / "pretrained_models"
    s2_config = GSV_DIR / "GPT_SoVITS" / "configs" / f"s2{VERSION}.json"
    common = dict(inp_text=inp_text, inp_wav_dir=TRAIN_DIR / "wavs", exp_name=EXP_NAME, opt_dir=exp_dir)

    # 1. 文字分詞與 BERT 特徵（先套台灣讀音表，跟 tts.py 推論時一致）
    get_text = ("import sys, runpy; sys.path.insert(0, %r); import tw_pinyin; tw_pinyin.apply(); "
                "runpy.run_path('GPT_SoVITS/prepare_datasets/1-get-text.py', run_name='__main__')"
                % str(Path(__file__).resolve().parent))
    run_step("1-get-text", ["-c", get_text],
             gsv_env(**common, bert_pretrained_dir=pm / "chinese-roberta-wwm-ext-large"))
    part = exp_dir / "2-name2text-0.txt"
    part.replace(exp_dir / "2-name2text.txt")
    # 2. HuBERT 特徵、32k 音檔、說話人向量
    env2 = gsv_env(**common, cnhubert_base_dir=pm / "chinese-hubert-base",
                   sv_path=pm / "sv" / "pretrained_eres2netv2w24s4ep4.ckpt")
    run_step("2-get-hubert-wav32k", ["GPT_SoVITS/prepare_datasets/2-get-hubert-wav32k.py"], env2)
    run_step("2-get-sv", ["GPT_SoVITS/prepare_datasets/2-get-sv.py"], env2)
    # 3. 語意 token
    run_step("3-get-semantic", ["GPT_SoVITS/prepare_datasets/3-get-semantic.py"],
             gsv_env(**common, pretrained_s2G=pm / "v2Pro" / f"s2G{VERSION}.pth", s2config_path=s2_config))
    sem = (exp_dir / "6-name2semantic-0.tsv").read_text(encoding="utf-8").strip("\n")
    (exp_dir / "6-name2semantic.tsv").write_text("item_name\tsemantic_audio\n" + sem + "\n", encoding="utf-8")
    (exp_dir / "6-name2semantic-0.tsv").unlink()

    tmp = GSV_DIR / "TEMP"
    tmp.mkdir(exist_ok=True)
    # 推論用權重的存檔資料夾平常由 webui 啟動時建立；沒有的話訓練到最後存檔會失敗
    # 同樣的輪數與資料量會產生同名權重檔，先把舊的複製到 backup-<時間>/，才能跟新模型比較或退回
    # （用複製：訓練中途失敗時，voice.json 指的舊權重仍在原處可用）
    stamp = time.strftime("%Y%m%d-%H%M")
    for d, pat in ((f"SoVITS_weights_{VERSION}", f"{EXP_NAME}_e{SOVITS_EPOCHS}_s*.pth"),
                   (f"GPT_weights_{VERSION}", f"{EXP_NAME}-e{GPT_EPOCHS}.ckpt")):
        (GSV_DIR / d).mkdir(exist_ok=True)
        for old in (GSV_DIR / d).glob(pat):
            backup = GSV_DIR / d / f"backup-{stamp}"
            backup.mkdir(exist_ok=True)
            shutil.copy2(old, backup / old.name)
            log(f"舊權重備份：{old.name} → {backup.relative_to(GSV_DIR).as_posix()}/")
    # 4. SoVITS（音色）訓練：比照 webui open1Ba
    data = json.loads(s2_config.read_text(encoding="utf-8"))
    sovits_dir = f"SoVITS_weights_{VERSION}"
    data["train"].update({
        "fp16_run": False, "batch_size": BATCH_SIZE, "epochs": SOVITS_EPOCHS, "text_low_lr_rate": 0.4,
        "pretrained_s2G": str(pm / "v2Pro" / f"s2G{VERSION}.pth"),
        "pretrained_s2D": str(pm / "v2Pro" / f"s2D{VERSION}.pth"),
        "if_save_latest": True, "if_save_every_weights": True, "save_every_epoch": SOVITS_EPOCHS,
        "gpu_numbers": "0", "grad_ckpt": False, "lora_rank": 32,
    })
    data["model"]["version"] = VERSION
    data["data"]["exp_dir"] = data["s2_ckpt_dir"] = str(exp_dir)
    data["save_weight_dir"] = sovits_dir
    data["name"] = EXP_NAME
    data["version"] = VERSION
    (exp_dir / f"logs_s2_{VERSION}").mkdir(exist_ok=True)
    s2_tmp = tmp / "popnews_s2.json"
    s2_tmp.write_text(json.dumps(data), encoding="utf-8")
    run_step("SoVITS 訓練", ["GPT_SoVITS/s2_train.py", "--config", str(s2_tmp)], gsv_env())

    # 5. GPT（語調、節奏）訓練：比照 webui open1Bb
    cfg = yaml.safe_load((GSV_DIR / "GPT_SoVITS" / "configs" / "s1longer-v2.yaml").read_text(encoding="utf-8"))
    gpt_dir = f"GPT_weights_{VERSION}"
    cfg["train"].update({
        "precision": "32", "batch_size": BATCH_SIZE, "epochs": GPT_EPOCHS, "save_every_n_epoch": GPT_EPOCHS,
        "if_save_every_weights": True, "if_save_latest": True, "if_dpo": False,
        "half_weights_save_dir": gpt_dir, "exp_name": EXP_NAME,
    })
    cfg["pretrained_s1"] = str(pm / "s1v3.ckpt")
    cfg["train_semantic_path"] = str(exp_dir / "6-name2semantic.tsv")
    cfg["train_phoneme_path"] = str(exp_dir / "2-name2text.txt")
    cfg["output_dir"] = str(exp_dir / f"logs_s1_{VERSION}")
    (exp_dir / "logs_s1").mkdir(exist_ok=True)
    s1_tmp = tmp / "popnews_s1.yaml"
    s1_tmp.write_text(yaml.dump(cfg, default_flow_style=False), encoding="utf-8")
    run_step("GPT 訓練", ["GPT_SoVITS/s1_train.py", "--config_file", str(s1_tmp)], gsv_env(hz="25hz"))

    # 6. 找出最新的權重寫回 config/voice.json
    newest = lambda d, pat: max((GSV_DIR / d).glob(pat), key=lambda p: p.stat().st_mtime)  # noqa: E731
    sovits = newest(sovits_dir, f"{EXP_NAME}_e*.pth")
    gpt = newest(gpt_dir, f"{EXP_NAME}-e*.ckpt")
    voice_file = ROOT / "config" / "voice.json"
    voice = json.loads(voice_file.read_text(encoding="utf-8"))
    # 存相對於 GSV_DIR 的路徑（tts.py 載入前會切到 GSV_DIR），換電腦或使用者名稱也能用
    voice["vits_weights_path"] = sovits.relative_to(GSV_DIR).as_posix()
    voice["t2s_weights_path"] = gpt.relative_to(GSV_DIR).as_posix()
    VOICE_CONFIG_OUT.write_text(json.dumps(voice, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    log(f"微調完成：SoVITS={sovits.name}，GPT={gpt.name}，已寫入 config/{VOICE_CONFIG_OUT.name}")
    return 0


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd not in ("prepare", "train"):
        print(__doc__)
        sys.exit(2)
    try:
        sys.exit(prepare() if cmd == "prepare" else train())
    except Exception as exc:
        log(f"voice_train {cmd} 失敗：{exc!r}")
        raise
