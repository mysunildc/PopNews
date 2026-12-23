"""write_script.py 的稿子後處理。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import write_script  # noqa: E402


def test_pause_before_ei():
    script = {"hook": "不過欸，台積電又漲了。", "stories": [
        {"narration": "元旦起最低月薪三萬零九百，但欸，勞保費率升到百分之十三。"},
        {"narration": "欸，他離場還把金鏟子帶走了。兩家價差有夠大欸。"},
        {"narration": "但，欸，這次不一樣。"}]}
    write_script.pause_before_ei(script)
    assert script["hook"] == "不過，欸，台積電又漲了。"
    assert script["stories"][0]["narration"] == "元旦起最低月薪三萬零九百，但，欸，勞保費率升到百分之十三。"
    assert script["stories"][1]["narration"] == "欸，他離場還把金鏟子帶走了。兩家價差有夠大欸。"  # 句首、句尾都不動
    assert script["stories"][2]["narration"] == "但，欸，這次不一樣。"
