"""把 config/tw_pinyin.json 的台灣讀音套進 GPT-SoVITS 中文前端（預設是大陸讀音）。

GPT-SoVITS 用 g2pw 推拼音後，會用多音字字典 pp_dict 修正（text/g2pw/g2pw.py 的 correct_pronunciation）：
整個詞在字典裡就用詞的讀音，否則逐字查單字讀音。所以這裡：
- 詞、單字都寫進 pp_dict；
- 單字另外改寫字典裡含該字的詞（只改成大陸預設讀音的位置，其他破音用法不動）。

必須在 GPT-SoVITS 的 sys.path 下呼叫 apply()（tts.py 載入模型後、voice_train.py 的文字前處理）。
"""
from __future__ import annotations

import json
from pathlib import Path

TABLE = Path(__file__).resolve().parent.parent / "config" / "tw_pinyin.json"


def apply(table_file: Path = TABLE) -> int:
    """回傳寫入／改寫的條目數。"""
    if not table_file.exists():
        return 0
    from pypinyin import Style, lazy_pinyin
    from text.g2pw import g2pw  # GPT-SoVITS 模組；pp_dict 在 import 時載入

    data = json.loads(table_file.read_text(encoding="utf-8"))
    table = data["pinyin"]
    # 台灣口語不唸輕聲的詞（萌典標本調）從「必讀輕聲詞」移除
    from text import chinese2
    chinese2.tone_modifier.must_neural_tone_words.difference_update(data.get("not_neutral", []))
    pp = g2pw.pp_dict
    changed = 0
    chars = {}
    for term, tw in table.items():
        pp[term] = list(tw)
        changed += 1
        if len(term) == 1:
            cn = lazy_pinyin(term, style=Style.TONE3, neutral_tone_with_five=True)[0]
            chars[term] = (cn, tw[0])
    for word, pys in pp.items():
        if len(word) < 2 or word in table or len(pys) != len(word):
            continue
        new = [chars[c][1] if c in chars and py == chars[c][0] else py for c, py in zip(word, pys)]
        if new != pys:
            pp[word] = new
            changed += 1
    # 詞條要被分詞切成一個詞才會套用；jieba 會把「倒是」切成「倒／是」，所以把詞登記進分詞詞典
    import jieba_fast
    for term in table:
        if len(term) > 1:
            jieba_fast.add_word(term)
    return changed
