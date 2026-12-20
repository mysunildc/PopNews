import { Audio } from "@remotion/media";
import {
  AbsoluteFill,
  CalculateMetadataFunction,
  interpolate,
  Series,
  staticFile,
  useVideoConfig,
} from "remotion";
import { EditionContext } from "./components/BrandBar";
import { Subtitles } from "./components/Subtitles";
import { buildCaptions } from "./lib/captions";
import { LangContext } from "./lib/i18n";
import { COLORS, VIDEO } from "./lib/theme";
import { segmentFrames, sourcesFrames, totalFrames } from "./lib/timing";
import type { Bgm, PopNewsProps, Segment } from "./schema";
import { IntroScene } from "./scenes/IntroScene";
import { OutroScene } from "./scenes/OutroScene";
import { SourcesScene } from "./scenes/SourcesScene";
import { StoryScene } from "./scenes/StoryScene";

// 片長由 props 動態計算：各段旁白＋尾端留白＋來源卡
export const calculatePopNewsMetadata: CalculateMetadataFunction<
  PopNewsProps
> = ({ props }) => {
  return {
    durationInFrames: totalFrames(props, VIDEO.fps),
    defaultOutName: `popnews-${props.date}`,
  };
};

// audioSrc：http(s) 網址直接用，否則視為 public/ 底下的相對路徑
const resolveAudio = (src: string) =>
  /^https?:\/\//.test(src) ? src : staticFile(src.replace(/^\/+/, ""));

// 背景音樂音量曲線：開頭淡入 → 旁白期間壓低 → 來源卡（沒有旁白）調高 → 片尾淡出
const bgmVolume = (bgm: Bgm, narrationEnd: number, total: number, fps: number) => {
  const fadeIn = Math.round(0.6 * fps);
  const rise = Math.round(0.6 * fps);
  const fadeOut = Math.round(1.5 * fps);
  return (f: number) => {
    const base =
      f < narrationEnd
        ? bgm.volume
        : interpolate(f, [narrationEnd, narrationEnd + rise], [bgm.volume, bgm.sourcesVolume], {
            extrapolateRight: "clamp",
          });
    const edge = Math.min(
      interpolate(f, [0, fadeIn], [0, 1], { extrapolateRight: "clamp" }),
      interpolate(f, [total - fadeOut, total], [1, 0], { extrapolateLeft: "clamp" }),
    );
    return base * edge;
  };
};

const sceneName = (seg: Segment, storyIndex: number) => {
  if (seg.kind === "intro") return "開場";
  if (seg.kind === "outro") return "結尾";
  return `新聞 ${storyIndex + 1}：${seg.headline ?? ""}`;
};

export const PopNewsVideo: React.FC<PopNewsProps> = ({
  date,
  lang,
  edition,
  countText,
  outroTop,
  outroBye,
  segments,
  sources,
  bgm,
}) => {
  const { fps, durationInFrames } = useVideoConfig();
  const stories = segments.filter((s) => s.kind === "story");
  const narrationEnd = segments.reduce((s, seg) => s + segmentFrames(seg, fps), 0);
  let storyCounter = -1;

  return (
    <LangContext.Provider value={lang ?? "zh"}>
    <EditionContext.Provider value={edition ?? ""}>
    <AbsoluteFill style={{ backgroundColor: COLORS.bgTop }}>
      {bgm ? (
        <Audio
          name="背景音樂"
          src={resolveAudio(bgm.src)}
          loop
          loopVolumeCurveBehavior="extend"
          volume={bgmVolume(bgm, narrationEnd, durationInFrames, fps)}
        />
      ) : null}
      <Series>
        {segments.map((seg, i) => {
          if (seg.kind === "story") storyCounter++;
          const storyIndex = storyCounter;
          const frames = segmentFrames(seg, fps);
          return (
            <Series.Sequence
              key={i}
              name={sceneName(seg, storyIndex)}
              durationInFrames={frames}
            >
              {seg.kind === "intro" ? (
                <IntroScene date={date} stories={stories} edition={edition} countText={countText} />
              ) : seg.kind === "outro" ? (
                <OutroScene date={date} top={outroTop} bye={outroBye} />
              ) : (
                <StoryScene
                  segment={seg}
                  index={storyIndex}
                  total={stories.length}
                  date={date}
                  durationInFrames={frames}
                />
              )}
              <Subtitles captions={buildCaptions(seg.narration, seg.durationSec, lang ?? "zh")} />
              {seg.audioSrc ? (
                <Audio name="旁白" src={resolveAudio(seg.audioSrc)} />
              ) : null}
            </Series.Sequence>
          );
        })}
        {sources.length > 0 ? (
          <Series.Sequence name="新聞來源" durationInFrames={sourcesFrames(sources, fps)}>
            <SourcesScene sources={sources} date={date} />
          </Series.Sequence>
        ) : null}
      </Series>
    </AbsoluteFill>
    </EditionContext.Provider>
    </LangContext.Provider>
  );
};
