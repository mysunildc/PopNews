# 背景音樂

- 曲目清單在 `config/bgm.json`，檔案放 `video/public/bgm/`，`build-props.mjs` 依日期輪流選一首；整支影片循環播放，旁白時音量 `volume`（0.12），來源卡時 `sources_volume`（0.35），頭尾淡入淡出。有 `credit` 的曲目，`upload.py` 會在說明欄加「背景音樂：…」。
- 只用真實樂器實錄、可放 YouTube 的授權（CC0 優先），要在原始頁面查到錄音證據。
- 目前 11 首，都是 Freesound CC0；每首的樂器與錄音器材記在 `config/bgm.json` 的 `instrument`、原始頁面在 `source`：
  - Vassilis02〈ac. guitar loop.wav〉：木吉他，頁面寫「recorded Live on a ZOOM H5」。https://freesound.org/people/Vassilis02/sounds/565901/
  - 木吉他指彈（kvgarlic）、卡林巴（SamuelGremaud、iluppai）、直立鋼琴（jay_mar）、曼陀林（Jackie-makes-noiz、t-man95）、峇里島甘美朗木琴（thedialogueproject）、手風琴（isohoo、EKVelika）、烏克麗麗（SeryLis）。
- 已停用：_steef〈ukulele.wav〉（烏克麗麗指彈），使用者覺得不好聽，已從清單移除、音檔已刪。
- 音檔處理：下載的是 Freesound 的 HQ 預覽 mp3（不用登入），用 ffmpeg 剪掉頭尾靜音、`acompressor`（-26 dB、2.5:1）輕壓動態、`loudnorm` 統一到約 -20 LUFS（旁白約 -23 LUFS）。新增曲目也照這個處理。
- 不採用的類型：原始音量太小、雜訊太大的錄音（拉大會放大雜音）；公有領域古典錄音（有被唱片公司 Content ID 誤認領的風險）；翻彈流行歌、混了鼓組取樣或合成器的；無法確認是不是真樂器錄音的（例：YouTube 音樂庫）。各曲目當初的查證經過見 `工作紀錄/2026-12-02-工作紀錄.md`、`工作紀錄/2026-12-03-工作紀錄.md`。
