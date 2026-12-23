"""產生台灣讀音表 config/tw_pinyin.json（GPT-SoVITS 中文前端用的是大陸讀音）。

候選字詞到萌典（教育部《重編國語辭典修訂本》資料）查台灣讀音，跟 pypinyin 的大陸讀音不同的才收。
有多個讀音的單字會列出來給人確認，預設不收（單字覆寫會套到所有含該字的詞）。

用 GPT-SoVITS 虛擬環境的 python 執行（需要 pypinyin、opencc）：
  ~/tools/GPT-SoVITS/.venv/Scripts/python.exe pipeline/build_tw_pinyin.py
"""
from __future__ import annotations

import json
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ROOT  # noqa: E402

# 常見兩岸讀音差異（繁體）。單字：台灣只有一個常用讀音的；詞：字本身多音、要看詞才能定的
CHARS = "淑期危微究質企擁頻暫綜突帆寂惜昔夕息熄媳誰檔框混礁菌俱液擊迄曝酵莖癌蝸側卡亞釋穴寧拷塑侶涉識績跡蹟攜崖椰儲諷俄糙跌"
WORDS = ["垃圾", "頭髮", "星期", "企業", "質量", "研究", "危險", "微笑", "頻率", "暫時", "綜合", "突然",
         "可惜", "休息", "消息", "包括", "比較", "因為", "結果", "法國", "細菌", "角色",
         "倒是"]  # 2026-12-13 使用者回報：跌要二聲、「倒是」的倒要四聲
# 萌典有多個讀音、但第一個是台灣主要讀音（其餘多為「又音」或罕用）的單字；2026-12-01 審過
# 2026-12-05 加收：識（shì；zhì 只用在「標識」等少數詞）、攜（xī）、儲（chú）、諷（fèng）——使用者回報「共識」唸成「共時」
# 不收：誰（shéi、shuí 台灣都常用）、癌（辭典 yán，台灣口語多唸 ái）
MULTI_OK = set("期微究質擁暫帆昔檔酵穴識攜儲諷")
# 萌典除了本調還收了輕聲又音、但台灣口語唸本調的輕聲詞，一律取消輕聲
# 2026-12-15 使用者回報：「部分」的分要四聲（萌典 bù fèn，又音 bù fen）
FORCE_NOT_NEUTRAL = {"部分"}
# 萌典查不到台灣口語唸法的字，直接指定（繁體 → 拼音）
# 2026-12-23 使用者回報：語助詞「欸」要唸ㄟˊ（中文前端預設唸成 ai3）
MANUAL = {"欸": ["ei2"]}

TONE = {"ā": "a1", "á": "a2", "ǎ": "a3", "à": "a4", "ē": "e1", "é": "e2", "ě": "e3", "è": "e4",
        "ī": "i1", "í": "i2", "ǐ": "i3", "ì": "i4", "ō": "o1", "ó": "o2", "ǒ": "o3", "ò": "o4",
        "ū": "u1", "ú": "u2", "ǔ": "u3", "ù": "u4", "ǖ": "v1", "ǘ": "v2", "ǚ": "v3", "ǜ": "v4", "ü": "v0"}


def tone3(syllable: str) -> str:
    """xīng → xing1；沒有聲調符號是輕聲 → 5。"""
    syllable = unicodedata.normalize("NFC", syllable.strip().lower())
    base, tone = "", "5"
    for ch in syllable:
        if ch in TONE:
            v, t = TONE[ch][0], TONE[ch][1]
            base += v
            if t != "0":
                tone = t
        else:
            base += ch
    return base + tone


def moedict(term: str) -> list[list[str]]:
    """萌典查詢：回傳各讀音的 tone3 拼音（每個讀音一個 list）。"""
    url = "https://www.moedict.tw/uni/" + urllib.parse.quote(term)
    req = urllib.request.Request(url, headers={"User-Agent": "popnews-tw-pinyin/1.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        data = json.load(r)
    out = []
    for h in data.get("heteronyms", []):
        py = h.get("pinyin", "")
        # 萌典部分條目附「（讀音）」「（語音）」等註記，只取拼音本身
        py = py.split("（")[0].replace("-", " ").strip()
        if py:
            out.append([tone3(s) for s in py.split()])
    return out


def neutral_words_to_drop(review: list[str]) -> list[str]:
    """GPT-SoVITS 的「必讀輕聲詞」（大陸習慣）裡，萌典沒有任何讀音把最後一字唸輕聲的詞。

    台灣口語輕聲少（休息 xiū xí、消息 xiāo xí），這些詞要取消輕聲；萌典查不到的詞維持原樣。
    """
    import os
    from opencc import OpenCC
    gsv = Path(os.environ.get("GSV_DIR", Path.home() / "tools" / "GPT-SoVITS"))
    sys.path[:0] = [str(gsv), str(gsv / "GPT_SoVITS")]
    from text.tone_sandhi import ToneSandhi

    s2t = OpenCC("s2t")
    drop = []
    for word in sorted(ToneSandhi().must_neural_tone_words):
        try:
            readings = moedict(s2t.convert(word))
        except Exception:  # noqa: BLE001 — 查不到（404）就維持輕聲
            continue
        finally:
            time.sleep(0.3)
        readings = [r for r in readings if len(r) == len(word)]
        if word in FORCE_NOT_NEUTRAL or (readings and not any(r[-1].endswith("5") for r in readings)):
            drop.append(word)
    review.append(f"輕聲詞：{len(drop)} 個取消輕聲（萌典標本調）")
    return drop


def main() -> int:
    from opencc import OpenCC
    from pypinyin import Style, lazy_pinyin
    t2s = OpenCC("t2s")
    table, review = {}, []
    for term in list(dict.fromkeys(CHARS)) + WORDS:
        simp = t2s.convert(term)
        mainland = lazy_pinyin(simp, style=Style.TONE3, neutral_tone_with_five=True)
        try:
            readings = moedict(term)
        except Exception as exc:  # noqa: BLE001
            review.append(f"{term}\t查詢失敗 {exc!r}")
            continue
        time.sleep(0.3)
        if not readings or len(readings[0]) != len(term):
            review.append(f"{term}\t萌典結果對不上字數：{readings}")
            continue
        tw = readings[0]
        if tw == mainland:
            continue
        if len(term) == 1 and len(readings) > 1 and term not in MULTI_OK:
            review.append(f"{term}\t多音，未收：台灣 {readings}，大陸 {mainland}")
            continue
        table[simp] = tw
        print(f"{term}：大陸 {' '.join(mainland)} → 台灣 {' '.join(tw)}")

    table.update({t2s.convert(term): list(tw) for term, tw in MANUAL.items()})
    not_neutral = neutral_words_to_drop(review)
    out = ROOT / "config" / "tw_pinyin.json"
    out.write_text(json.dumps({"pinyin": table, "not_neutral": not_neutral}, ensure_ascii=False, indent=1) + "\n",
                   encoding="utf-8")
    print(f"\n收錄讀音 {len(table)} 筆、取消輕聲 {len(not_neutral)} 詞 → {out}")
    if review:
        print("\n需人工確認：\n" + "\n".join(review))
    return 0


if __name__ == "__main__":
    sys.exit(main())
