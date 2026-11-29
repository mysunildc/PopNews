import { Audio } from "@remotion/media";
import {
  AbsoluteFill,
  CalculateMetadataFunction,
  Series,
  staticFile,
  useVideoConfig,
} from "remotion";
import { Subtitles } from "./components/Subtitles";
import { buildCaptions } from "./lib/captions";
import { COLORS, VIDEO } from "./lib/theme";
import { segmentFrames, sourcesFrames, totalFrames } from "./lib/timing";
import type { PopNewsProps, Segment } from "./schema";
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

const sceneName = (seg: Segment, storyIndex: number) => {
  if (seg.kind === "intro") return "開場";
  if (seg.kind === "outro") return "結尾";
  return `新聞 ${storyIndex + 1}：${seg.headline ?? ""}`;
};

export const PopNewsVideo: React.FC<PopNewsProps> = ({
  date,
  segments,
  sources,
}) => {
  const { fps } = useVideoConfig();
  const stories = segments.filter((s) => s.kind === "story");
  let storyCounter = -1;

  return (
    <AbsoluteFill style={{ backgroundColor: COLORS.bgTop }}>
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
                <IntroScene date={date} stories={stories} />
              ) : seg.kind === "outro" ? (
                <OutroScene date={date} />
              ) : (
                <StoryScene
                  segment={seg}
                  index={storyIndex}
                  total={stories.length}
                  date={date}
                  durationInFrames={frames}
                />
              )}
              <Subtitles captions={buildCaptions(seg.narration, seg.durationSec)} />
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
  );
};
