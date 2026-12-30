import { draw, type Kind } from "@/lib/art";

type Props = {
  seed: string; // the same seed always gives the same drawing
  kind?: Kind;
  part?: string; // which part of the 640 × 360 field is shown
  fit?: "cover" | "contain" | "stretch";
  className?: string;
};

const FIT = { cover: "xMidYMid slice", contain: "xMidYMid meet", stretch: "none" };

/** A drawing. It only decorates, so screen readers skip it. */
export function Art({ seed, kind, part = "0 0 640 360", fit = "cover", className = "" }: Props) {
  return (
    <svg aria-hidden viewBox={part} preserveAspectRatio={FIT[fit]} className={`art block ${className}`}>
      {draw(seed, kind).map((shape, index) => {
        const look = `art-${shape.look}`;
        if ("d" in shape) {
          return <path key={index} className={look} d={shape.d} strokeWidth={shape.width} opacity={shape.opacity} pathLength={1} />;
        }
        if ("r" in shape) return <circle key={index} className={look} cx={shape.x} cy={shape.y} r={shape.r} opacity={shape.opacity} />;
        return <rect key={index} className={look} x={shape.x} y={shape.y} width={shape.w} height={shape.h} rx={5} opacity={shape.opacity} />;
      })}
    </svg>
  );
}
