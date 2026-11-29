import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  AlertTriangle,
  BarChart3,
  Boxes,
  Camera,
  Check,
  ChevronRight,
  CircleHelp,
  Database,
  FileImage,
  ScanSearch,
  Fingerprint,
  HardDrive,
  Images,
  Info,
  LayoutDashboard,
  ListFilter,
  LoaderCircle,
  Menu,
  Monitor,
  Play,
  RefreshCw,
  ScanLine,
  Settings2,
  ShieldCheck,
  SlidersHorizontal,
  Trash2,
  Upload,
  UserPlus,
  Wifi,
  X,
  Zap,
} from "lucide-react";
import { api, ApiError } from "./lib/api";
import type {
  BootstrapData,
  CandidateInventoryData,
  CandidateRunResult,
  CameraDevice,
  DetectorOption,
  EnrollmentSession,
  HealthStatus,
  ModelInventoryData,
  ModelInventoryItem,
  ModelOption,
  PageKey,
  RecognitionConfig,
  RecognitionHand,
  RecognitionResult,
  ReleaseProfile,
  SystemItem,
  SystemStatus,
  TemplateItem,
} from "./lib/types";
import { isAcceptedIdentity } from "./lib/types";
import { Drawer } from "./components/Drawer";
import { ImageStage } from "./components/ImageStage";
import { LatencyChart } from "./components/LatencyChart";
import {
  Button,
  cx,
  MetricTile,
  Notice,
  Panel,
  SelectField,
  StatusPill,
  TextField,
  Toggle,
  toneForStatus,
} from "./components/ui";

// Never fabricate a model or candidate when the API is unavailable. This
// empty state keeps a disconnected browser from presenting a selectable model
// that has not been confirmed by the running board service.
const EMPTY_BOOTSTRAP: BootstrapData = {
  appVersion: "服务未连接",
  models: [],
  detectors: [],
  candidates: [],
  datasets: [],
  manualTestPendingModelIds: [],
  defaults: { modelId: "", detectorId: "", palmGateId: "", backend: "npu", precision: "mixed_fp16", threshold: 0.75, cameraResolution: "1280x720" },
};

const EMPTY_CANDIDATE_INVENTORY: CandidateInventoryData = {
  items: [],
  activeCandidateIds: [],
  archivedCandidateIds: [],
  archivedCount: 0,
  manualTestModelIds: [],
};

const EMPTY_MODEL_INVENTORY: ModelInventoryData = {
  items: [],
  manualTestModelIds: [],
  archivedCandidateIds: [],
  archivedCount: 0,
};

const currentProfile = (profile?: ReleaseProfile): ReleaseProfile =>
  profile === "manual_test" ? "manual_test" : "production";

const modelDisabledReason = (model: ModelOption, profile?: ReleaseProfile): string | undefined => {
  if (model.usableForRecognition !== true) return model.eligibilityReason || model.admissionReasons[0] || "模型不可运行";
  if (!model.availableBackends.includes("npu")) return "未声明可用的 NPU 运行时";
  if (model.conversionOnly) return model.eligibilityReason || "仅用于转换验证";
  if (currentProfile(profile) === "production") {
    if (model.productionEnabled === false || model.manualTestPending) return model.eligibilityReason || "未获得生产准入";
    if (model.admissionStatus && !["admitted", "production", "ready"].includes(model.admissionStatus.toLowerCase())) {
      return model.admissionReasons[0] || `准入状态：${model.admissionStatus}`;
    }
  }
  return undefined;
};

const isModelSelectable = (model: ModelOption | undefined, profile?: ReleaseProfile): model is ModelOption =>
  Boolean(model && !modelDisabledReason(model, profile));

const detectorDisabledReason = (detector: DetectorOption): string | undefined =>
  detector.available && detector.runnable !== false
    ? undefined
    : detector.reason || detector.notice || `检测器状态：${detector.catalogStatus || detector.status || "不可用"}`;

const isDetectorSelectable = (detector: DetectorOption | undefined): detector is DetectorOption =>
  Boolean(detector && !detectorDisabledReason(detector));

const modelOptions = (models: ModelOption[], profile?: ReleaseProfile) => models.map((model) => {
  const reason = modelDisabledReason(model, profile);
  return { value: model.id, label: reason ? `${model.displayName} · ${reason}` : model.displayName, disabled: Boolean(reason) };
});

const detectorOptions = (detectors: DetectorOption[]) => detectors.map((detector) => {
  const reason = detectorDisabledReason(detector);
  return { value: detector.id, label: reason ? `${detector.displayName} · ${reason}` : detector.displayName, disabled: Boolean(reason) };
});

const NAV_ITEMS: Array<{ key: PageKey; label: string; icon: typeof Activity; hint: string }> = [
  { key: "live", label: "实时识别", icon: ScanLine, hint: "上传或拍摄并匹配模板" },
  { key: "enrollment", label: "掌纹注册", icon: UserPlus, hint: "采集多张样本建立模板" },
  { key: "evaluation", label: "模型测试", icon: BarChart3, hint: "查看全部模型、资产状态并执行manual_test候选" },
  { key: "system", label: "系统状态", icon: Activity, hint: "查看设备和资产健康度" },
];

const formatMs = (value?: number) => (value === undefined ? "--" : `${value.toFixed(1)} ms`);
const formatDate = (value?: string) => {
  if (!value) return "--";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString("zh-CN", { hour12: false });
};

// Keep preview requests serialized while avoiding the old ~2 FPS cadence.
// The board capture itself is typically 50-60 ms, so 80 ms gives roughly
// 7 FPS without allowing slow V4L2/JPEG requests to queue behind each other.
const CAMERA_PREVIEW_DELAY_MS = 80;
const AUTO_BASELINE_FRAMES = 6;
const AUTO_PALM_ENTER_DELTA = 12;
const AUTO_PALM_RELEASE_DELTA = 6;
const AUTO_STABLE_DELTA = 3.2;
const AUTO_STABLE_FRAMES = 3;
const AUTO_RELEASE_FRAMES = 3;
const AUTO_RECOGNITION_INTERVAL_MS = 1500;

const pageFromHash = (): PageKey => {
  const value = window.location.hash.replace(/^#\/?/, "") as PageKey;
  return NAV_ITEMS.some((item) => item.key === value) ? value : "live";
};

const resolutionPixelArea = (value: string): number => {
  const [width, height] = value.split("x").map(Number);
  return Number.isFinite(width) && Number.isFinite(height) ? width * height : 0;
};

const preferredCameraResolution = (camera?: CameraDevice): string => {
  if (!camera) return "";
  return [...camera.resolutions].sort((first, second) => resolutionPixelArea(second) - resolutionPixelArea(first))[0] || "";
};

const preferredLiveResolution = preferredCameraResolution;

let cameraSessionSequence = 0;

interface CameraSessionSnapshot {
  token: string;
  device: string;
  resolution: string;
}

interface CameraLease extends CameraSessionSnapshot {
  opened: boolean;
  stale: boolean;
  openPromise: Promise<void>;
  closePromise?: Promise<void>;
}

const sameCameraSession = (first?: CameraSessionSnapshot, second?: CameraSessionSnapshot): boolean =>
  Boolean(first && second
    && first.token === second.token
    && first.device === second.device
    && first.resolution === second.resolution);

const cameraSessionKey = (session?: CameraSessionSnapshot): string =>
  session ? `${session.token}|${session.device}|${session.resolution}` : "";

const isAbortError = (error: unknown): boolean =>
  error instanceof DOMException && error.name === "AbortError";

const boxIntersectionOverUnion = (
  first?: [number, number, number, number],
  second?: [number, number, number, number],
): number => {
  if (!first || !second) return 0;
  const intersectionWidth = Math.max(0, Math.min(first[2], second[2]) - Math.max(first[0], second[0]));
  const intersectionHeight = Math.max(0, Math.min(first[3], second[3]) - Math.max(first[1], second[1]));
  const intersection = intersectionWidth * intersectionHeight;
  if (!intersection) return 0;
  const firstArea = Math.max(0, first[2] - first[0]) * Math.max(0, first[3] - first[1]);
  const secondArea = Math.max(0, second[2] - second[0]) * Math.max(0, second[3] - second[1]);
  return intersection / Math.max(1, firstArea + secondArea - intersection);
};

/**
 * Own one camera token for one exact device/resolution. Open and close calls
 * are serialized. If cleanup happens while open is pending, the obsolete token
 * is closed only after that open settles, and a later lease cannot open first.
 */
function useCameraLease(
  active: boolean,
  device: string,
  resolution: string,
  retryToken = 0,
): {
  session?: CameraSessionSnapshot;
  ready: boolean;
  error?: string;
  release: () => Promise<void>;
} {
  const [session, setSession] = useState<CameraSessionSnapshot>();
  const [ready, setReady] = useState(false);
  const [error, setError] = useState<string>();
  const generation = useRef(0);
  const operationChain = useRef<Promise<void>>(Promise.resolve());
  const leaseRef = useRef<CameraLease>();

  const closeLease = useCallback((lease: CameraLease): Promise<void> => {
    lease.stale = true;
    if (!lease.closePromise) {
      const close = operationChain.current.then(async () => {
        await lease.openPromise.catch(() => undefined);
        if (lease.opened) {
          await api.closeCamera(lease.device, lease.resolution, lease.token);
        }
      });
      operationChain.current = close.catch(() => undefined);
      lease.closePromise = close;
    }
    return lease.closePromise;
  }, []);

  const release = useCallback((): Promise<void> => {
    const current = leaseRef.current;
    return current ? closeLease(current) : Promise.resolve();
  }, [closeLease]);

  useEffect(() => {
    const requestGeneration = ++generation.current;
    const previous = leaseRef.current;
    if (previous) void closeLease(previous).catch(() => undefined);

    if (!active || !device || !resolution) {
      leaseRef.current = undefined;
      setSession(undefined);
      setReady(false);
      setError(undefined);
      return undefined;
    }

    const next: CameraLease = {
      token: `camera-${Date.now().toString(36)}-${(++cameraSessionSequence).toString(36)}`,
      device,
      resolution,
      opened: false,
      stale: false,
      openPromise: Promise.resolve(),
    };
    leaseRef.current = next;
    setSession(next);
    setReady(false);
    setError(undefined);

    const open = operationChain.current.then(async () => {
      await api.openCamera(next.device, next.resolution, next.token);
      next.opened = true;
    });
    next.openPromise = open;
    operationChain.current = open.catch(() => undefined);

    void open.then(() => {
      if (next.stale || requestGeneration !== generation.current) {
        void closeLease(next).catch(() => undefined);
        return;
      }
      setReady(true);
    }).catch((cause) => {
      if (next.stale || requestGeneration !== generation.current) return;
      setError(cause instanceof ApiError ? `摄像头会话打开失败：${cause.message}` : "摄像头会话打开失败。");
    });

    return () => {
      void closeLease(next).catch(() => undefined);
      if (requestGeneration === generation.current) setReady(false);
    };
  }, [active, closeLease, device, resolution, retryToken]);

  return { session, ready, error, release };
}

/**
 * Poll one camera request at a time on top of an owned lease. A fixed interval
 * can create overlapping V4L2 reads when JPEG encoding is slow; the next
 * request starts only after the previous one completes.
 */
function useCameraPreview(
  active: boolean,
  device: string,
  resolution: string,
  retryToken: number,
  announce: (message: string, tone?: "success" | "warning" | "danger" | "info") => void,
  onCaptureResolution?: (value?: string) => void,
): {
  frameUrl?: string;
  error?: string;
  session?: CameraSessionSnapshot;
  ready: boolean;
  release: () => Promise<void>;
} {
  const lease = useCameraLease(active, device, resolution, retryToken);
  const [frameUrl, setFrameUrl] = useState<string>();
  const [frameError, setFrameError] = useState<string>();
  const frameRef = useRef<string | undefined>(undefined);
  const reportedLeaseError = useRef<string>();
  const reportedFrameError = useRef(false);
  const sessionToken = lease.session?.token || "";

  useEffect(() => {
    if (!lease.error || reportedLeaseError.current === lease.error) return;
    reportedLeaseError.current = lease.error;
    announce(lease.error, "danger");
  }, [announce, lease.error]);

  useEffect(() => {
    if (!lease.ready || !lease.session) return undefined;
    let stopped = false;
    let timer: number | undefined;
    let controller: AbortController | undefined;
    reportedFrameError.current = false;
    setFrameError(undefined);

    const releaseFrame = () => {
      if (frameRef.current) URL.revokeObjectURL(frameRef.current);
      frameRef.current = undefined;
      setFrameUrl(undefined);
    };
    const wait = (milliseconds: number) => new Promise<void>((resolve) => {
      timer = window.setTimeout(resolve, milliseconds);
    });
    const poll = async () => {
      while (!stopped) {
        controller = new AbortController();
        try {
          const next = await api.fetchCameraFrame(
            lease.session!.device,
            lease.session!.resolution,
            controller.signal,
            lease.session!.token,
          );
          if (stopped) {
            URL.revokeObjectURL(next.url);
            break;
          }
          const previous = frameRef.current;
          frameRef.current = next.url;
          setFrameUrl(next.url);
          onCaptureResolution?.(next.captureResolution);
          if (previous) URL.revokeObjectURL(previous);
          reportedFrameError.current = false;
          setFrameError(undefined);
          await wait(CAMERA_PREVIEW_DELAY_MS);
        } catch (error) {
          if (stopped || isAbortError(error)) break;
          const message = error instanceof ApiError ? `摄像头预览失败：${error.message}` : "摄像头预览失败。";
          setFrameError(message);
          if (!reportedFrameError.current) {
            reportedFrameError.current = true;
            announce(message, "danger");
          }
          return;
        }
      }
    };

    void poll();
    return () => {
      stopped = true;
      controller?.abort();
      if (timer !== undefined) window.clearTimeout(timer);
      releaseFrame();
      onCaptureResolution?.(undefined);
    };
  }, [announce, lease.ready, onCaptureResolution, sessionToken]);

  return {
    frameUrl,
    error: lease.error || frameError,
    session: lease.session,
    ready: lease.ready,
    release: lease.release,
  };
}

type AutomaticRecognitionPhase = "inactive" | "calibrating" | "waiting_hand" | "stabilizing" | "recognizing" | "remove_hand";

const automaticRecognitionMessage = (phase: AutomaticRecognitionPhase): string => ({
  inactive: "等待摄像头",
  calibrating: "正在建立空画面参考，请先移开手掌",
  waiting_hand: "等待手掌进入画面",
  stabilizing: "已检测到掌心，请保持稳定",
  recognizing: "正在自动识别",
  remove_hand: "识别完成，请移开掌心后继续",
}[phase]);

const meanAbsoluteDifference = (first: Float32Array, second: Float32Array): number => {
  let total = 0;
  for (let index = 0; index < first.length; index += 1) total += Math.abs(first[index] - second[index]);
  return total / first.length;
};

/**
 * Watch full-frame temporal change to avoid invoking NPU on an empty scene.
 * The board detector remains the only source of palm location.
 */
function useAutomaticPalmTrigger(
  active: boolean,
  frameUrl: string | undefined,
  sourceKey: string,
  busy: boolean,
  onReady: () => void,
): { phase: AutomaticRecognitionPhase; message: string } {
  const [phase, setPhase] = useState<AutomaticRecognitionPhase>(active ? "calibrating" : "inactive");
  const baselineFramesRef = useRef<Float32Array[]>([]);
  const baselineRef = useRef<Float32Array | undefined>(undefined);
  const previousRef = useRef<Float32Array | undefined>(undefined);
  const stableFramesRef = useRef(0);
  const releasedFramesRef = useRef(0);
  const triggeredRef = useRef(false);
  const onReadyRef = useRef(onReady);

  useEffect(() => { onReadyRef.current = onReady; }, [onReady]);
  useEffect(() => {
    baselineFramesRef.current = [];
    baselineRef.current = undefined;
    previousRef.current = undefined;
    stableFramesRef.current = 0;
    releasedFramesRef.current = 0;
    triggeredRef.current = false;
    setPhase(active ? "calibrating" : "inactive");
  }, [active, sourceKey]);

  useEffect(() => {
    if (!active || !frameUrl) return undefined;
    let cancelled = false;
    const image = new Image();
    image.onload = () => {
      if (cancelled || !image.naturalWidth || !image.naturalHeight) return;
      const side = 72;
      const canvas = document.createElement("canvas");
      canvas.width = side;
      canvas.height = side;
      const context = canvas.getContext("2d", { willReadFrequently: true });
      if (!context) return;
      context.drawImage(image, 0, 0, image.naturalWidth, image.naturalHeight, 0, 0, side, side);
      const rgba = context.getImageData(0, 0, side, side).data;
      const current = new Float32Array(side * side);
      for (let pixel = 0; pixel < current.length; pixel += 1) {
        const offset = pixel * 4;
        current[pixel] = 0.299 * rgba[offset] + 0.587 * rgba[offset + 1] + 0.114 * rgba[offset + 2];
      }
      const baselineFrames = baselineFramesRef.current;
      if (!baselineRef.current) {
        baselineFrames.push(current);
        if (baselineFrames.length < AUTO_BASELINE_FRAMES) {
          setPhase("calibrating");
          return;
        }
        const baseline = new Float32Array(current.length);
        for (const frame of baselineFrames) for (let index = 0; index < baseline.length; index += 1) baseline[index] += frame[index] / baselineFrames.length;
        baselineRef.current = baseline;
        previousRef.current = current;
        setPhase("waiting_hand");
        return;
      }
      const baseline = baselineRef.current;
      const deltaFromBaseline = meanAbsoluteDifference(current, baseline);
      const deltaFromPrevious = previousRef.current ? meanAbsoluteDifference(current, previousRef.current) : Number.POSITIVE_INFINITY;
      previousRef.current = current;
      if (!triggeredRef.current) {
        if (deltaFromBaseline < AUTO_PALM_RELEASE_DELTA) {
          stableFramesRef.current = 0;
          for (let index = 0; index < baseline.length; index += 1) baseline[index] = baseline[index] * 0.96 + current[index] * 0.04;
          setPhase("waiting_hand");
          return;
        }
        if (deltaFromBaseline >= AUTO_PALM_ENTER_DELTA && deltaFromPrevious <= AUTO_STABLE_DELTA) stableFramesRef.current += 1;
        else stableFramesRef.current = 0;
        if (stableFramesRef.current >= AUTO_STABLE_FRAMES && !busy) {
          triggeredRef.current = true;
          releasedFramesRef.current = 0;
          setPhase("recognizing");
          onReadyRef.current();
        } else {
          setPhase("stabilizing");
        }
        return;
      }
      if (deltaFromBaseline < AUTO_PALM_RELEASE_DELTA) releasedFramesRef.current += 1;
      else releasedFramesRef.current = 0;
      if (releasedFramesRef.current >= AUTO_RELEASE_FRAMES) {
        triggeredRef.current = false;
        stableFramesRef.current = 0;
        setPhase("waiting_hand");
      } else {
        setPhase("remove_hand");
      }
    };
    image.src = frameUrl;
    return () => { cancelled = true; image.onload = null; image.onerror = null; };
  }, [active, busy, frameUrl]);

  return { phase, message: automaticRecognitionMessage(phase) };
}

function useToast() {
  const [toast, setToast] = useState<{ tone: "success" | "warning" | "danger" | "info"; message: string }>();
  const timer = useRef<number>();
  const announce = useCallback((message: string, tone: "success" | "warning" | "danger" | "info" = "info") => {
    if (timer.current !== undefined) window.clearTimeout(timer.current);
    setToast({ message, tone });
    timer.current = window.setTimeout(() => {
      timer.current = undefined;
      setToast(undefined);
    }, 4200);
  }, []);
  useEffect(() => () => {
    if (timer.current !== undefined) window.clearTimeout(timer.current);
  }, []);
  return { toast, announce };
}

function App() {
  const [page, setPage] = useState<PageKey>(() => pageFromHash());
  const [bootstrap, setBootstrap] = useState<BootstrapData>(EMPTY_BOOTSTRAP);
  const [candidateInventory, setCandidateInventory] = useState<CandidateInventoryData>(EMPTY_CANDIDATE_INVENTORY);
  const [modelInventory, setModelInventory] = useState<ModelInventoryData>(EMPTY_MODEL_INVENTORY);
  const [health, setHealth] = useState<HealthStatus>({ status: "unknown", message: "尚未连接服务" });
  const [cameras, setCameras] = useState<CameraDevice[]>([]);
  const [modelListReady, setModelListReady] = useState(false);
  const [cameraListReady, setCameraListReady] = useState(false);
  const [loading, setLoading] = useState(true);
  const [drawer, setDrawer] = useState<"config" | "templates" | "system" | null>(null);
  const [config, setConfig] = useState<RecognitionConfig>({
    modelId: EMPTY_BOOTSTRAP.defaults.modelId,
    detectorId: EMPTY_BOOTSTRAP.defaults.detectorId,
    palmGateId: EMPTY_BOOTSTRAP.defaults.palmGateId,
    backend: "npu",
    precision: EMPTY_BOOTSTRAP.defaults.precision,
    threshold: EMPTY_BOOTSTRAP.defaults.threshold,
    // Full camera frames always use palm detection. The pre-cropped
    // switch remains an opt-in only for uploaded 128 x 128 ROI.
    assumeRoi: false,
  });
  const { toast, announce } = useToast();

  const refresh = useCallback(async () => {
    setLoading(true);
    const [bootstrapResult, healthResult, camerasResult, candidateInventoryResult, modelInventoryResult] = await Promise.allSettled([
      api.bootstrap(),
      api.health(),
      api.cameras(),
      api.candidateInventory(),
      api.modelInventory(),
    ]);
    setModelListReady(bootstrapResult.status === "fulfilled");
    setCameraListReady(camerasResult.status === "fulfilled");
    const healthProfile = healthResult.status === "fulfilled" ? healthResult.value.releaseProfile : undefined;
    if (bootstrapResult.status === "fulfilled") {
      const value = bootstrapResult.value;
      const profile = value.releaseProfile || healthProfile;
      setBootstrap(value);
      setConfig((current) => {
        const models = value.models.filter((model) => isModelSelectable(model, profile));
        const detectors = value.detectors.filter((detector) => isDetectorSelectable(detector));
        return {
          ...current,
          modelId: models.some((model) => model.id === current.modelId)
            ? current.modelId
            : models.find((model) => model.id === value.defaults.modelId)?.id || models[0]?.id || "",
          detectorId: detectors.some((detector) => detector.id === current.detectorId)
            ? current.detectorId
            : detectors.find((detector) => detector.id === value.defaults.detectorId)?.id || detectors[0]?.id || "",
          palmGateId: value.defaults.palmGateId || current.palmGateId,
          backend: "npu",
          precision: value.defaults.precision || current.precision,
          threshold: value.defaults.threshold || current.threshold,
        };
      });
    } else {
      setBootstrap(EMPTY_BOOTSTRAP);
      setConfig((current) => ({ ...current, modelId: "", detectorId: "", backend: "npu", precision: "mixed_fp16" }));
    }
    if (healthResult.status === "fulfilled") setHealth(healthResult.value);
    else setHealth({ status: "unknown", message: "无法连接工作台服务" });
    if (camerasResult.status === "fulfilled") setCameras(camerasResult.value);
    else setCameras([]);
    if (candidateInventoryResult.status === "fulfilled") setCandidateInventory(candidateInventoryResult.value);
    else setCandidateInventory(EMPTY_CANDIDATE_INVENTORY);
    if (modelInventoryResult.status === "fulfilled") setModelInventory(modelInventoryResult.value);
    else setModelInventory(EMPTY_MODEL_INVENTORY);
    const failed = [bootstrapResult, healthResult, camerasResult, candidateInventoryResult, modelInventoryResult].some((result) => result.status === "rejected");
    if (failed) announce("工作台服务不可用或模型清单未完整返回，未显示本地伪造模型。", "warning");
    setLoading(false);
  }, [announce]);

  useEffect(() => { void refresh(); }, [refresh]);
  useEffect(() => {
    const onHashChange = () => setPage(pageFromHash());
    window.addEventListener("hashchange", onHashChange);
    if (!window.location.hash) window.history.replaceState(null, "", "#live");
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  const selectableModels = bootstrap.models.filter((model) => isModelSelectable(model, bootstrap.releaseProfile));
  const activeModel = selectableModels.find((model) => model.id === config.modelId);
  const selectableDetectors = bootstrap.detectors.filter((detector) => isDetectorSelectable(detector));
  const activeDetector = selectableDetectors.find((detector) => detector.id === config.detectorId);
  const setConfigValue = <K extends keyof RecognitionConfig>(key: K, value: RecognitionConfig[K]) => {
    setConfig((current) => ({ ...current, [key]: value }));
  };

  const openPage = (next: PageKey) => {
    setPage(next);
    if (window.location.hash !== `#${next}`) window.history.pushState(null, "", `#${next}`);
    setDrawer(null);
  };

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand-lockup">
          <div className="brand-mark" aria-hidden="true"><Fingerprint /></div>
          <div><p className="brand-kicker">PALMPRINT / NPU WORKBENCH</p><h1>掌纹识别工作台</h1></div>
        </div>
        <div className="topbar__right">
          <div className="device-indicator"><span className="device-indicator__dot" data-tone={toneForStatus(health.status)} /><span>Ascend 310B · 触控终端</span></div>
          <StatusPill tone={toneForStatus(health.status)}>{health.status === "ok" ? "服务正常" : health.message || "等待连接"}</StatusPill>
          <Button variant="ghost" icon={RefreshCw} loading={loading} onClick={() => void refresh()}>刷新状态</Button>
        </div>
      </header>
      <div className="workspace">
        <aside className="sidebar" aria-label="主导航">
          <div className="sidebar__caption">工作区</div>
          <nav className="sidebar__nav">
            {NAV_ITEMS.map(({ key, label, icon: Icon, hint }) => (
              <button type="button" className={cx("nav-item", page === key && "is-active")} key={key} onClick={() => openPage(key)}>
                <Icon aria-hidden="true" /><span><strong>{label}</strong><small>{hint}</small></span><ChevronRight aria-hidden="true" className="nav-item__arrow" />
              </button>
            ))}
          </nav>
          <div className="sidebar__bottom">
            <div className="sidebar-health"><div className="sidebar-health__icon"><ShieldCheck /></div><div><strong>设备状态</strong><span>{health.message || "健康检查已启用"}</span></div></div>
            <button type="button" className="sidebar-link" onClick={() => setDrawer("system")}><Settings2 aria-hidden="true" />系统与资产详情</button>
            <small className="sidebar-version">版本 {bootstrap.appVersion || "开发版"}</small>
          </div>
        </aside>
        <main className="main-area">
          <div className="mobile-nav">
            {NAV_ITEMS.map(({ key, label, icon: Icon }) => <button type="button" className={cx(page === key && "is-active")} key={key} onClick={() => openPage(key)}><Icon aria-hidden="true" /><span>{label}</span></button>)}
          </div>
          {page === "live" ? <LivePage bootstrap={bootstrap} cameras={cameras} modelInventory={modelInventory} modelListReady={modelListReady} cameraListReady={cameraListReady} config={config} activeModel={activeModel} activeDetector={activeDetector} setConfigValue={setConfigValue} openConfig={() => setDrawer("config")} announce={announce} /> : null}
          {page === "enrollment" ? <EnrollmentPage bootstrap={bootstrap} cameras={cameras} config={config} setConfigValue={setConfigValue} announce={announce} openTemplates={() => setDrawer("templates")} /> : null}
          {page === "evaluation" ? <EvaluationPage candidateInventory={candidateInventory} modelInventory={modelInventory} releaseProfile={bootstrap.releaseProfile || health.releaseProfile} manualTestModelIds={bootstrap.manualTestPendingModelIds} announce={announce} /> : null}
          {page === "system" ? <SystemPage onRefresh={refresh} loading={loading} announce={announce} /> : null}
        </main>
      </div>
      <Drawer open={drawer === "config"} title="识别配置" description="配置只影响下一次识别，不会修改已保存模板。" onClose={() => setDrawer(null)} width="regular">
        <ConfigForm bootstrap={bootstrap} modelInventory={modelInventory} modelListReady={modelListReady} config={config} setConfigValue={setConfigValue} />
        {activeDetector?.notice ? <Notice tone="warning">{activeDetector.displayName}：{activeDetector.notice}</Notice> : null}
        {activeModel?.conversionOnly || activeModel?.usableForRecognition === false ? <Notice tone="warning">{activeModel.displayName} 仅用于转换验证，不能用于正式识别。</Notice> : null}
        {activeModel?.manualTestPending ? <Notice tone="warning">{activeModel.displayName} 处于人工测试阶段，尚未完成稳定性验收。</Notice> : null}
      </Drawer>
      <Drawer open={drawer === "templates"} title="掌纹模板管理" description="按人员编号汇总手掌模板；删除会同时移除关联采集图像。" onClose={() => setDrawer(null)} width="wide"><TemplateDrawer announce={announce} config={config} /></Drawer>
      <Drawer open={drawer === "system"} title="系统与资产" description="查看完整模型、数据集和摄像头清单。" onClose={() => setDrawer(null)} width="wide"><SystemDrawer announce={announce} /></Drawer>
      {toast ? <div className="toast-region" role="status"><Notice tone={toast.tone}>{toast.message}</Notice></div> : null}
    </div>
  );
}

function ConfigForm({ bootstrap, modelInventory, modelListReady, config, setConfigValue }: { bootstrap: BootstrapData; modelInventory: ModelInventoryData; modelListReady: boolean; config: RecognitionConfig; setConfigValue: <K extends keyof RecognitionConfig>(key: K, value: RecognitionConfig[K]) => void }) {
  const profile = bootstrap.releaseProfile;
  const selectableModels = bootstrap.models.filter((item) => isModelSelectable(item, profile));
  const selectableDetectors = bootstrap.detectors.filter((item) => isDetectorSelectable(item));
  const detector = selectableDetectors.find((item) => item.id === config.detectorId);
  const model = selectableModels.find((item) => item.id === config.modelId);
  const palmClassifiers = modelInventory.items.filter((item) => item.id.startsWith("palm_reject_"));
  const palmClassifier = palmClassifiers.find((item) => item.id === config.palmGateId);
  const palmClassifierChoices = palmClassifiers.length
    ? palmClassifiers.map((item) => ({
      value: item.id,
      label: item.runnable
        ? item.displayName
        : `${item.displayName}（不可运行：${item.reasons[0] || item.status}）`,
      disabled: !item.runnable,
    }))
    : [{ value: config.palmGateId || "", label: modelListReady ? "暂无掌心/手背分类器" : "分类器清单未连接", disabled: true }];
  const modelChoices = bootstrap.models.length
    ? [
      { value: "", label: selectableModels.length ? "请选择可运行模型" : "没有可运行模型", disabled: true },
      ...modelOptions(bootstrap.models, profile),
    ]
    : [{ value: "", label: modelListReady ? "暂无模型记录" : "模型服务未连接", disabled: true }];
  const detectorChoices = bootstrap.detectors.length
    ? [
      { value: "", label: selectableDetectors.length ? "请选择可运行检测模型" : "没有可运行检测模型", disabled: true },
      ...detectorOptions(bootstrap.detectors),
    ]
    : [{ value: "", label: modelListReady ? "暂无检测模型记录" : "模型服务未连接", disabled: true }];
  const changeModel = (modelId: string) => {
    const next = bootstrap.models.find((item) => item.id === modelId);
    setConfigValue("modelId", modelId);
    setConfigValue("backend", "npu");
    setConfigValue("precision", "mixed_fp16");
    if (next?.threshold !== undefined) setConfigValue("threshold", next.threshold);
  };
  return <div className="config-form">
    <SelectField label="手掌检测模型" value={detector?.id || ""} onChange={(event) => setConfigValue("detectorId", event.target.value)} options={detectorChoices} />
    {detector ? <div className="detector-choice-meta"><span>{detector.family === "picodet" ? "PicoDet" : "NanoDet"} · {detector.inputShape[2] || "--"} × {detector.inputShape[3] || "--"}</span><span>居中LetterBox到方形输入</span>{detector.taskMap !== undefined ? <span>离线mAP {detector.taskMap.toFixed(4)}</span> : null}{detector.rawNumericalGateOk === false ? <span className="stage-error">原始数值门未通过</span> : null}{detector.notice ? <span>{detector.notice}</span> : null}</div> : <Notice tone="danger">{modelListReady ? "返回的检测模型均不可运行；完整原因已保留在模型状态页。" : "模型服务未连接，请检查板端服务。"}</Notice>}
    <SelectField label="掌纹特征模型" value={model?.id || ""} onChange={(event) => changeModel(event.target.value)} options={modelChoices} />
    {!selectableModels.length ? <Notice tone="danger">{modelListReady ? "返回的模型均未通过当前配置的可运行准入；模型仍保留在选择列表中并显示禁用原因。" : "模型服务未连接，请检查板端服务。"}</Notice> : null}
    {model ? <div className="detector-choice-meta"><span>{model.admissionStatus || (model.manualTestPending ? "manual_test_pending" : "运行时准入字段已确认")}</span><span>{model.productionEnabled === false ? "非生产模型" : model.productionEnabled === true ? "生产准入" : "生产准入字段未声明"}</span>{model.revision ? <span>revision {model.revision.slice(0, 12)}</span> : null}</div> : null}
    {profile === "manual_test" ? <>
      <SelectField label="掌心/手背分类器" value={config.palmGateId} onChange={(event) => setConfigValue("palmGateId", event.target.value)} options={palmClassifierChoices} />
      {palmClassifier ? <div className="detector-choice-meta"><span>{palmClassifier.taskType}</span><span>{palmClassifier.runnable ? "manual_test可运行" : "不可运行"}</span><span>融合权重20%</span></div> : <Notice tone="warning">请选择一个可运行的掌心/手背分类器；未运行的清单项仍会保留并显示原因。</Notice>}
    </> : null}
    <div className="npu-lock"><ScanSearch aria-hidden="true" /><div><strong>手掌检测、掌心分类与掌纹特征分离</strong><span>未运行的清单项不会从选择器中静默移除。</span></div></div>
    <div className="npu-lock"><Zap aria-hidden="true" /><div><strong>Ascend NPU</strong><span>生产服务固定使用 NPU，不提供 CPU fallback。</span></div></div>
    <div className="npu-lock"><Zap aria-hidden="true" /><div><strong>混合 FP16</strong><span>生产模型固定使用 NPU mixed-FP16 OM。</span></div></div>
    <Toggle label="上传文件已是 ROI" description="仅对明确的 128 × 128 上传图像跳过手掌检测" checked={config.assumeRoi} onChange={(checked) => setConfigValue("assumeRoi", checked)} />
  </div>;
}

function PageHeader({ eyebrow, title, description, action }: { eyebrow: string; title: string; description: string; action?: React.ReactNode }) {
  return <div className="page-header"><div><p className="page-header__eyebrow">{eyebrow}</p><h2>{title}</h2><p>{description}</p></div>{action ? <div className="page-header__action">{action}</div> : null}</div>;
}

function recognitionBoxPresentation(result: RecognitionResult | undefined, busy: boolean, handPresent: boolean, cameraError?: string): {
  label: string;
  detail?: string;
  tone: "default" | "success" | "warning";
} {
  if (cameraError) return { label: "摄像头不可用", detail: cameraError, tone: "warning" };
  const hand = result?.hands[0];
  const best = hand?.matches[0];
  const score = hand?.score ?? best?.score;
  if (hand?.outcome === "roi_rejected") return { label: "ROI不合格", detail: hand.status, tone: "warning" };
  if (isAcceptedIdentity(hand)) {
    const side = hand?.palmSide === "left" ? "左掌" : hand?.palmSide === "right" ? "右掌" : undefined;
    return {
      label: hand?.displayName || hand?.userName || best?.displayName || best?.userName || "身份匹配",
      detail: [side, score === undefined ? undefined : `匹配 ${score.toFixed(3)}`].filter(Boolean).join(" · ") || undefined,
      tone: "success",
    };
  }
  if (handPresent && busy) return { label: "正在识别", tone: "default" };
  if (hand?.outcome === "candidates_only") return { label: "候选待复核", detail: hand.status, tone: "warning" };
  if (hand?.outcome === "below_threshold") return { label: "低于识别阈值", detail: hand.status, tone: "warning" };
  if (hand?.outcome === "no_templates") return { label: "未找到模板", detail: hand.status, tone: "warning" };
  if (hand?.outcome === "matched") return { label: "身份校验未通过", detail: hand.status, tone: "warning" };
  if (handPresent) return { label: "未匹配模板", detail: hand?.status, tone: "warning" };
  return { label: "手掌", tone: "default" };
}

const recognitionConfigKey = (config: RecognitionConfig): string => [
  config.modelId,
  config.detectorId,
  config.palmGateId,
  config.backend,
  config.precision,
  config.threshold,
  config.assumeRoi,
].join("|");

interface RecognitionBinding {
  result: RecognitionResult;
  source: "camera" | "upload";
  configKey: string;
  device: string;
  resolution: string;
  session?: CameraSessionSnapshot;
  fileUrl?: string;
  handTrackId: number;
  detectionAt: number;
}

interface ActiveRecognition {
  generation: number;
  source: "camera" | "upload";
  controller: AbortController;
}

function LivePage({ bootstrap, cameras, modelInventory, modelListReady, cameraListReady, config, activeModel, activeDetector, setConfigValue, openConfig, announce }: { bootstrap: BootstrapData; cameras: CameraDevice[]; modelInventory: ModelInventoryData; modelListReady: boolean; cameraListReady: boolean; config: RecognitionConfig; activeModel?: ModelOption; activeDetector?: DetectorOption; setConfigValue: <K extends keyof RecognitionConfig>(key: K, value: RecognitionConfig[K]) => void; openConfig: () => void; announce: (message: string, tone?: "success" | "warning" | "danger" | "info") => void }) {
  const activePalmGate = modelInventory.items.find((item) => item.id === config.palmGateId);
  const [file, setFile] = useState<File>();
  const [fileUrl, setFileUrl] = useState<string>();
  const [boundResult, setBoundResult] = useState<RecognitionBinding>();
  const [busy, setBusy] = useState(false);
  const [cameraActive, setCameraActive] = useState(false);
  const [cameraRetryToken, setCameraRetryToken] = useState(0);
  const [detectionRetryToken, setDetectionRetryToken] = useState(0);
  const [cameraDevice, setCameraDevice] = useState(cameras[0]?.device || "");
  const [resolution, setResolution] = useState("");
  const [captureResolution, setCaptureResolution] = useState<string>();
  const inputRef = useRef<HTMLInputElement>(null);
  const [liveDetection, setLiveDetection] = useState<RecognitionResult>();
  const [detectionError, setDetectionError] = useState<string>();
  const [recognitionError, setRecognitionError] = useState<string>();
  const lastAutoRecognitionAt = useRef(0);
  const liveDetectionRef = useRef<RecognitionResult>();
  const latestDetectionAt = useRef(0);
  const handTrackId = useRef(0);
  const activeRecognition = useRef<ActiveRecognition>();
  const recognitionGeneration = useRef(0);
  const fileRef = useRef<File>();
  const configRef = useRef(config);
  const cameraActiveRef = useRef(cameraActive);
  configRef.current = config;
  cameraActiveRef.current = cameraActive;

  const camera = useCameraLease(
    cameraActive,
    cameraDevice,
    resolution,
    cameraRetryToken,
  );
  const cameraRef = useRef(camera.session);
  cameraRef.current = camera.session;
  const sessionKey = cameraSessionKey(camera.session);
  const configKey = recognitionConfigKey(config);
  const cameraError = camera.error;

  const clearRecognition = useCallback(() => {
    activeRecognition.current?.controller.abort();
    activeRecognition.current = undefined;
    recognitionGeneration.current += 1;
    setBoundResult(undefined);
    setBusy(false);
  }, []);

  useEffect(() => { if (!cameraDevice && cameras[0]) setCameraDevice(cameras[0].device); }, [cameraDevice, cameras]);
  useEffect(() => {
    if (cameraDevice && cameras.some((each) => each.device === cameraDevice)) setCameraActive(true);
  }, [cameraDevice, cameras]);
  useEffect(() => {
    if (!cameras.length || !cameraDevice) return;
    const selected = cameras.find((each) => each.device === cameraDevice) || cameras[0];
    if (!selected.resolutions.includes(resolution)) setResolution(preferredLiveResolution(selected));
  }, [cameraDevice, cameras, resolution]);
  useEffect(() => {
    if (cameraActive && (!cameras.length || !cameras.some((each) => each.device === cameraDevice))) {
      setCameraActive(false);
      const nextDevice = cameras[0]?.device || "";
      setCameraDevice(nextDevice);
      if (nextDevice) setResolution(preferredLiveResolution(cameras[0]));
      setCaptureResolution(undefined);
      announce("摄像头节点已变化，已停止旧预览；请重新打开新设备。", "warning");
    }
  }, [announce, cameraActive, cameraDevice, cameras]);

  const reportedCameraError = useRef<string>();
  useEffect(() => {
    if (!cameraError) {
      reportedCameraError.current = undefined;
      return;
    }
    if (reportedCameraError.current !== cameraError) {
      reportedCameraError.current = cameraError;
      announce(cameraError, "danger");
    }
  }, [announce, cameraError]);

  useEffect(() => {
    clearRecognition();
    setLiveDetection(undefined);
    liveDetectionRef.current = undefined;
    latestDetectionAt.current = 0;
    handTrackId.current += 1;
    setDetectionError(undefined);
    setRecognitionError(undefined);
    setCaptureResolution(undefined);
  }, [cameraActive, clearRecognition, configKey, sessionKey]);

  const detectionEnabled = cameraActive && Boolean(cameraDevice) && Boolean(camera.session) && camera.ready;
  useEffect(() => {
    if (!detectionEnabled || !camera.session) return undefined;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    let controller: AbortController | undefined;
    const expectedSession = camera.session;
    const poll = async () => {
      controller = new AbortController();
      try {
        const next = await api.detectCamera(
          expectedSession.device,
          expectedSession.resolution,
          config.detectorId,
          expectedSession.token,
          controller.signal,
        );
        if (!stopped && sameCameraSession(cameraRef.current, expectedSession)) {
          liveDetectionRef.current = next;
          latestDetectionAt.current = Date.now();
          setLiveDetection(next);
          setCaptureResolution(next.captureResolution);
          setDetectionError(undefined);
        }
      } catch (error) {
        if (!stopped && !isAbortError(error)) {
          const detail = error instanceof ApiError ? error.message : "手掌检测失败";
          setDetectionError(detail.startsWith("手掌检测失败") ? detail : `手掌检测失败：${detail}`);
        }
      } finally {
        if (!stopped) timer = setTimeout(poll, 500);
      }
    };
    void poll();
    return () => {
      stopped = true;
      controller?.abort();
      clearTimeout(timer);
    };
  }, [camera.ready, camera.session, cameraDevice, config.detectorId, detectionEnabled, detectionRetryToken, resolution]);

  useEffect(() => () => { if (fileUrl) URL.revokeObjectURL(fileUrl); }, [fileUrl]);
  const chooseFile = (next?: File) => {
    if (!next) return;
    clearRecognition();
    setRecognitionError(undefined);
    if (fileUrl) URL.revokeObjectURL(fileUrl);
    fileRef.current = next;
    setFile(next);
    setFileUrl(URL.createObjectURL(next));
  };

  const runUpload = async () => {
    if (!activeModel || !config.modelId) { announce("当前没有通过 NPU 准入的模型。", "danger"); return; }
    if (!activeDetector || !config.detectorId) { announce("当前没有可用的手掌检测模型。", "danger"); return; }
    if (!file || busy) { if (!file) announce("请先选择一张掌纹图像。", "warning"); return; }
    const requestConfig = { ...config };
    const requestConfigKey = recognitionConfigKey(requestConfig);
    const expectedFile = file;
    activeRecognition.current?.controller.abort();
    const controller = new AbortController();
    const generation = ++recognitionGeneration.current;
    activeRecognition.current = { generation, source: "upload", controller };
    setBoundResult(undefined);
    setRecognitionError(undefined);
    setBusy(true);
    try {
      const next = await api.recognize(expectedFile, requestConfig, controller.signal);
      if (activeRecognition.current?.generation !== generation
        || recognitionConfigKey(configRef.current) !== requestConfigKey
        || fileRef.current !== expectedFile) return;
      setBoundResult({
        result: next,
        source: "upload",
        configKey: requestConfigKey,
        device: "",
        resolution: "",
        fileUrl,
        handTrackId: 0,
        detectionAt: Date.now(),
      });
      announce("识别完成。", "success");
    } catch (error) {
      if (isAbortError(error)
        || activeRecognition.current?.generation !== generation
        || recognitionConfigKey(configRef.current) !== requestConfigKey
        || fileRef.current !== expectedFile) return;
      const message = error instanceof ApiError ? error.message : "识别失败，请检查输入。";
      setRecognitionError(message);
      announce(message, "danger");
    } finally {
      if (activeRecognition.current?.generation === generation) {
        activeRecognition.current = undefined;
        setBusy(false);
      }
    }
  };

  const runCamera = useCallback(async (announceCompletion = true) => {
    if (!activeModel || !config.modelId) { announce("当前没有通过 NPU 准入的模型。", "danger"); return; }
    if (!cameraDevice) { announce("未检测到板载摄像头。", "warning"); return; }
    if (!camera.ready || !camera.session) { announce("摄像头会话尚未就绪。", "warning"); return; }
    if (busy) return;
    const expectedSession = camera.session;
    const requestConfig = { ...config };
    const requestConfigKey = recognitionConfigKey(requestConfig);
    const expectedTrack = handTrackId.current;
    const expectedDetectionAt = latestDetectionAt.current;
    const expectedBox = liveDetectionRef.current?.hands[0]?.bboxXyxy;
    activeRecognition.current?.controller.abort();
    const controller = new AbortController();
    const generation = ++recognitionGeneration.current;
    activeRecognition.current = { generation, source: "camera", controller };
    setBoundResult(undefined);
    setRecognitionError(undefined);
    setBusy(true);
    try {
      const next = await api.recognizeCamera(
        expectedSession.device,
        expectedSession.resolution,
        requestConfig,
        expectedSession.token,
        controller.signal,
      );
      const currentBox = liveDetectionRef.current?.hands[0]?.bboxXyxy;
      const sameHandGeometry = !expectedBox
        || !currentBox
        || boxIntersectionOverUnion(expectedBox, currentBox) >= 0.12;
      const stillCurrent = activeRecognition.current?.generation === generation
        && cameraActiveRef.current
        && sameCameraSession(cameraRef.current, expectedSession)
        && recognitionConfigKey(configRef.current) === requestConfigKey
        && handTrackId.current === expectedTrack
        && sameHandGeometry;
      if (!stillCurrent) return;
      setBoundResult({
        result: next,
        source: "camera",
        configKey: requestConfigKey,
        device: expectedSession.device,
        resolution: expectedSession.resolution,
        session: expectedSession,
        handTrackId: expectedTrack,
        detectionAt: latestDetectionAt.current || expectedDetectionAt,
      });
      if (announceCompletion) announce("已完成当前帧识别。", "success");
    } catch (error) {
      if (isAbortError(error)
        || activeRecognition.current?.generation !== generation
        || recognitionConfigKey(configRef.current) !== requestConfigKey
        || !sameCameraSession(cameraRef.current, expectedSession)) return;
      const message = error instanceof ApiError ? error.message : "掌纹识别失败。";
      setRecognitionError(message);
      announce(message, "danger");
    } finally {
      if (activeRecognition.current?.generation === generation) {
        activeRecognition.current = undefined;
        setBusy(false);
      }
    }
  }, [activeModel, announce, busy, camera.ready, camera.session, cameraDevice, config]);

  const liveHandPresent = Boolean(cameraActive && liveDetection?.hands.length);
  useEffect(() => {
    if (!cameraActive || !liveDetection) return;
    liveDetectionRef.current = liveDetection;
    if (liveDetection.hands.length) return;
    handTrackId.current += 1;
    setBoundResult((current) => current?.source === "camera" ? undefined : current);
    if (activeRecognition.current?.source === "camera") {
      // The incremented generation makes any already-dispatched response stale.
      recognitionGeneration.current += 1;
      activeRecognition.current.controller.abort();
      activeRecognition.current = undefined;
      setBusy(false);
    }
  }, [cameraActive, liveDetection]);

  useEffect(() => {
    if (!detectionError) return;
    handTrackId.current += 1;
    setBoundResult((current) => current?.source === "camera" ? undefined : current);
    if (activeRecognition.current?.source === "camera") {
      recognitionGeneration.current += 1;
      activeRecognition.current.controller.abort();
      activeRecognition.current = undefined;
      setBusy(false);
    }
  }, [detectionError]);
  useEffect(() => {
    if (!cameraActive || !liveHandPresent || busy || !activeModel || !activeDetector) return;
    const now = Date.now();
    if (now - lastAutoRecognitionAt.current < AUTO_RECOGNITION_INTERVAL_MS) return;
    lastAutoRecognitionAt.current = now;
    void runCamera(false);
  }, [activeDetector, activeModel, busy, cameraActive, liveHandPresent, runCamera]);

  const resultIsCurrent = Boolean(boundResult
    && boundResult.configKey === configKey
    && (boundResult.source === "upload"
      ? boundResult.fileUrl === fileUrl
      : cameraActive
        && sameCameraSession(boundResult.session, camera.session)
        && boundResult.handTrackId === handTrackId.current));
  const result = resultIsCurrent ? boundResult?.result : undefined;
  const frameUrl = liveDetection?.previewUrl;
  const preview = result?.previewUrl || fileUrl;
  const boxPresentation = recognitionBoxPresentation(
    result,
    busy,
    cameraActive ? liveHandPresent : Boolean(result?.hands.length),
    cameraActive ? cameraError : undefined,
  );
  const neutralBox = { label: "手掌", tone: "default" as const };
  const annotatedCameraBoxes = (liveDetection?.hands || []).map((box, index) => ({
    ...box,
    ...(index === 0 ? boxPresentation : neutralBox),
  }));
  const annotatedResultBoxes = (result?.hands || []).map((box, index) => ({
    ...box,
    ...(index === 0 ? boxPresentation : neutralBox),
  }));
  const selectedCamera = cameras.find((each) => each.device === cameraDevice);
  const selectCamera = (device: string) => {
    const nextCamera = cameras.find((each) => each.device === device);
    setCameraDevice(device);
    setResolution(preferredLiveResolution(nextCamera));
  };
  const inputState = !cameraListReady
    ? "摄像头服务未连接"
    : cameraError
    ? "已发现节点，取流失败"
    : cameraActive
    ? `${selectedCamera?.name || cameraDevice} ${captureResolution ? `· ${captureResolution}` : "· 正在取流"}`
    : cameras.length
      ? "已发现摄像头，等待取流"
      : "未发现可采集节点";
  const inputTone = !cameraListReady || cameraError ? "blocked" : cameraActive ? "ready" : cameras.length ? "waiting" : "blocked";
  const currentHandOutcome = result?.hands[0]?.outcome;
  const cameraStatusText = cameraError
    ? "摄像头会话失败"
    : recognitionError
      ? "身份识别失败"
      : detectionError
        ? "手掌检测失败"
        : busy
          ? "正在判断掌心/手背"
          : currentHandOutcome === "not_palm"
            ? "检测到手背或非掌心，未执行身份识别"
            : currentHandOutcome === "roi_rejected"
              ? "ROI质量未通过"
              : currentHandOutcome === "matched"
                ? "掌心匹配完成"
                : currentHandOutcome === "below_threshold"
                  ? "掌心有效，匹配分数低于阈值"
                  : currentHandOutcome === "candidates_only"
                    ? "掌心有效，仅提供候选"
                    : liveHandPresent
                      ? "检测到手部区域，正在判断掌心/手背"
                      : "等待手部区域进入画面";
  const cameraStatusWarning = Boolean(
    cameraError
    || recognitionError
    || detectionError
    || ["not_palm", "roi_rejected", "below_threshold"].includes(currentHandOutcome || "")
  );
  const cameraStatusTone = cameraStatusWarning ? "warning" : liveHandPresent ? "active" : "waiting";
  return <div className="page page--live">
    <PageHeader eyebrow="01 / 识别" title="实时识别" description="每次只识别一只手，识别状态和结果实时叠加在视频画面中。" action={<Button variant="secondary" icon={SlidersHorizontal} onClick={openConfig}>识别配置</Button>} />
    <section className="live-readiness" aria-label="当前运行配置">
      <div className="live-readiness__item" data-tone={inputTone}><Camera aria-hidden="true" /><span><small>采集输入</small><strong>{inputState}</strong></span></div>
      <div className="live-readiness__item" data-tone={activeDetector ? "ready" : "blocked"}><ScanSearch aria-hidden="true" /><span><small>手掌检测</small><strong>{activeDetector?.displayName || (modelListReady ? "暂无可用检测模型" : "模型服务未连接")}</strong></span></div>
      <div className="live-readiness__item" data-tone={activeModel ? "ready" : "blocked"}><Fingerprint aria-hidden="true" /><span><small>掌纹特征</small><strong>{activeModel?.displayName || (modelListReady ? "暂无可用模型" : "模型服务未连接")}</strong></span></div>
      <div className="live-readiness__item" data-tone={activePalmGate?.runnable ? "ready" : "blocked"}><ShieldCheck aria-hidden="true" /><span><small>掌心分类</small><strong>{activePalmGate?.displayName || (modelListReady ? "暂无可用分类器" : "分类器清单未连接")}</strong></span></div>
    </section>
    <div className="live-layout">
      <section className="live-main">
        <Panel title="输入画面" eyebrow="CAPTURE" action={<span className="panel-note">支持上传与 V4L2 摄像头</span>}>
          <div className="capture-input-row">
            <input ref={inputRef} type="file" accept="image/*" className="visually-hidden" onChange={(event) => chooseFile(event.currentTarget.files?.[0])} />
            <Button variant="secondary" icon={Upload} onClick={() => inputRef.current?.click()}>选择图像</Button>
            <SelectField label="摄像头" value={cameraDevice} onChange={(event) => selectCamera(event.target.value)} options={cameras.length ? cameras.map((each) => ({ value: each.device, label: `${each.name} · ${each.device}` })) : [{ value: "", label: "未检测到摄像头", disabled: true }]} />
            <SelectField label="分辨率" value={resolution} onChange={(event) => setResolution(event.target.value)} options={(selectedCamera?.resolutions || []).map((item) => ({ value: item, label: item }))} />
            <span className="camera-effective-resolution">实际输入：{captureResolution || "等待首帧"}</span>
          </div>
          <div className="capture-strip capture-strip--secondary">
            {file ? <><span className="file-chip"><FileImage aria-hidden="true" />{file.name}</span><Button variant="primary" icon={ScanLine} loading={busy} onClick={() => void runUpload()} disabled={!activeModel}>识别上传图像</Button></> : <span className="capture-hint">{cameraError ? "摄像头已发现，暂无可用画面" : cameraActive ? "摄像头已自动开启，无需手动拍照" : "可上传图像进行识别"}</span>}
          </div>
          {cameraError || detectionError || recognitionError ? <div className="camera-controls camera-controls--actions">
            {cameraError ? <Button variant="secondary" icon={RefreshCw} onClick={() => setCameraRetryToken((value) => value + 1)}>重试摄像头</Button> : null}
            {!cameraError && (detectionError || recognitionError) ? <Button variant="secondary" icon={RefreshCw} onClick={() => { setDetectionError(undefined); setRecognitionError(undefined); setDetectionRetryToken((value) => value + 1); }}>重试检测</Button> : null}
          </div> : null}
          <ImageStage imageUrl={cameraActive ? liveDetection?.previewUrl || frameUrl : preview} mirror={cameraActive} boxes={cameraActive ? annotatedCameraBoxes : annotatedResultBoxes} coordinateResolution={cameraActive ? liveDetection?.captureResolution : result?.captureResolution} statusOverlay={cameraActive ? <div className="live-camera-status" data-tone={cameraStatusTone}><span className="live-dot" aria-hidden="true" />{cameraStatusText}</div> : undefined} title={cameraError ? "摄像头会话失败" : detectionError ? "手掌检测失败" : "正在连接摄像头"} description={cameraError || detectionError || recognitionError || "检测到摄像头后会自动打开。"} active={cameraActive && !cameraError} error={Boolean(cameraError)} objectFit="contain" onUpload={() => inputRef.current?.click()} />
        </Panel>
      </section>
    </div>
  </div>;
}

function ResultSummary({ result }: { result: RecognitionHand }) {
  const best = result.matches[0];
  const resultName = result.outcome === "roi_rejected" ? result.status : result.displayName || result.userName || best?.displayName || best?.userName || (result.matches.length ? "候选待复核" : "未找到模板");
  const totalMs = result.timing["total ms"];
  const isCalibrated = result.calibrationReady === true;
  const manualThreshold = result.calibrationMode === "manual_threshold";
  const acceptedIdentity = isAcceptedIdentity(result);
  return <div className="result-summary">
    <div className={cx("result-banner", acceptedIdentity ? "result-banner--success" : "result-banner--warning")}>
      <div>
        <span className="result-banner__label">{result.outcome === "candidates_only" ? "候选检索" : acceptedIdentity ? (manualThreshold ? "人工阈值匹配" : "最佳匹配") : "需要处理"}</span>
        <strong>{resultName}</strong>
        {best?.personId ? <span>{best.personId}</span> : null}
      </div>
      <strong className="result-banner__score">{result.outcome === "roi_rejected" || result.outcome === "no_templates" ? "--" : (result.score ?? best?.score ?? 0).toFixed(3)}</strong>
    </div>
    {!isCalibrated && result.outcome === "candidates_only" ? <Notice tone="info">本机可见光阈值尚未校准，当前仅提供 Top-K 候选与分数，不判定身份是否通过。</Notice> : null}
    {!isCalibrated && manualThreshold ? <Notice tone="warning">当前使用人工测试阈值 {result.calibrationThreshold?.toFixed(3) ?? "--"}；结果用于测试，不能替代本机正式校准。</Notice> : null}
    <div className="result-facts">
      <div><span>模板库</span><strong>{result.templateSummary ? `${result.templateSummary.palmCount} 掌 / ${result.templateSummary.personCount} 人` : "--"}</strong></div>
      <div><span>候选数</span><strong>{result.matches.length}</strong></div>
      <div><span>ROI清晰度</span><strong>{typeof result.quality.sharpness === "number" ? result.quality.sharpness.toFixed(1) : "--"}</strong></div>
      <div><span>掌心概率</span><strong>{result.palmGate ? result.palmGate.palmProbability.toFixed(3) : "--"}</strong></div>
      <div><span>融合分</span><strong>{result.decision?.fusedScore !== undefined ? result.decision.fusedScore.toFixed(3) : "--"}</strong></div>
      <div><span>总耗时</span><strong>{formatMs(totalMs)}</strong></div>
    </div>
    <div className="match-list">
      <div className="section-label">TOP-K 候选</div>
      {result.matches.map((match, index) => <div className="match-row" key={`${match.palmId || match.userId || match.userName}-${index}`}>
        <span className="match-rank">{index + 1}</span>
        <span className="match-name">{match.displayName || match.userName}<small>{match.personId || "未标注编号"}</small></span>
        <strong>{match.score.toFixed(3)}</strong>
      </div>)}
    </div>
  </div>;
}

function EnrollmentPage({ bootstrap, cameras, config, setConfigValue, announce, openTemplates }: { bootstrap: BootstrapData; cameras: CameraDevice[]; config: RecognitionConfig; setConfigValue: <K extends keyof RecognitionConfig>(key: K, value: RecognitionConfig[K]) => void; announce: (message: string, tone?: "success" | "warning" | "danger" | "info") => void; openTemplates: () => void }) {
  const [personId, setPersonId] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [palmSide, setPalmSide] = useState<"left" | "right">("left");
  const [reenrollPalmId, setReenrollPalmId] = useState<string>();
  const [enrollmentTarget, setEnrollmentTarget] = useState("__new__");
  const [knownTemplates, setKnownTemplates] = useState<TemplateItem[]>([]);
  const [mode, setMode] = useState<"self_service" | "assisted">("self_service");
  const [session, setSession] = useState<EnrollmentSession>();
  const [cameraDevice, setCameraDevice] = useState(cameras[0]?.device || "");
  const [resolution, setResolution] = useState("");
  const [busy, setBusy] = useState(false);
  const [reviewOriginal, setReviewOriginal] = useState(false);
  const [reviewSampleId, setReviewSampleId] = useState<string>();
  const terminalNotice = useRef<string>();
  const running = Boolean(session && ["camera_opening", "countdown", "waiting_position", "stabilizing", "collecting", "saving"].includes(session.phase || ""));
  useEffect(() => {
    if (running || busy) return undefined;
    let alive = true;
    const controller = new AbortController();
    void api.templates(config, controller.signal).then((items) => {
      if (alive) setKnownTemplates(items);
    }).catch((error) => {
      if (alive && !isAbortError(error)) setKnownTemplates([]);
    });
    return () => {
      alive = false;
      controller.abort();
    };
  }, [busy, config, running]);
  // Once the server creates a session, it owns the workflow mode. This keeps
  // a local selector state from making a self-service session look reviewed.
  const sessionMode = session?.mode === "assisted" ? "assisted" : session ? "self_service" : mode;
  const isAssistedSession = sessionMode === "assisted";
  const reviewActionsEnabled = isAssistedSession && session?.reviewActionsEnabled === true;
  const count = session?.samples.length || 0;
  const selectedCamera = cameras.find((camera) => camera.device === cameraDevice) || cameras[0];
  const selectEnrollmentCamera = (device: string) => {
    const nextCamera = cameras.find((camera) => camera.device === device);
    setCameraDevice(device);
    setResolution(preferredCameraResolution(nextCamera));
  };
  const selectEnrollmentTarget = (target: string) => {
    setEnrollmentTarget(target);
    if (target === "__new__") {
      setReenrollPalmId(undefined);
      setPersonId("");
      setDisplayName("");
      return;
    }
    const existing = knownTemplates.find((item) => item.id === target);
    if (!existing) return;
    setReenrollPalmId(existing.palmId || existing.id);
    setPersonId(existing.personId || "");
    setDisplayName(existing.displayName || existing.userName || "");
    setPalmSide(existing.palmSide === "right" ? "left" : "right");
  };
  const sessionRef = useRef<EnrollmentSession>();
  sessionRef.current = session;
  const terminalSession = Boolean(session && ["failed", "cancelled"].includes(session.phase || ""));
  const previewActive = !busy && !running && (!session || terminalSession);
  const preview = useCameraPreview(
    previewActive, cameraDevice, resolution, 0, announce,
  );
  const enrollmentFrame = preview.frameUrl;
  const enrollmentCameraError = preview.error;
  const [enrollmentDetection, setEnrollmentDetection] = useState<RecognitionResult>();
  const [enrollmentDetectionError, setEnrollmentDetectionError] = useState<string>();
  const previewSessionKey = cameraSessionKey(preview.session);
  const detectBeforeEnrollment = previewActive
    && preview.ready
    && Boolean(preview.session)
    && Boolean(enrollmentFrame)
    && !enrollmentCameraError;
  useEffect(() => {
    setEnrollmentDetection(undefined);
    setEnrollmentDetectionError(undefined);
    if (!detectBeforeEnrollment || !preview.session) return undefined;
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout>;
    let controller: AbortController | undefined;
    const expectedSession = preview.session;
    const poll = async () => {
      controller = new AbortController();
      try {
        const next = await api.detectCamera(
          expectedSession.device,
          expectedSession.resolution,
          config.detectorId,
          expectedSession.token,
          controller.signal,
        );
        if (!cancelled) {
          setEnrollmentDetection(next);
          setEnrollmentDetectionError(undefined);
        }
      } catch (error) {
        if (!cancelled && !isAbortError(error)) {
          const detail = error instanceof ApiError ? error.message : "手掌检测失败";
          setEnrollmentDetectionError(detail.startsWith("手掌检测失败") ? detail : `手掌检测失败：${detail}`);
        }
      } finally {
        if (!cancelled) timer = setTimeout(poll, 500);
      }
    };
    void poll();
    return () => {
      cancelled = true;
      controller?.abort();
      clearTimeout(timer);
    };
  }, [config.detectorId, detectBeforeEnrollment, previewSessionKey]);
  useEffect(() => () => {
    const current = sessionRef.current;
    if (current && !["completed", "cancelled"].includes(current.phase || "")) {
      void api.deleteEnrollmentSession(current.id).catch(() => undefined);
    }
  }, []);

  useEffect(() => {
    if (!cameras.length) {
      if (cameraDevice) {
        setCameraDevice("");
        setResolution(preferredCameraResolution());
        announce("摄像头节点已移除，等待新的采集设备。", "warning");
      }
      return;
    }
    if (cameraDevice && cameras.some((camera) => camera.device === cameraDevice)) return;
    const replacement = cameras[0];
    setCameraDevice(replacement.device);
    setResolution(preferredCameraResolution(replacement));
    announce(
      cameraDevice
        ? `原摄像头节点已移除，已切换到 ${replacement.name}。`
        : `已选择采集摄像头 ${replacement.name}。`,
      cameraDevice ? "warning" : "info",
    );
  }, [announce, cameraDevice, cameras]);
  useEffect(() => {
    if (!selectedCamera) return;
    if (!selectedCamera.resolutions.includes(resolution)) setResolution(preferredCameraResolution(selectedCamera));
  }, [resolution, selectedCamera]);
  useEffect(() => {
    if (!session?.id || !running) return undefined;
    let alive = true;
    const poll = async () => {
      try {
        const next = await api.enrollmentSession(session.id);
        if (!alive) return;
        setSession(next);
        if (["completed", "failed"].includes(next.phase || "") && terminalNotice.current !== `${next.id}:${next.phase}`) {
          terminalNotice.current = `${next.id}:${next.phase}`;
          announce(next.guide || (next.phase === "completed" ? "模板已保存。" : "注册失败。"), next.phase === "completed" ? "success" : "danger");
        }
      } catch (error) {
        if (alive) announce(error instanceof ApiError ? error.message : "注册状态读取失败。", "danger");
      }
    };
    void poll();
    let timer: ReturnType<typeof setTimeout>;
    const nextPoll = async () => {
      await poll();
      if (alive) timer = setTimeout(nextPoll, 500);
    };
    // Do not overlap status requests while a board worker is busy.
    timer = setTimeout(nextPoll, 500);
    return () => { alive = false; window.clearTimeout(timer); };
  }, [announce, running, session?.id]);

  const changeEnrollmentModel = (modelId: string) => {
    const next = bootstrap.models.find((item) => item.id === modelId);
    setConfigValue("modelId", modelId);
    setConfigValue("backend", "npu");
    setConfigValue("precision", "mixed_fp16");
    if (next?.threshold !== undefined) setConfigValue("threshold", next.threshold);
  };
  const enrollmentModel = bootstrap.models.find((model) => model.id === config.modelId);
  const enrollmentDetector = bootstrap.detectors.find((detector) => detector.id === config.detectorId);
  const enrollmentModelReason = !enrollmentModel
    ? "未选择掌纹特征模型"
    : modelDisabledReason(enrollmentModel, bootstrap.releaseProfile);
  const enrollmentDetectorReason = !enrollmentDetector
    ? "未选择手掌检测模型"
    : detectorDisabledReason(enrollmentDetector);
  const enrollmentConfigurationReady = !enrollmentModelReason && !enrollmentDetectorReason;
  const start = async () => {
    if (!enrollmentConfigurationReady || !enrollmentModel || !enrollmentDetector) {
      announce(enrollmentModelReason || enrollmentDetectorReason || "所选模型或检测器不可运行。", "danger");
      return;
    }
    if (!cameraDevice) { announce("未检测到可用摄像头。", "warning"); return; }
    if (!preview.ready || !preview.session) {
      announce("摄像头预览会话尚未建立，暂时不能开始采集。", "warning");
      return;
    }
    setBusy(true);
    try {
      terminalNotice.current = undefined;
      if (reenrollPalmId) {
        const latestTemplates = await api.templates(config);
        setKnownTemplates(latestTemplates);
        if (!latestTemplates.some((item) => (item.palmId || item.id) === reenrollPalmId)) {
          setReenrollPalmId(undefined);
          setEnrollmentTarget("__new__");
          setPersonId("");
          setDisplayName("");
          announce("原登记对象已被删除，已切换为新人员。请重新点击开始采集。", "warning");
          return;
        }
      }
      // Release the exact preview token before the server worker can reserve
      // the camera for automatic enrollment.
      await preview.release();
      let startDevice = preview.session.device;
      let selected = cameras.find((camera) => camera.device === startDevice);
      if (!selected) {
        selected = cameras[0];
        if (!selected) throw new ApiError("预览摄像头已移除，且没有可用的替代设备。");
        startDevice = selected.device;
        setCameraDevice(startDevice);
        announce(`原摄像头已移除，自动采集将使用 ${selected.name}。`, "warning");
      }
      const startResolution = selected.resolutions.includes(resolution)
        ? resolution
        : preferredCameraResolution(selected);
      if (startResolution !== resolution) setResolution(startResolution);
      const created = await api.createEnrollmentSession(config, {
        displayName: displayName.trim() || undefined,
        mode,
        palmSide,
        reenrollPalmId,
      });
      setSession(created);
      setPersonId(created.personId || personId);
      let started: EnrollmentSession;
      try {
        started = await api.startEnrollmentAutoCapture(created.id, startDevice, startResolution);
      } catch (error) {
        await api.deleteEnrollmentSession(created.id);
        setSession(undefined);
        throw error;
      }
      setMode(started.mode === "assisted" ? "assisted" : "self_service");
      setSession(started);
      announce(
        started.mode === "assisted"
          ? "已启动管理员审阅采集，采满 5 张后可剔除样本或确认保存。"
          : `已启动自助自动采集，请保持${palmSide === "left" ? "左掌" : "右掌"}掌心朝向摄像头。`,
        "info",
      );
    } catch (error) {
      if (reenrollPalmId && error instanceof ApiError && error.status === 404) {
        try {
          setKnownTemplates(await api.templates(config));
        } catch {
          setKnownTemplates([]);
        }
        setReenrollPalmId(undefined);
        setEnrollmentTarget("__new__");
        setPersonId("");
        setDisplayName("");
        announce("原登记对象已被删除，模板列表已刷新并切换为新人员。请重新点击开始采集。", "warning");
      } else {
        announce(error instanceof ApiError ? error.message : "无法启动自动采集。", "danger");
      }
    } finally { setBusy(false); }
  };
  const cancel = async () => {
    if (session?.id) {
      try { await api.deleteEnrollmentSession(session.id); }
      catch (error) { announce(error instanceof Error ? error.message : "取消失败，请重试", "danger"); return; }
    }
    terminalNotice.current = undefined;
    setSession(undefined);
    setPersonId("");
    setDisplayName("");
    setReenrollPalmId(undefined);
    setEnrollmentTarget("__new__");
    announce("本次注册已取消，已删除采集图像。", "info");
  };
  const discard = async (sampleId: string) => {
    if (!session?.id) return;
    setBusy(true);
    try {
      setSession(await api.discardEnrollmentSample(session.id, sampleId));
      announce("样本已删除，系统会自动补采。", "info");
    } catch (error) { announce(error instanceof ApiError ? error.message : "无法删除样本。", "danger"); } finally { setBusy(false); }
  };
  const commit = async () => {
    if (!session?.id) return;
    setBusy(true);
    try {
      const completed = await api.commitEnrollmentSession(session.id, { personId: session.personId || personId, displayName: displayName.trim() || undefined, config });
      setSession(completed);
      announce(completed.guide || "模板已保存。", "success");
    } catch (error) { announce(error instanceof ApiError ? error.message : "模板保存失败。", "danger"); } finally { setBusy(false); }
  };
  const latestSample = session?.samples.length ? session.samples[session.samples.length - 1] : undefined;
  const reviewSample = session?.samples.find((sample) => sample.id === reviewSampleId) || latestSample;
  const previewUrl = session?.phase === "reviewing" ? reviewOriginal ? reviewSample?.originalUrl : reviewSample?.roiUrl : session?.previewUrl || latestSample?.previewUrl || enrollmentDetection?.previewUrl || enrollmentFrame;
  const canStart = (!session || ["failed", "cancelled"].includes(session.phase || ""))
    && enrollmentConfigurationReady
    && preview.ready
    && Boolean(preview.session)
    && !busy;
  const activePersonId = session?.personId || personId;
  const startNextPerson = () => {
    terminalNotice.current = undefined;
    setPersonId("");
    setDisplayName("");
    setReenrollPalmId(undefined);
    setEnrollmentTarget("__new__");
    setPalmSide("left");
    setSession(undefined);
  };
  const startOtherHand = () => {
    if (!session?.palmId) return;
    terminalNotice.current = undefined;
    setReenrollPalmId(session.palmId);
    setEnrollmentTarget(session.palmId);
    setPalmSide(session.palmSide === "left" ? "right" : "left");
    setSession(undefined);
  };
  return <div className="page page--enrollment">
    <PageHeader eyebrow="02 / 注册" title="掌纹注册" description="默认先登记左掌，再继续登记同一人员的右掌；也可单独重录某一侧。画面中只保留一只掌心朝向摄像头的手，自动采集5张合格样本。" action={<Button variant="secondary" icon={Images} onClick={openTemplates}>掌纹模板管理</Button>} />
    <div className="enrollment-layout">
      <section className="enrollment-capture"><Panel title="自动采集画面" eyebrow="AUTO COLLECTION" action={<StatusPill tone={running ? "info" : session?.phase === "completed" ? "success" : session?.phase === "failed" ? "danger" : "neutral"}>{session?.phase || "ready"}</StatusPill>}>
        <div className="camera-controls camera-controls--compact"><SelectField label="摄像头" value={cameraDevice} onChange={(event) => selectEnrollmentCamera(event.target.value)} options={cameras.length ? cameras.map((camera) => ({ value: camera.device, label: `${camera.name} · ${camera.device}` })) : [{ value: "", label: "未检测到摄像头", disabled: true }]} /><SelectField label="分辨率" value={resolution} onChange={(event) => setResolution(event.target.value)} options={(selectedCamera?.resolutions || []).map((item) => ({ value: item, label: item }))} /></div>
        <ImageStage imageUrl={previewUrl} mirror title={enrollmentCameraError || session?.guide || "摄像头预览"} description={enrollmentCameraError || session?.guide || ""} active={running || previewActive} error={Boolean(enrollmentCameraError)} objectFit="contain" boxes={session?.detectionBoxes || enrollmentDetection?.hands} coordinateResolution={session?.actualResolution || enrollmentDetection?.captureResolution} countdown={session?.countdownRemaining} />
        {session?.phase === "reviewing" ? <div className="review-view"><div className="segmented"><button className={!reviewOriginal ? "is-active" : ""} onClick={() => setReviewOriginal(false)}>ROI</button><button className={reviewOriginal ? "is-active" : ""} onClick={() => setReviewOriginal(true)}>原图</button></div><SelectField label="审阅样本" value={reviewSample?.id || ""} onChange={(event) => setReviewSampleId(event.target.value)} options={session.samples.map((sample, index) => ({value: sample.id, label: `样本 ${index + 1}`}))} /></div> : null}
        <div className="enrollment-guide"><strong>{session?.guide || "自助模式采满 5 张后自动保存；管理员辅助模式支持审阅和剔除。"}</strong><small className="enrollment-mode">当前方式：{isAssistedSession ? reviewActionsEnabled ? "管理员审阅：可剔除样本或确认保存" : "管理员审阅（第 5 张后不会自动保存）" : "自助自动保存"}</small>{enrollmentDetectionError ? <span className="stage-error">{enrollmentDetectionError}</span> : null}{session?.lastError ? <span>{session.lastError}</span> : null}{session?.rejections && Object.keys(session.rejections).length ? <small>拒绝统计：{Object.entries(session.rejections).map(([reason, value]) => `${reason} ${value}`).join(" · ")}</small> : null}</div>
        <div className="sample-actions">{!session || terminalSession ? <Button variant="primary" icon={Camera} loading={busy} disabled={!canStart} onClick={() => void start()}>{mode === "assisted" ? "开始管理员采集" : "开始自动采集"}</Button> : null}{session?.phase === "completed" ? <><Button variant="secondary" icon={RefreshCw} disabled={busy || !session.palmId} onClick={startOtherHand}>{session.palmSide === "left" ? "继续登记右掌" : "登记同一人另一只掌"}</Button><Button variant="quiet" icon={RefreshCw} disabled={busy} onClick={startNextPerson}>登记下一位人员</Button></> : <Button variant="quiet" icon={RefreshCw} disabled={!session || busy} onClick={() => void cancel()}>{running ? "取消采集" : "清空本次注册"}</Button>}</div>
      </Panel></section>
      <aside className="enrollment-inspector"><Panel title="注册信息" eyebrow="PALM IDENTITY"><div className="identity-form"><SelectField label="登记对象" value={enrollmentTarget} disabled={running || Boolean(session)} onChange={(event) => selectEnrollmentTarget(event.target.value)} options={[{ value: "__new__", label: "新人员" }, ...knownTemplates.map((item) => ({ value: item.id, label: `${item.personId || item.userName} · ${item.palmSide === "left" ? "左掌" : item.palmSide === "right" ? "右掌" : "掌心"}` }))]} /><div className="field identity-auto-id"><span className="field__label">人员编号</span><strong>{activePersonId || "开始采集后自动分配"}</strong><small>系统按 P-000001 格式自动分配 · 当前登记{palmSide === "left" ? "左掌" : "右掌"}</small></div><TextField label="显示名（可选）" placeholder="例如：张三" value={displayName} disabled={running || session?.phase === "completed"} onChange={(event) => setDisplayName(event.target.value)} /><div className="field"><span className="field__label">手掌侧别</span><div className="segmented"><button type="button" disabled={running || Boolean(session)} className={cx(palmSide === "left" && "is-active")} onClick={() => setPalmSide("left")}>左掌</button><button type="button" disabled={running || Boolean(session)} className={cx(palmSide === "right" && "is-active")} onClick={() => setPalmSide("right")}>右掌</button></div></div><div className="field"><span className="field__label">注册方式</span><div className="segmented"><button type="button" disabled={running || Boolean(session)} className={cx(mode === "self_service" && "is-active")} onClick={() => setMode("self_service")}>自助自动保存</button><button type="button" disabled={running || Boolean(session)} className={cx(mode === "assisted" && "is-active")} onClick={() => setMode("assisted")}>管理员审阅</button></div></div><SelectField label="手掌检测模型" value={config.detectorId} disabled={running || Boolean(session)} onChange={(event) => setConfigValue("detectorId", event.target.value)} options={bootstrap.detectors.length ? [{ value: "", label: enrollmentDetector ? "请选择可运行检测模型" : "没有已解析检测器", disabled: true }, ...detectorOptions(bootstrap.detectors)] : [{ value: "", label: "服务未返回检测器记录", disabled: true }]} /><SelectField label="掌纹特征模型" value={config.modelId} disabled={running || Boolean(session)} onChange={(event) => changeEnrollmentModel(event.target.value)} options={bootstrap.models.length ? [{ value: "", label: enrollmentModel ? "请选择可运行掌纹模型" : "没有已解析模型", disabled: true }, ...modelOptions(bootstrap.models, bootstrap.releaseProfile)] : [{ value: "", label: "服务未返回模型记录", disabled: true }]} />{enrollmentModelReason || enrollmentDetectorReason ? <Notice tone="warning">{enrollmentModelReason || enrollmentDetectorReason}。开始采集已禁用。</Notice> : null}</div><div className="sample-progress"><div className="sample-progress__header"><span>样本进度</span><strong>{count} / 5</strong></div><div className="progress-track"><span style={{ width: `${count * 20}%` }} /></div><p>只保存最终入选样本；拒绝帧不会落盘。</p></div><div className="sample-gallery">{Array.from({ length: 5 }).map((_, index) => { const sample = session?.samples[index]; return <div className={cx("sample-slot", sample && "is-filled")} key={sample?.id || index}>{sample ? <><img src={sample.roiUrl || sample.previewUrl} alt={`第 ${index + 1} 个掌纹样本`} />{mode === "assisted" && session?.phase === "reviewing" ? <button type="button" className="sample-remove" title="剔除该样本" onClick={() => void discard(sample.id)}><Trash2 aria-hidden="true" /></button> : null}</> : <span>{index + 1}</span>}</div>; })}</div>{mode === "assisted" ? <Button variant="primary" icon={Check} loading={busy} disabled={session?.phase !== "reviewing" || count !== 5} onClick={() => void commit()} className="save-template-button">确认并保存 5 张样本</Button> : null}<Notice tone="info">系统为新人员自动分配编号。默认先登记左掌；保存后点击“继续登记右掌”，同一人员可分别保存左右掌。</Notice></Panel></aside>
    </div>
  </div>;
}

const displayValue = (value: unknown): string => {
  if (value === undefined) return "未声明";
  if (value === null) return "null";
  if (typeof value === "string") return value;
  if (typeof value === "number" || typeof value === "boolean") return String(value);
  try {
    return JSON.stringify(value);
  } catch {
    return String(value);
  }
};

const inventoryAvailability = (item: ModelInventoryItem): string => {
  if (item.runnable) return "runnable";
  if (/offline/i.test(item.executionScope)) return "offline-only";
  if (item.available) return "available";
  return "unavailable";
};

const inventoryTone = (item: ModelInventoryItem) => {
  if (!item.available) return "danger" as const;
  if (item.runnable) return "success" as const;
  if (/offline/i.test(item.executionScope) || item.artifacts.length === 0) return "warning" as const;
  return "neutral" as const;
};

const inventoryBadge = (item: ModelInventoryItem): string => {
  if (item.productionAdmitted && item.runnable) return "生产准入";
  if (item.manualTestPending && item.runnable) return "人工测试";
  if (item.runnable) return "可运行";
  if (!item.artifacts.length) return "无产物 · 仅清单";
  if (/offline/i.test(item.executionScope)) return "仅离线";
  if (!item.available) return "不可用";
  return "仅清单";
};

const inventoryOnly = (item: ModelInventoryItem): boolean =>
  !item.runnable || item.artifacts.length === 0 || /offline|inventory/i.test(item.executionScope);

const isCandidateRuntimeInventory = (item: ModelInventoryItem): boolean =>
  item.category === "candidate_runtime"
  || item.manifestMembership.includes("candidate_runtime_manifest");

const shapeText = (shapes: number[][]): string =>
  shapes.length ? shapes.map((shape) => `[${shape.join(", ")}]`).join(" + ") : "未返回";

function CandidateRunResultView({ result }: { result: CandidateRunResult }) {
  const topK = result.topK || [];
  return <div className="candidate-run-result" data-task={result.taskType}>
    <div className="candidate-run-result__header">
      <div><span className="section-label">人工测试结果</span><strong>{result.displayName || result.candidateId}</strong></div>
      <StatusPill tone={result.outputFinite ? "success" : "danger"}>{result.outputFinite ? "输出有限" : "NaN / Inf"}</StatusPill>
    </div>
    <dl className="candidate-result-grid">
      <div><dt>任务</dt><dd>{result.taskType || "unknown"}</dd></div>
      <div><dt>推理耗时</dt><dd>{formatMs(result.inferenceMs)}</dd></div>
      <div><dt>总耗时</dt><dd>{formatMs(result.totalMs)}</dd></div>
      <div><dt>输入形状</dt><dd>{shapeText(result.inputShapes)}</dd></div>
      <div><dt>输出形状</dt><dd>{shapeText(result.outputShapes)}</dd></div>
      <div><dt>输出类型</dt><dd>{result.outputDtypes.join(" · ") || "未返回"}</dd></div>
      <div><dt>算力档</dt><dd>{result.tier || "未声明"}</dd></div>
      <div><dt>OM 大小</dt><dd>{result.omBytes.toLocaleString()} bytes</dd></div>
      <div><dt>OM SHA-256</dt><dd className="mono-wrap">{result.omSha256 || "未返回"}</dd></div>
    </dl>
    {topK.length ? <section className="candidate-task-result"><h4>分类 Top-K</h4><div className="candidate-result-rows">{topK.map((entry) => <div key={entry.classId}><span>类别 {entry.classId}</span><strong>{entry.logit.toFixed(6)}</strong></div>)}</div></section> : null}
    {result.cosineSimilarity !== undefined ? <section className="candidate-task-result"><h4>双输入相似度</h4><strong className="candidate-result-emphasis">cosine {result.cosineSimilarity.toFixed(6)}</strong></section> : null}
    {result.embeddingDim !== undefined || result.embeddingDims?.length ? <section className="candidate-task-result"><h4>Embedding</h4><span>维度 {result.embeddingDim ?? result.embeddingDims?.join(" / ")}</span>{result.embeddingL2Norm !== undefined ? <span>L2 范数 {result.embeddingL2Norm.toFixed(6)}</span> : null}</section> : null}
    {result.theta?.length ? <section className="candidate-task-result"><h4>Theta</h4><span className="mono-wrap">[{result.theta.map((value) => value.toFixed(6)).join(", ")}]</span></section> : null}
    {Object.keys(result.additionalFields).length ? <section className="candidate-task-result"><h4>其他结构化输出</h4><dl className="candidate-result-grid">{Object.entries(result.additionalFields).map(([key, value]) => <div key={key}><dt>{key}</dt><dd className="mono-wrap">{displayValue(value)}</dd></div>)}</dl></section> : null}
  </div>;
}

function CandidateRuntimeRunner({ item, releaseProfile, announce }: { item: ModelInventoryItem; releaseProfile?: ReleaseProfile; announce: (message: string, tone?: "success" | "warning" | "danger" | "info") => void }) {
  const [image, setImage] = useState<File>();
  const [referenceImage, setReferenceImage] = useState<File>();
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<CandidateRunResult>();
  const [error, setError] = useState<string>();
  const manualProfile = currentProfile(releaseProfile) === "manual_test";
  const referenceRequired = item.inputKind === "rgb_pair";
  const canRun = manualProfile && item.runnable;
  const blockedReason = !manualProfile
    ? "候选运行只在 manual_test 发布通道开放；生产请求会返回 409。"
    : !item.runnable
      ? item.reasons[0] || "该候选产物未通过可运行校验。"
      : undefined;
  const run = async () => {
    if (!canRun) {
      setError(blockedReason || "候选不可运行。");
      return;
    }
    if (!image) {
      setError("请先选择主输入图像。");
      return;
    }
    if (referenceRequired && !referenceImage) {
      setError("该候选使用双输入合同，请选择参考图像。");
      return;
    }
    setBusy(true);
    setError(undefined);
    setResult(undefined);
    try {
      const next = await api.runCandidate(item.id, image, referenceImage);
      setResult(next);
      announce(`${item.displayName} 人工测试完成。`, "success");
    } catch (cause) {
      const message = cause instanceof ApiError ? cause.message : "候选人工测试失败。";
      setError(cause instanceof ApiError && cause.status === 409 ? `409 · ${message}` : message);
      announce(message, "danger");
    } finally {
      setBusy(false);
    }
  };
  return <div className="candidate-runner">
    <div className="candidate-run-files">
      <label className="candidate-file-field"><span>主输入图像</span><input aria-label={`${item.id} 主输入图像`} type="file" accept="image/*" disabled={!canRun || busy} onChange={(event) => setImage(event.currentTarget.files?.[0])} /></label>
      {referenceRequired ? <label className="candidate-file-field"><span>参考图像（双输入必填）</span><input aria-label={`${item.id} 参考图像`} type="file" accept="image/*" disabled={!canRun || busy} onChange={(event) => setReferenceImage(event.currentTarget.files?.[0])} /></label> : null}
      <Button variant="primary" icon={Play} loading={busy} disabled={!canRun || !image || (referenceRequired && !referenceImage)} onClick={() => void run()}>运行人工测试</Button>
    </div>
    {blockedReason ? <Notice tone={manualProfile ? "warning" : "info"}>{blockedReason}</Notice> : null}
    {error ? <Notice tone="danger">{error}</Notice> : null}
    {result ? <CandidateRunResultView result={result} /> : null}
  </div>;
}

function EvaluationPage({ candidateInventory, modelInventory, releaseProfile, manualTestModelIds, announce }: { candidateInventory: CandidateInventoryData; modelInventory: ModelInventoryData; releaseProfile?: ReleaseProfile; manualTestModelIds: string[]; announce: (message: string, tone?: "success" | "warning" | "danger" | "info") => void }) {
  const [taskFilter, setTaskFilter] = useState("all");
  const [modalityFilter, setModalityFilter] = useState("all");
  const [availabilityFilter, setAvailabilityFilter] = useState("all");
  const [categoryFilter, setCategoryFilter] = useState("all");
  const rows = modelInventory.items;
  const filteredRows = rows.filter((item) =>
    (taskFilter === "all" || item.taskType === taskFilter)
    && (modalityFilter === "all" || (item.modality || "未声明") === modalityFilter)
    && (availabilityFilter === "all" || inventoryAvailability(item) === availabilityFilter)
    && (categoryFilter === "all" || item.category === categoryFilter),
  );
  const countValues = (values: string[]) => Object.entries(values.reduce<Record<string, number>>((result, value) => {
    result[value || "未声明"] = (result[value || "未声明"] || 0) + 1;
    return result;
  }, {})).sort(([first], [second]) => first.localeCompare(second));
  const categoryCounts = Object.entries(modelInventory.counts?.categories || Object.fromEntries(countValues(rows.map((item) => item.category)))).sort(([first], [second]) => first.localeCompare(second));
  const statusCounts = countValues(rows.map(inventoryAvailability));
  const manifestCounts = Object.entries(modelInventory.counts?.manifestMembership || Object.fromEntries(countValues(rows.flatMap((item) => item.manifestMembership.length ? item.manifestMembership : ["未声明"])))).sort(([first], [second]) => first.localeCompare(second));
  const taskOptions = Array.from(new Set(rows.map((item) => item.taskType))).sort();
  const modalityOptions = Array.from(new Set(rows.map((item) => item.modality || "未声明"))).sort();
  const categoryOptions = Array.from(new Set(rows.map((item) => item.category))).sort();
  const availabilityOptions = Array.from(new Set(rows.map(inventoryAvailability))).sort();
  const profile = modelInventory.releaseProfile || releaseProfile;
  const archivedIds = Array.from(new Set([...candidateInventory.archivedCandidateIds, ...modelInventory.archivedCandidateIds]));
  const archivedCount = Math.max(candidateInventory.archivedCount, modelInventory.archivedCount, archivedIds.length);
  const manualTestIds = Array.from(new Set([
    ...manualTestModelIds,
    ...modelInventory.manualTestModelIds,
    ...candidateInventory.manualTestModelIds,
    ...candidateInventory.items.filter((item) => item.manualTestPending).map((item) => item.id),
  ]));
  return <div className="page page--evaluation">
    <PageHeader eyebrow="03 / 模型测试" title="模型测试矩阵" description="完整列出服务返回的每一个模型、检测器、候选运行时和无产物审计项；不可用项保留原因并禁用运行。" />
    <div className="inventory-meta-strip" aria-label="模型清单元数据">
      <span><strong>{currentProfile(profile)}</strong><small>发布通道</small></span>
      <span><strong>{rows.length}</strong><small>清单总行数</small></span>
      <span><strong>{rows.filter((item) => item.runnable).length}</strong><small>可运行</small></span>
      <span><strong>{archivedCount}</strong><small>归档候选</small></span>
      <span><strong>{manualTestIds.length}</strong><small>人工测试 ID</small></span>
    </div>
    <Notice tone="info">{currentProfile(profile) === "manual_test" ? "manual_test 通道显示全部记录；只有 runnable 的候选运行时可以上传测试。" : "生产通道显示全部记录，但候选人工运行按钮保持禁用；若直接请求服务，生产边界返回 409。"}</Notice>
    {archivedIds.length ? <div className="inventory-archive"><strong>归档候选 ID</strong><span>{archivedIds.join(" · ")}</span></div> : null}
    <Panel title="完整模型清单" eyebrow="MODEL INVENTORY" action={<StatusPill tone={rows.length ? "info" : "warning"}>{rows.length} 条</StatusPill>} className="model-inventory-panel">
      <div className="model-inventory-summary">
        <div><span className="section-label">按分类</span><div className="inventory-count-list">{categoryCounts.map(([value, count]) => <span key={value}>{value} <strong>{count}</strong></span>)}</div></div>
        <div><span className="section-label">按状态</span><div className="inventory-count-list">{statusCounts.map(([value, count]) => <span key={value}>{value} <strong>{count}</strong></span>)}</div></div>
        <div><span className="section-label">按清单归属</span><div className="inventory-count-list">{manifestCounts.map(([value, count]) => <span key={value}>{value} <strong>{count}</strong></span>)}</div></div>
      </div>
      <div className="model-inventory-filters">
        <SelectField label="任务类型" value={taskFilter} onChange={(event) => setTaskFilter(event.target.value)} options={[{ value: "all", label: "全部任务" }, ...taskOptions.map((value) => ({ value, label: value }))]} />
        <SelectField label="模态" value={modalityFilter} onChange={(event) => setModalityFilter(event.target.value)} options={[{ value: "all", label: "全部模态" }, ...modalityOptions.map((value) => ({ value, label: value }))]} />
        <SelectField label="可用性" value={availabilityFilter} onChange={(event) => setAvailabilityFilter(event.target.value)} options={[{ value: "all", label: "全部可用性" }, ...availabilityOptions.map((value) => ({ value, label: value }))]} />
        <SelectField label="模型分类" value={categoryFilter} onChange={(event) => setCategoryFilter(event.target.value)} options={[{ value: "all", label: "全部分类" }, ...categoryOptions.map((value) => ({ value, label: value }))]} />
        <div className="inventory-filter-count"><ListFilter aria-hidden="true" /><span>显示 {filteredRows.length} / {rows.length}</span></div>
      </div>
      <div className="model-inventory-list" role="list">
        {filteredRows.map((item) => <article className={cx("model-inventory-row", inventoryOnly(item) && "is-inventory-only", !item.available && "is-unavailable")} key={item.id} role="listitem">
          <div className="model-inventory-row__header">
            <div><strong>{item.displayName}</strong><span>{item.id} · {item.category} · {item.executionScope}</span></div>
            <div className="model-inventory-badges"><StatusPill tone={inventoryTone(item)}>{inventoryBadge(item)}</StatusPill>{inventoryOnly(item) ? <StatusPill tone="neutral">仅清单</StatusPill> : null}{item.productionAdmitted ? <StatusPill tone="success">生产已准入</StatusPill> : <StatusPill tone="warning">非生产</StatusPill>}</div>
          </div>
          <div className="model-inventory-facts">
            <span><small>任务</small><strong>{item.taskType}</strong></span>
            <span><small>模态</small><strong>{item.modality || "未声明"}</strong></span>
            <span><small>后端 / 精度</small><strong>{item.backend || "未声明"} / {item.precision || "未声明"}</strong></span>
            <span><small>可用 / 可运行</small><strong>{item.available ? "是" : "否"} / {item.runnable ? "是" : "否"}</strong></span>
            <span><small>清单归属</small><strong>{item.manifestMembership.join(" · ")}</strong></span>
            <span><small>人工测试</small><strong>{item.manualTestPending ? "待人工测试" : "否"}</strong></span>
          </div>
          <div className="model-inventory-contracts">
            <span><small>输入类型</small>{item.inputKind || "未声明"}</span>
            <span><small>输入契约</small>{item.inputContract || "未声明"}</span>
            <span><small>输出类型</small>{item.outputKind || "未声明"}</span>
            <span><small>来源</small>{item.source || "未声明"}</span>
            <span><small>revision</small>{item.revision || "未声明"}</span>
            <span><small>许可证</small>{item.license || "未声明"}</span>
          </div>
          <div className="model-inventory-reasons"><strong>原因</strong>{item.reasons.length ? <ul>{item.reasons.map((reason, index) => <li key={`${reason}-${index}`}>{reason}</li>)}</ul> : <span>无阻断原因</span>}</div>
          <div className="model-inventory-artifacts"><strong>产物（{item.artifacts.length}）</strong>{item.artifacts.length ? <div className="artifact-list">{item.artifacts.map((artifact, index) => <div className="artifact-item" key={`${artifact.label}-${index}`}><b>{artifact.label}</b><dl>{Object.entries(artifact.fields).map(([key, value]) => <div key={key}><dt>{key}</dt><dd className="mono-wrap">{displayValue(value)}</dd></div>)}</dl></div>)}</div> : <span>没有可执行产物；此项只作为清单记录。</span>}</div>
          {Object.keys(item.conversion).length ? <div className="model-inventory-reasons"><strong>转换证据</strong><dl className="artifact-list"><div className="artifact-item"><dl>{Object.entries(item.conversion).map(([key, value]) => <div key={key}><dt>{key}</dt><dd className="mono-wrap">{displayValue(value)}</dd></div>)}</dl></div></dl></div> : null}
          {isCandidateRuntimeInventory(item) ? <CandidateRuntimeRunner item={item} releaseProfile={profile} announce={announce} /> : null}
        </article>)}
      </div>
      {!rows.length ? <div className="empty-state candidate-empty"><Boxes /><strong>模型清单为空</strong><p>服务未返回任何模型记录；界面不会用本地数据补齐。</p></div> : filteredRows.length === 0 ? <div className="empty-state candidate-empty"><ListFilter /><strong>没有符合筛选条件的模型</strong><p>清除筛选可恢复显示全部 {rows.length} 条记录。</p></div> : null}
    </Panel>
  </div>;
}

function SystemPage({ onRefresh, loading, announce }: { onRefresh: () => Promise<void>; loading: boolean; announce: (message: string, tone?: "success" | "warning" | "danger" | "info") => void }) {
  const [status, setStatus] = useState<SystemStatus>();
  const load = useCallback(async () => { try { setStatus(await api.systemStatus()); } catch (error) { announce(error instanceof ApiError ? error.message : "系统状态读取失败。", "danger"); } }, [announce]);
  useEffect(() => { void load(); }, [load]);
  const summary = status?.summary || {};
  return <div className="page page--system"><PageHeader eyebrow="04 / 状态" title="系统状态" description="设备、运行时、模型资产和摄像头的统一健康摘要。" action={<Button variant="secondary" icon={RefreshCw} loading={loading} onClick={() => { void onRefresh(); void load(); }}>刷新检查</Button>} /><div className="health-hero"><div className="health-hero__icon"><ShieldCheck /></div><div><span className="section-label">设备摘要</span><h3>{String(summary.status || summary.health || "等待检查")}</h3><p>{String(summary.message || summary.detail || "查看下方资产状态，确认识别链路可用。")}</p></div><StatusPill tone={toneForStatus(String(summary.status || "neutral"))}>{String(summary.status || "unknown")}</StatusPill></div><div className="system-summary-grid"><MetricTile label="CANN" value={String(summary.cann ?? summary.cann_version ?? "--")} tone={toneForStatus(String(summary.cann_status || "neutral"))} /><MetricTile label="NPU" value={String(summary.npu ?? summary.npu_health ?? "--")} tone={toneForStatus(String(summary.npu_status || summary.npu_health || "neutral"))} /><MetricTile label="摄像头" value={String(summary.camera ?? summary.camera_count ?? "--")} tone={toneForStatus(String(summary.camera_status || "neutral"))} /><MetricTile label="模板" value={String(summary.templates ?? summary.template_count ?? "--")} /></div><div className="system-columns"><AssetList title="模型资产" icon={Fingerprint} items={status?.models || []} /><AssetList title="数据集" icon={Database} items={status?.datasets || []} /><AssetList title="摄像头" icon={Camera} items={status?.cameras || []} /></div></div>;
}

function AssetList({ title, icon: Icon, items }: { title: string; icon: typeof Fingerprint; items: SystemItem[] }) {
  return <Panel title={title} eyebrow="ASSET" action={<span className="panel-count">{items.length}</span>} className="asset-panel"><div className="asset-list">{items.length ? items.map((item, index) => <div className="asset-row" key={item.id || `${item.title}-${index}`}><div className="asset-row__icon"><Icon aria-hidden="true" /></div><div className="asset-row__copy"><strong>{item.title}</strong><span>{item.description || "无附加说明"}</span>{item.fields && Object.keys(item.fields).length ? <small>{Object.entries(item.fields).slice(0, 2).map(([key, value]) => `${key}: ${String(value)}`).join(" · ")}</small> : null}</div><StatusPill tone={toneForStatus(item.status)} icon={false}>{item.status || "未知"}</StatusPill></div>) : <div className="asset-empty">暂无资产记录</div>}</div></Panel>;
}

function TemplateDrawer({ announce, config }: { announce: (message: string, tone?: "success" | "warning" | "danger" | "info") => void; config: RecognitionConfig }) {
  const [templates, setTemplates] = useState<TemplateItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [pendingDelete, setPendingDelete] = useState<TemplateItem | null>(null);
  const [deletingId, setDeletingId] = useState<string>();
  const generation = useRef(0);
  const loadController = useRef<AbortController>();
  const deleteController = useRef<AbortController>();
  const load = useCallback(async () => {
    const requestGeneration = ++generation.current;
    loadController.current?.abort();
    const controller = new AbortController();
    loadController.current = controller;
    setPendingDelete(null);
    setDeletingId(undefined);
    setLoading(true);
    try {
      const next = await api.templates(config, controller.signal);
      if (requestGeneration === generation.current) setTemplates(next);
    } catch (error) {
      if (requestGeneration === generation.current && !isAbortError(error)) {
        announce(error instanceof ApiError ? error.message : "模板读取失败。", "danger");
      }
    } finally {
      if (requestGeneration === generation.current) setLoading(false);
    }
  }, [announce, config]);
  useEffect(() => {
    void load();
    return () => {
      loadController.current?.abort();
      deleteController.current?.abort();
    };
  }, [load]);
  const remove = async () => {
    const item = pendingDelete;
    if (!item || deletingId) return;
    const mutationGeneration = ++generation.current;
    loadController.current?.abort();
    const controller = new AbortController();
    deleteController.current = controller;
    setLoading(false);
    setDeletingId(item.id);
    try {
      await api.deleteTemplate(item.id, config, controller.signal);
      if (mutationGeneration !== generation.current) return;
      setTemplates((current) => current.filter((candidate) => candidate.id !== item.id));
      setPendingDelete(null);
      announce("模板及关联采集图像已删除。", "success");
    } catch (error) {
      if (mutationGeneration === generation.current && !isAbortError(error)) {
        announce(error instanceof ApiError ? error.message : "模板删除失败。", "danger");
      }
    } finally {
      if (mutationGeneration === generation.current) setDeletingId(undefined);
    }
  };
  const groups = Object.values(templates.reduce<Record<string, TemplateItem[]>>((result, item) => {
    const key = item.personId || item.userName;
    (result[key] ||= []).push(item);
    return result;
  }, {}));
  return <div className="drawer-section">
    <div className="drawer-toolbar"><span>{templates.length} 个独立掌纹</span><Button variant="quiet" icon={RefreshCw} loading={loading} disabled={Boolean(deletingId) || loading} onClick={() => void load()}>刷新</Button></div>
    {pendingDelete ? <div className="template-delete-confirm" role="alertdialog" aria-label="确认删除模板">
      <div><strong>{`删除 ${pendingDelete.personId || pendingDelete.userName} 的${pendingDelete.palmSide === "left" ? "左掌" : pendingDelete.palmSide === "right" ? "右掌" : "掌心"}模板？`}</strong><span>关联采集图像也会被删除，此操作不可撤销。</span></div>
      <div className="template-delete-confirm__actions">
        <Button variant="secondary" onClick={() => setPendingDelete(null)} disabled={Boolean(deletingId)}>取消</Button>
        <Button variant="danger" icon={Trash2} loading={Boolean(deletingId)} onClick={() => void remove()}>确认删除</Button>
      </div>
    </div> : null}
    <div className="template-list">{groups.length ? groups.map((group) => <section className="template-person-group" key={group[0].personId || group[0].userName}><h3>{group[0].personId || group[0].userName}<small>{group[0].displayName && group[0].displayName !== group[0].personId ? group[0].displayName : ""}</small></h3>{group.map((item) => <div className="template-row" key={item.id}><div className="template-avatar"><Fingerprint /></div><div><strong>{item.palmSide === "left" ? "左掌模板" : item.palmSide === "right" ? "右掌模板" : "掌心模板"}</strong><span>{item.samples || 0} 个样本 · {item.palmId || item.id}</span><small>{item.modelId || "模型未标注"} · {formatDate(item.updatedAt)}</small></div><button type="button" className="danger-icon-button" aria-label={`删除 ${item.userName}`} title="删除模板" disabled={loading || Boolean(deletingId)} onClick={() => setPendingDelete(item)}><Trash2 aria-hidden="true" /></button></div>)}</section>) : <div className="empty-state empty-state--small"><HardDrive /><strong>暂无模板</strong><p>完成注册后，模板会显示在这里。</p></div>}</div>
  </div>;
}

function SystemDrawer({ announce }: { announce: (message: string, tone?: "success" | "warning" | "danger" | "info") => void }) {
  const [status, setStatus] = useState<SystemStatus>();
  const [loading, setLoading] = useState(false);
  const load = async () => { setLoading(true); try { setStatus(await api.systemStatus()); } catch (error) { announce(error instanceof ApiError ? error.message : "系统状态读取失败。", "danger"); } finally { setLoading(false); } };
  useEffect(() => { void load(); }, []);
  return <div className="drawer-section"><div className="drawer-toolbar"><span>资产详情</span><Button variant="quiet" icon={RefreshCw} loading={loading} onClick={() => void load()}>刷新</Button></div><div className="drawer-asset-groups">{([ ["模型", status?.models || []], ["数据集", status?.datasets || []], ["摄像头", status?.cameras || []] ] as Array<[string, SystemItem[]]>).map(([title, items]) => <div className="drawer-asset-group" key={title}><h3>{title}</h3>{items.length ? items.map((item, index) => <div className="drawer-detail-row" key={item.id || `${item.title}-${index}`}><strong>{item.title}</strong><StatusPill tone={toneForStatus(item.status)} icon={false}>{item.status || "未知"}</StatusPill><span>{item.description || "--"}</span></div>) : <p className="muted">暂无记录</p>}</div>)}</div></div>;
}

export default App;
