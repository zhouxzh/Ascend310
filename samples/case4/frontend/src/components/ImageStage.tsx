import { Camera, ImagePlus, ScanLine } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type ReactNode, type RefObject } from "react";
import { Button, cx } from "./ui";

type StageBox = {
  index: number;
  bboxXyxy?: [number, number, number, number];
  label?: string;
  detail?: string;
  tone?: "default" | "success" | "warning";
};

type BoxGeometry = {
  left: number;
  top: number;
  width: number;
  height: number;
};

interface ImageStageProps {
  imageUrl?: string;
  title: string;
  description: string;
  active?: boolean;
  error?: boolean;
  onUpload?: () => void;
  onCamera?: () => void;
  className?: string;
  objectFit?: "contain" | "cover";
  mirror?: boolean;
  boxes?: StageBox[];
  coordinateResolution?: string;
  countdown?: number;
  statusOverlay?: ReactNode;
  showBoxLabels?: boolean;
}

const LABEL_STAGE_PADDING = 8;

/** Shift a measured label back inside the stage without changing its text line. */
export function clampLabelShift(
  stageLeft: number,
  stageRight: number,
  labelLeft: number,
  labelRight: number,
  padding = LABEL_STAGE_PADDING,
): number {
  const minShift = stageLeft + padding - labelLeft;
  const maxShift = stageRight - padding - labelRight;
  if (minShift > maxShift) {
    return (stageLeft + stageRight - labelLeft - labelRight) / 2;
  }
  return Math.max(minShift, Math.min(maxShift, 0));
}

function StageBoxLabel({
  box,
  geometry,
  stageRef,
}: {
  box: StageBox;
  geometry: BoxGeometry;
  stageRef: RefObject<HTMLDivElement>;
}) {
  const labelRef = useRef<HTMLSpanElement>(null);
  const [placement, setPlacement] = useState<"below" | "above">("below");
  const [shift, setShift] = useState(0);

  useLayoutEffect(() => {
    const stage = stageRef.current;
    const label = labelRef.current;
    if (!stage || !label) return;
    const stageRect = stage.getBoundingClientRect();
    const labelRect = label.getBoundingClientRect();

    if (placement === "below" && labelRect.bottom > stageRect.bottom - LABEL_STAGE_PADDING) {
      setPlacement("above");
      return;
    }
    if (placement === "above"
      && labelRect.top < stageRect.top + LABEL_STAGE_PADDING
      && geometry.top + geometry.height + labelRect.height + LABEL_STAGE_PADDING <= stageRect.height) {
      setPlacement("below");
      return;
    }

    // Measure the untransformed label so repeated layout passes converge.
    const rawLeft = labelRect.left - shift;
    const rawRight = labelRect.right - shift;
    const nextShift = clampLabelShift(stageRect.left, stageRect.right, rawLeft, rawRight);
    if (Math.abs(nextShift - shift) > 0.5) setShift(nextShift);
  }, [box.detail, box.label, geometry.height, geometry.left, geometry.top, geometry.width, placement, shift]);

  return <span
    ref={labelRef}
    className="image-stage__box-label"
    data-placement={placement}
    style={{ "--label-shift": `${shift}px` } as CSSProperties}
  ><strong>{box.label || `手掌 ${box.index}`}</strong>{box.detail ? <small>{box.detail}</small> : null}</span>;
}

function parseResolution(value?: string) {
  const match = /^(\d+)x(\d+)$/.exec(value || "");
  if (!match) return undefined;
  const width = Number(match[1]);
  const height = Number(match[2]);
  return width > 0 && height > 0 ? {width, height} : undefined;
}

export function ImageStage({
  imageUrl,
  title,
  description,
  active = false,
  error = false,
  onUpload,
  onCamera,
  className,
  objectFit = "contain",
  mirror = false,
  boxes = [],
  coordinateResolution,
  countdown,
  statusOverlay,
  showBoxLabels = true,
}: ImageStageProps) {
  const stageRef = useRef<HTMLDivElement>(null);
  const [stageSize, setStageSize] = useState({width: 0, height: 0});
  const [imageSize, setImageSize] = useState({width: 0, height: 0});
  useEffect(() => {
    if (!stageRef.current) return;
    const observer = new ResizeObserver(([entry]) => setStageSize({width: entry.contentRect.width, height: entry.contentRect.height}));
    observer.observe(stageRef.current);
    return () => observer.disconnect();
  }, []);
  const scale = Math.min(stageSize.width / (imageSize.width || 1), stageSize.height / (imageSize.height || 1));
  const imageLeft = (stageSize.width - imageSize.width * scale) / 2;
  const imageTop = (stageSize.height - imageSize.height * scale) / 2;
  const coordinateSize = parseResolution(coordinateResolution) || imageSize;
  const boxScaleX = coordinateSize.width > 0 ? imageSize.width / coordinateSize.width : 1;
  const boxScaleY = coordinateSize.height > 0 ? imageSize.height / coordinateSize.height : 1;
  const boxStyle = (bbox: [number, number, number, number]) => {
    const x1 = mirror ? coordinateSize.width - bbox[2] : bbox[0];
    const x2 = mirror ? coordinateSize.width - bbox[0] : bbox[2];
    return {
      left: imageLeft + x1 * boxScaleX * scale,
      top: imageTop + bbox[1] * boxScaleY * scale,
      width: (x2 - x1) * boxScaleX * scale,
      height: (bbox[3] - bbox[1]) * boxScaleY * scale,
    };
  };
  return (
    <div ref={stageRef} style={{aspectRatio: imageSize.width && imageSize.height ? `${imageSize.width} / ${imageSize.height}` : "16 / 9"}} className={cx("image-stage", !imageUrl && "image-stage--empty-state", active && "image-stage--active", className)}>
      {imageUrl ? (
        <img src={imageUrl} alt={title} onLoad={(event) => {const image = event.currentTarget; setImageSize({width: image.naturalWidth, height: image.naturalHeight});}} className={cx("image-stage__image", `image-stage__image--${objectFit}`, mirror && "image-stage__image--mirror")} />
      ) : (
        <div className="image-stage__empty">
          <span className="image-stage__scan" aria-hidden="true"><ScanLine /></span>
          <strong>{title}</strong>
          <p>{description}</p>
          {(onUpload || onCamera) && (
            <div className="image-stage__actions">
              {onUpload ? <Button variant="secondary" icon={ImagePlus} onClick={onUpload}>选择图像</Button> : null}
              {onCamera ? <Button variant="secondary" icon={Camera} onClick={onCamera}>打开摄像头</Button> : null}
            </div>
          )}
        </div>
      )}
      {imageSize.width > 0 && boxes.map((box) => {
        if (!box.bboxXyxy) return null;
        const geometry = boxStyle(box.bboxXyxy);
        return <div
          key={box.index}
          className={cx("image-stage__box", box.tone && `image-stage__box--${box.tone}`)}
          style={geometry}
          aria-label={`${box.label || "手掌"} ${box.index}`}
        >{showBoxLabels ? <StageBoxLabel box={box} geometry={geometry} stageRef={stageRef} /> : null}</div>;
      })}
      {countdown !== undefined && countdown > 0 ? <div className="image-stage__countdown" role="status" aria-label={`采集倒计时 ${countdown} 秒`}>{countdown}</div> : null}
      <div className="image-stage__overlay image-stage__overlay--top"><span>{active ? "实时帧" : "输入画面"}</span><span className={error ? "stage-error" : active ? "live-dot" : ""}>{error ? "ERROR" : active ? "LIVE" : "READY"}</span></div>
      {statusOverlay ? <div className="image-stage__status-layer">{statusOverlay}</div> : null}
      <div className="image-stage__overlay image-stage__overlay--bottom"><span>128 × 128 ROI</span><span>质量检查</span></div>
    </div>
  );
}
