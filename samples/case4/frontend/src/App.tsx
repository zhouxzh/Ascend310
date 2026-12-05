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
  FileDown,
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
  Save,
  ScanLine,
  Settings2,
  ShieldCheck,
  Trash2,
  Upload,
  UserPlus,
  Wifi,
  X,
} from "lucide-react";
import { api, ApiError } from "./lib/api";
import type {
  BootstrapData,
  CandidateInventoryData,
  CandidateRunResult,
  CameraDevice,
  ComparisonRow,
  ComparisonTask,
  DatasetOption,
  DetectorOption,
  EnrollmentSession,
  HealthStatus,
  LiveCameraAnalysisResult,
  ManualPalmSampleResult,
  ModelInventoryData,
  ModelInventoryItem,
  ModelOption,
  PageKey,
  RecognitionConfig,
  RecognitionHand,
  RecognitionResult,
  SystemItem,
  SystemStatus,
  TemplateItem,
} from "./lib/types";
import {
  hasIdentityThresholdMetadata,
  isAcceptedIdentity,
  isFailClosedIdentity,
} from "./lib/types";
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
  defaults: { modelId: "", detectorId: "", palmGateId: "", backend: "npu", precision: "mixed_fp16", threshold: 0.75, thresholdSource: "teaching_default_uncalibrated", thresholdCalibrated: false, usePalmGate: true, palmGateThreshold: 0.5, palmGateThresholdSource: "teaching_default_uncalibrated", cameraResolution: "1280x720" },
};

const EMPTY_CANDIDATE_INVENTORY: CandidateInventoryData = {
  items: [],
  activeCandidateIds: [],
  archivedCandidateIds: [],
  archivedCount: 0,
};

const EMPTY_MODEL_INVENTORY: ModelInventoryData = {
  items: [],
  archivedCandidateIds: [],
  archivedCount: 0,
};

const modelDisabledReason = (model: ModelOption, inventory: ModelInventoryData): string | undefined => {
  if (model.usableForRecognition !== true) {
    return model.runtimeReason || model.eligibilityReason || "任务适配未声明可运行";
  }
  if (model.taskType && model.taskType !== "embedding") return "任务适配不匹配";
  if (model.modality && !["palmprint", "palm"].includes(model.modality.toLowerCase())) {
    return "输入模态不匹配";
  }
  if (!model.availableBackends.includes("npu")) return "未声明可用的 NPU 运行时";
  if (!model.precisionOptions.includes("mixed_fp16")) return "未声明 mixed_fp16 资产";
  if (model.conversionOnly) return model.eligibilityReason || "资产仅用于转换验证";
  const inventoryItem = inventory.items.find((item) => item.id === model.id);
  if (!inventoryItem) return "后端未返回模型可运行状态";
  if (inventoryItem.taskType !== "embedding") return "模型任务与掌纹识别不匹配";
  if (inventoryItem.modality && !["palmprint", "palm"].includes(inventoryItem.modality.toLowerCase())) {
    return "模型模态与掌纹输入不匹配";
  }
  if (!inventoryItem.runnable) return inventoryItem.reasons[0] || "模型产物未通过可运行校验";
  if (!inventoryItem.fileReady) return "未找到通过校验的可执行文件";
  return undefined;
};

const isModelSelectable = (model: ModelOption | undefined, inventory: ModelInventoryData): model is ModelOption =>
  Boolean(model && !modelDisabledReason(model, inventory));

const detectorDisabledReason = (detector: DetectorOption): string | undefined =>
  detector.available && detector.runnable === true && detector.fileReady
    ? undefined
    : detector.reason || detector.notice || `检测器状态：${detector.catalogStatus || detector.status || "不可用"}`;

const isDetectorSelectable = (detector: DetectorOption | undefined): detector is DetectorOption =>
  Boolean(detector && !detectorDisabledReason(detector));

const modelOptions = (models: ModelOption[], inventory: ModelInventoryData) => models.map((model) => {
  const reason = modelDisabledReason(model, inventory);
  return { value: model.id, label: reason ? `${model.displayName} · ${reason}` : model.displayName, disabled: Boolean(reason) };
});

const detectorOptions = (detectors: DetectorOption[]) => detectors.map((detector) => {
  const reason = detectorDisabledReason(detector);
  return { value: detector.id, label: reason ? `${detector.displayName} · ${reason}` : detector.displayName, disabled: Boolean(reason) };
});

const NAV_ITEMS: Array<{ key: PageKey; label: string; icon: typeof Activity; hint: string }> = [
  { key: "live", label: "实时识别", icon: ScanLine, hint: "上传或拍摄并匹配模板" },
  { key: "enrollment", label: "掌纹注册", icon: UserPlus, hint: "采集多张样本建立模板" },
  { key: "evaluation", label: "模型测试", icon: BarChart3, hint: "查看全部模型、资产状态并运行可执行候选" },
  { key: "system", label: "系统状态", icon: Activity, hint: "查看设备和资产健康度" },
];

const formatMs = (value?: number) => (value === undefined ? "--" : `${value.toFixed(1)} ms`);
const formatQuality = (value: unknown, digits = 1) =>
  typeof value === "number" ? value.toFixed(digits) : "--";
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
// Each displayed live frame is the completed result of one atomic board analysis.
// Start the next transaction immediately after the prior one settles; no requests overlap.
const LIVE_ANALYSIS_DELAY_MS = 0;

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
  const [drawer, setDrawer] = useState<"templates" | "system" | null>(null);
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
    usePalmGate: true,
    palmGateThreshold: EMPTY_BOOTSTRAP.defaults.palmGateThreshold || 0.5,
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
    const nextModelInventory = modelInventoryResult.status === "fulfilled"
      ? modelInventoryResult.value
      : EMPTY_MODEL_INVENTORY;
    if (bootstrapResult.status === "fulfilled") {
      const value = bootstrapResult.value;
      setBootstrap(value);
      setConfig((current) => {
        const models = value.models.filter((model) => isModelSelectable(model, nextModelInventory));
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
          threshold: value.defaults.threshold ?? current.threshold,
          usePalmGate: value.defaults.usePalmGate ?? current.usePalmGate,
          palmGateThreshold: value.defaults.palmGateThreshold ?? current.palmGateThreshold,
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
    setModelInventory(nextModelInventory);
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

  const selectableModels = bootstrap.models.filter((model) => isModelSelectable(model, modelInventory));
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
          {page === "live" ? <LivePage bootstrap={bootstrap} cameras={cameras} modelInventory={modelInventory} modelListReady={modelListReady} cameraListReady={cameraListReady} config={config} activeModel={activeModel} activeDetector={activeDetector} setConfigValue={setConfigValue} announce={announce} /> : null}
          {page === "enrollment" ? <EnrollmentPage bootstrap={bootstrap} cameras={cameras} modelInventory={modelInventory} config={config} setConfigValue={setConfigValue} announce={announce} openTemplates={() => setDrawer("templates")} /> : null}
          {page === "evaluation" ? <EvaluationPage candidateInventory={candidateInventory} modelInventory={modelInventory} datasets={bootstrap.datasets} announce={announce} /> : null}
          {page === "system" ? <SystemPage onRefresh={refresh} loading={loading} announce={announce} /> : null}
        </main>
      </div>
      <Drawer open={drawer === "templates"} title="掌纹模板管理" description="按人员编号汇总手掌模板；删除会同时移除关联采集图像。" onClose={() => setDrawer(null)} width="wide"><TemplateDrawer announce={announce} config={config} /></Drawer>
      <Drawer open={drawer === "system"} title="系统与资产" description="查看完整模型、数据集和摄像头清单。" onClose={() => setDrawer(null)} width="wide"><SystemDrawer announce={announce} /></Drawer>
      {toast ? <div className="toast-region" role="status"><Notice tone={toast.tone}>{toast.message}</Notice></div> : null}
    </div>
  );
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
  if (hand?.outcome === "roi_rejected") {
    const label = hand.status.includes("清晰度不足")
      ? "ROI清晰度不足"
      : hand.status.includes("亮度不合适")
        ? "ROI亮度不合格"
        : hand.status.includes("过曝或欠曝")
          ? "ROI曝光不合格"
          : hand.status.includes("检测框过小")
            ? "手掌框过小"
            : "ROI不合格";
    return { label, detail: hand.status, tone: "warning" };
  }
  if (hand?.outcome === "not_palm") {
    const palmProbability = hand.palmGate?.palmProbability;
    return {
      label: "手背/非掌心",
      detail: palmProbability === undefined
        ? "已阻止身份检索"
        : `掌心概率 ${palmProbability.toFixed(3)} · 已阻止身份检索`,
      tone: "warning",
    };
  }
  if (hand?.outcome === "palm_uncertain") {
    return { label: "掌心/手背未确认", detail: hand.status, tone: "warning" };
  }
  if (isFailClosedIdentity(hand)) {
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
  if (isAcceptedIdentity(hand)) {
    return { label: "身份证据不完整", detail: "身份阈值、来源或校准状态缺失，已按 fail-closed 处理", tone: "warning" };
  }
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
  config.usePalmGate,
].join("|");

interface RecognitionBinding {
  result: RecognitionResult;
  source: "upload";
  configKey: string;
  device: string;
  resolution: string;
  fileUrl?: string;
}

interface ActiveRecognition {
  generation: number;
  source: "upload";
  controller: AbortController;
}

interface LiveIdentityConfirmation {
  identityKey: string;
  frameId: string;
  receivedAt: number;
  hand: RecognitionHand;
}

function LivePage({ bootstrap, cameras, modelInventory, modelListReady, cameraListReady, config, activeModel, activeDetector, setConfigValue, announce }: { bootstrap: BootstrapData; cameras: CameraDevice[]; modelInventory: ModelInventoryData; modelListReady: boolean; cameraListReady: boolean; config: RecognitionConfig; activeModel?: ModelOption; activeDetector?: DetectorOption; setConfigValue: <K extends keyof RecognitionConfig>(key: K, value: RecognitionConfig[K]) => void; announce: (message: string, tone?: "success" | "warning" | "danger" | "info") => void }) {
  const activePalmGate = modelInventory.items.find((item) => item.id === config.palmGateId);
  const [file, setFile] = useState<File>();
  const [fileUrl, setFileUrl] = useState<string>();
  const [boundResult, setBoundResult] = useState<RecognitionBinding>();
  const [busy, setBusy] = useState(false);
  const [captureSource, setCaptureSource] = useState<"camera" | "upload">("camera");
  const [cameraRetryToken, setCameraRetryToken] = useState(0);
  const [detectionRetryToken, setDetectionRetryToken] = useState(0);
  const [cameraDevice, setCameraDevice] = useState(cameras[0]?.device || "");
  const [resolution, setResolution] = useState("");
  const [captureResolution, setCaptureResolution] = useState<string>();
  const inputRef = useRef<HTMLInputElement>(null);
  const [liveAnalysis, setLiveAnalysis] = useState<LiveCameraAnalysisResult>();
  const [confirmedLiveIdentity, setConfirmedLiveIdentity] = useState<LiveIdentityConfirmation>();
  const [confirmedLiveHistory, setConfirmedLiveHistory] = useState<LiveIdentityConfirmation[]>([]);
  const lastConfirmedIdentityKey = useRef<string>();
  const [liveFrameSequence, setLiveFrameSequence] = useState(0);
  const [analysisUpdatedAt, setAnalysisUpdatedAt] = useState<number>();
  const [analysisBusy, setAnalysisBusy] = useState(false);
  const [savingSampleLabel, setSavingSampleLabel] = useState<"palm" | "back">();
  const [savedSample, setSavedSample] = useState<ManualPalmSampleResult>();
  const [detectionError, setDetectionError] = useState<string>();
  const [recognitionError, setRecognitionError] = useState<string>();
  const activeRecognition = useRef<ActiveRecognition>();
  const recognitionGeneration = useRef(0);
  const fileRef = useRef<File>();
  const configRef = useRef(config);
  const cameraActive = captureSource === "camera" && Boolean(cameraDevice);
  configRef.current = config;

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
    if (!cameras.length || !cameraDevice) return;
    const selected = cameras.find((each) => each.device === cameraDevice) || cameras[0];
    if (!selected.resolutions.includes(resolution)) setResolution(preferredLiveResolution(selected));
  }, [cameraDevice, cameras, resolution]);
  useEffect(() => {
    if (captureSource !== "camera" || !cameraListReady) return;
    if (!cameras.length || !cameras.some((each) => each.device === cameraDevice)) {
      const nextDevice = cameras[0]?.device || "";
      setCameraDevice(nextDevice);
      if (nextDevice) {
        setResolution(preferredLiveResolution(cameras[0]));
        announce("摄像头节点已变化，已切换到可用摄像头。", "warning");
      } else {
        setCaptureSource("upload");
        setCaptureResolution(undefined);
        announce("未检测到摄像头，已切换到上传图像。", "warning");
      }
    }
  }, [announce, cameraDevice, cameraListReady, cameras, captureSource]);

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
    setLiveAnalysis(undefined);
    setConfirmedLiveIdentity(undefined);
    setConfirmedLiveHistory([]);
    lastConfirmedIdentityKey.current = undefined;
    setAnalysisUpdatedAt(undefined);
    setAnalysisBusy(false);
    setDetectionError(undefined);
    setRecognitionError(undefined);
    setCaptureResolution(undefined);
  }, [cameraActive, clearRecognition, configKey, sessionKey]);

  const liveAnalysisEnabled = cameraActive
    && Boolean(cameraDevice)
    && Boolean(camera.session)
    && camera.ready
    && Boolean(activeModel)
    && Boolean(activeDetector);
  useEffect(() => {
    if (!liveAnalysisEnabled || !camera.session) return undefined;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let controller: AbortController | undefined;
    const expectedSession = camera.session;
    const requestConfig = { ...config };
    const requestConfigKey = recognitionConfigKey(requestConfig);
    const poll = async () => {
      controller = new AbortController();
      setAnalysisBusy(true);
      try {
        const next = await api.analyzeLiveCamera(
          expectedSession.device,
          expectedSession.resolution,
          requestConfig,
          expectedSession.token,
          controller.signal,
        );
        if (
          !stopped
          && sameCameraSession(cameraRef.current, expectedSession)
          && recognitionConfigKey(configRef.current) === requestConfigKey
        ) {
          const receivedAt = Date.now();
          setLiveAnalysis(next);
          const acceptedHand = next.hands.find((hand) => isFailClosedIdentity(hand));
          if (acceptedHand) {
            const identityKey = acceptedHand.palmId
              || acceptedHand.personId
              || acceptedHand.displayName
              || acceptedHand.userName
              || next.frameId;
            if (lastConfirmedIdentityKey.current !== identityKey) {
              const confirmation = {
                identityKey,
                frameId: next.frameId,
                receivedAt,
                hand: acceptedHand,
              };
              lastConfirmedIdentityKey.current = identityKey;
              setConfirmedLiveIdentity(confirmation);
              setConfirmedLiveHistory((records) => [
                confirmation,
                ...records.filter((record) => record.identityKey !== identityKey),
              ].slice(0, 5));
            }
          }
          setLiveFrameSequence((value) => value + 1);
          setAnalysisUpdatedAt(receivedAt);
          setCaptureResolution(next.captureResolution);
          setDetectionError(undefined);
        }
      } catch (error) {
        if (!stopped && !isAbortError(error)) {
          const detail = error instanceof ApiError ? error.message : "实时分析失败";
          setDetectionError(detail.startsWith("实时分析失败") ? detail : `实时分析失败：${detail}`);
          // A queue overrun means a source frame could no longer be analysed.
          // Stop rather than automatically opening a fresh stream and hiding it.
          stopped = true;
        }
      } finally {
        if (!stopped) {
          setAnalysisBusy(false);
          timer = window.setTimeout(poll, LIVE_ANALYSIS_DELAY_MS);
        } else {
          setAnalysisBusy(false);
        }
      }
    };
    void poll();
    return () => {
      stopped = true;
      controller?.abort();
      if (timer !== undefined) window.clearTimeout(timer);
      setAnalysisBusy(false);
    };
  }, [activeDetector, activeModel, camera.ready, camera.session, cameraDevice, configKey, detectionRetryToken, liveAnalysisEnabled]);

  useEffect(() => () => { if (fileUrl) URL.revokeObjectURL(fileUrl); }, [fileUrl]);
  const chooseFile = (next?: File) => {
    if (!next) return;
    setCaptureSource("upload");
    clearRecognition();
    setRecognitionError(undefined);
    if (fileUrl) URL.revokeObjectURL(fileUrl);
    fileRef.current = next;
    setFile(next);
    setFileUrl(URL.createObjectURL(next));
  };

  const runUpload = async () => {
    if (!activeModel || !config.modelId) { announce("当前没有任务适配且资产可运行的 NPU 模型。", "danger"); return; }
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

  const saveManualSample = async (label: "palm" | "back") => {
    if (!camera.session || !camera.ready || savingSampleLabel) {
      announce("摄像头尚未就绪，无法保存测试样本。", "warning");
      return;
    }
    setSavingSampleLabel(label);
    try {
      const saved = await api.saveManualPalmSample(
        camera.session.device,
        camera.session.resolution,
        label,
        camera.session.token,
      );
      setSavedSample(saved);
      announce(
        `已保存${saved.meaning}样本：${saved.relativePath}`,
        "success",
      );
    } catch (error) {
      announce(error instanceof ApiError ? error.message : "保存测试样本失败。", "danger");
    } finally {
      setSavingSampleLabel(undefined);
    }
  };

  const uploadResultIsCurrent = Boolean(
    boundResult
    && boundResult.configKey === configKey
    && boundResult.fileUrl === fileUrl,
  );
  const result = cameraActive
    ? liveAnalysis
    : uploadResultIsCurrent
      ? boundResult?.result
      : undefined;
  const liveHandPresent = Boolean(cameraActive && liveAnalysis?.hands.length);
  const preview = result?.previewUrl || fileUrl;
  const boxPresentation = recognitionBoxPresentation(
    result,
    cameraActive ? analysisBusy : busy,
    cameraActive ? liveHandPresent : Boolean(result?.hands.length),
    cameraActive ? cameraError : undefined,
  );
  const neutralBox = { label: "手掌", tone: "default" as const };
  // PicoDet only locates a hand-shaped region. Draw a live box only after the
  // palm gate has confirmed that the same analysed frame is a palm.
  const showLivePalmBoxes = liveAnalysis?.hands.every((hand) => hand.palmGate?.passed === true) === true;
  const annotatedCameraBoxes = showLivePalmBoxes
    ? (liveAnalysis?.hands || []).map((box, index) => ({
      ...box,
      ...(index === 0 ? boxPresentation : neutralBox),
    }))
    : [];
  const annotatedResultBoxes = (result?.hands || []).map((box, index) => ({
    ...box,
    ...(index === 0 ? boxPresentation : neutralBox),
  }));
  const selectedCamera = cameras.find((each) => each.device === cameraDevice);
  const clearUpload = () => {
    if (fileUrl) URL.revokeObjectURL(fileUrl);
    fileRef.current = undefined;
    setFile(undefined);
    setFileUrl(undefined);
  };
  const selectCamera = (device: string) => {
    const nextCamera = cameras.find((each) => each.device === device);
    setCaptureSource("camera");
    setCameraDevice(device);
    setResolution(preferredLiveResolution(nextCamera));
  };
  const selectCaptureInput = (value: string) => {
    if (value === "__upload__") {
      clearRecognition();
      clearUpload();
      setCaptureSource("upload");
      setDetectionError(undefined);
      setRecognitionError(undefined);
      setCaptureResolution(undefined);
      inputRef.current?.click();
      return;
    }
    selectCamera(value);
  };
  const captureInputValue = captureSource === "upload" ? "__upload__" : cameraDevice;
  const liveModelChoices = modelOptions(bootstrap.models, modelInventory);
  const liveDetectorChoices = detectorOptions(bootstrap.detectors);
  const liveClassifierChoices = modelInventory.items
    .filter((item) => item.id.startsWith("palm_reject_"))
    .map((item) => {
      const runnable = item.runnable && item.fileReady;
      return {
        value: item.id,
        label: runnable
          ? item.displayName
          : `${item.displayName}（不可运行：${item.reasons[0] || item.status}）`,
        disabled: !runnable,
      };
    });
  const changeLiveModel = (modelId: string) => {
    const next = bootstrap.models.find((item) => item.id === modelId);
    setConfigValue("modelId", modelId);
    setConfigValue("backend", "npu");
    setConfigValue("precision", "mixed_fp16");
    if (next?.threshold !== undefined) setConfigValue("threshold", next.threshold);
  };
  const inputState = captureSource === "upload"
    ? file ? `上传图像 · ${file.name}` : "上传图像"
    : !cameraListReady
      ? "摄像头服务未连接"
      : cameraError
        ? "已发现节点，取流失败"
        : cameraActive
          ? `${selectedCamera?.name || cameraDevice} ${captureResolution ? `· ${captureResolution}` : "· 正在取流"}`
          : cameras.length
            ? "已发现摄像头，等待取流"
            : "未发现可采集节点";
  const inputTone = captureSource === "upload"
    ? "ready"
    : !cameraListReady || cameraError ? "blocked" : cameraActive ? "ready" : cameras.length ? "waiting" : "blocked";
  const currentHand = result?.hands[0];
  const currentHandOutcome = currentHand?.outcome;
  const cameraStatusText = cameraError
    ? "摄像头会话失败"
    : recognitionError
      ? "身份识别失败"
      : detectionError
        ? "实时分析失败"
        : currentHandOutcome === "not_palm"
            ? "检测到手背或非掌心，未执行身份识别"
            : currentHandOutcome === "palm_uncertain"
              ? "掌心/手背无法可靠确认，未执行身份识别"
              : currentHandOutcome === "roi_rejected"
              ? currentHand?.status.replace(/^未完成：/, "") || "ROI质量未通过"
              : currentHandOutcome === "matched"
                ? "掌心匹配完成"
                : currentHandOutcome === "below_threshold"
                  ? "掌心有效，匹配分数低于阈值"
                  : currentHandOutcome === "candidates_only"
                    ? "掌心有效，仅提供候选"
                    : liveHandPresent
                      ? "检测到手部区域"
                      : analysisBusy
                        ? "正在建立实时分析流"
                        : "等待手部区域进入画面";
  const cameraStatusWarning = Boolean(
    cameraError
    || recognitionError
    || detectionError
    || ["not_palm", "palm_uncertain", "roi_rejected", "below_threshold"].includes(currentHandOutcome || "")
  );
  const cameraStatusTone = cameraStatusWarning ? "warning" : liveHandPresent ? "active" : "waiting";
  // The status layer is the single textual result surface for live video.
  // Keep the prior completed verdict visible while the next source frame runs.
  const liveDecisionText = currentHand
    ? `身份阈值 ${typeof currentHand.threshold === "number" ? currentHand.threshold.toFixed(3) : "未返回"} · 来源 ${currentHand.thresholdSource || "未返回"} · 校准 ${currentHand.calibrationStatus || "未返回"}`
    : undefined;
  const liveFreshness = cameraActive
    ? analysisUpdatedAt && liveAnalysis
      ? `采集 ${formatQuality(liveAnalysis.captureFps ?? liveAnalysis.requestedCaptureFps, 1)} FPS · 待分析 ${liveAnalysis.stream?.queuedFrames ?? "--"}`
      : "等待首个同帧分析结果"
    : undefined;
  const confirmedSide = confirmedLiveIdentity?.hand.palmSide === "left"
    ? "左掌"
    : confirmedLiveIdentity?.hand.palmSide === "right"
      ? "右掌"
      : "掌纹";
  const confirmedName = confirmedLiveIdentity?.hand.displayName
    || confirmedLiveIdentity?.hand.userName
    || confirmedLiveIdentity?.hand.matches[0]?.displayName
    || confirmedLiveIdentity?.hand.matches[0]?.userName
    || "已确认身份";
  const confirmedScore = confirmedLiveIdentity?.hand.score
    ?? confirmedLiveIdentity?.hand.matches[0]?.score;
  const retryLiveAnalysis = () => {
    // A queue overflow invalidates the server's capture stream. Rotate the
    // lease token before resuming polling instead of reusing that stream.
    setDetectionError(undefined);
    setRecognitionError(undefined);
    setCameraRetryToken((value) => value + 1);
    setDetectionRetryToken((value) => value + 1);
  };
  return <div className="page page--live">
    <PageHeader eyebrow="01 / 识别" title="实时识别" description="每次只识别一只手，识别状态和结果实时叠加在视频画面中。" />
    <section className="live-config-controls" aria-label="实时识别控制">
      <input ref={inputRef} type="file" accept="image/*" className="visually-hidden" onChange={(event) => chooseFile(event.currentTarget.files?.[0])} />
      <label className="live-config-control" data-tone={inputTone}>
        <span><Camera aria-hidden="true" /><small>采集输入</small></span>
        <select value={captureInputValue} title={inputState} onChange={(event) => selectCaptureInput(event.target.value)}>
          {cameras.map((camera) => <option key={camera.device} value={camera.device}>{camera.name} · {camera.device}</option>)}
          <option value="__upload__">上传图像</option>
        </select>
      </label>
      {captureSource === "camera" ? <label className="live-config-control" data-tone={cameraActive ? "ready" : "waiting"}>
        <span><Monitor aria-hidden="true" /><small>分辨率</small></span>
        <select value={resolution} disabled={!selectedCamera?.resolutions.length} onChange={(event) => setResolution(event.target.value)}>
          {(selectedCamera?.resolutions || []).map((item) => <option key={item} value={item}>{item}</option>)}
        </select>
      </label> : <div className="live-config-control live-config-control--source-note" data-tone="ready">
        <span><Upload aria-hidden="true" /><small>上传状态</small></span>
        <strong>{file ? "已选择图像" : "请选择图像"}</strong>
      </div>}
      <label className="live-config-control" data-tone={activeDetector ? "ready" : "blocked"}>
        <span><ScanSearch aria-hidden="true" /><small>手掌检测</small></span>
        <select value={config.detectorId} disabled={!bootstrap.detectors.length} onChange={(event) => setConfigValue("detectorId", event.target.value)}>
          {bootstrap.detectors.length ? liveDetectorChoices.map((option) => <option key={option.value} value={option.value} disabled={option.disabled}>{option.label}</option>) : <option value="">暂无可用检测模型</option>}
        </select>
      </label>
      <label className="live-config-control" data-tone={activeModel ? "ready" : "blocked"}>
        <span><Fingerprint aria-hidden="true" /><small>掌纹特征</small></span>
        <select value={config.modelId} disabled={!bootstrap.models.length} onChange={(event) => changeLiveModel(event.target.value)}>
          {bootstrap.models.length ? liveModelChoices.map((option) => <option key={option.value} value={option.value} disabled={option.disabled}>{option.label}</option>) : <option value="">暂无可用模型</option>}
        </select>
      </label>
      <label className="live-config-control" data-tone={activePalmGate?.runnable && activePalmGate.fileReady ? "ready" : "blocked"}>
        <span><ShieldCheck aria-hidden="true" /><small>掌心分类</small></span>
        <select value={config.palmGateId} disabled={!config.usePalmGate || !liveClassifierChoices.length} onChange={(event) => {
          const modelId = event.target.value;
          setConfigValue("palmGateId", modelId);
          const model = modelInventory.items.find((item) => item.id === modelId);
          if (model?.threshold !== undefined && Number.isFinite(model.threshold)) {
            setConfigValue("palmGateThreshold", model.threshold);
          }
        }}>
          {liveClassifierChoices.length ? liveClassifierChoices.map((option) => <option key={option.value} value={option.value} disabled={option.disabled}>{option.label}</option>) : <option value="">暂无可用分类器</option>}
        </select>
      </label>
      <label className="live-config-control" data-tone={config.palmGateThreshold < 0.15 ? "warning" : "ready"}>
        <span><ShieldCheck aria-hidden="true" /><small>掌心阈值</small></span>
        <input
          aria-label="掌心分类阈值"
          title={`阈值来源：${activePalmGate?.thresholdSource || "模型清单或请求"}`}
          type="number"
          min="0"
          max="1"
          step="0.01"
          value={config.palmGateThreshold}
          disabled={!config.usePalmGate}
          onChange={(event) => {
            const value = Number(event.target.value);
            if (Number.isFinite(value)) setConfigValue("palmGateThreshold", Math.min(1, Math.max(0, value)));
          }}
        />
      </label>
      <div className="live-config-control live-config-control--toggle" data-tone={config.usePalmGate && activePalmGate?.runnable && activePalmGate.fileReady ? "ready" : "waiting"}>
        <Toggle label="执行掌心判断" checked={config.usePalmGate} onChange={(checked) => setConfigValue("usePalmGate", checked)} />
      </div>
    </section>
    {config.usePalmGate && config.palmGateThreshold < 0.15 ? <Notice tone="warning">当前掌心阈值低于0.15，手背或非掌心区域可能通过前置判断。</Notice> : null}
    {config.threshold < 0.50 ? <Notice tone="warning">当前身份阈值低于0.50，仅适合教学比较；不同人员或低质量图像可能被误接受。</Notice> : null}
    {captureSource === "upload" ? <div className="live-upload-action">
      {file ? <><span className="file-chip"><FileImage aria-hidden="true" />{file.name}</span><Button variant="primary" icon={ScanLine} loading={busy} onClick={() => void runUpload()} disabled={!activeModel}>识别图像</Button><Button variant="quiet" icon={Upload} onClick={() => inputRef.current?.click()}>重新选择</Button></> : <Button variant="primary" icon={Upload} onClick={() => inputRef.current?.click()}>选择图像</Button>}
    </div> : null}
    <div className="live-layout">
      <section className="live-main">
        <section className="live-recognition-surface" aria-label="实时识别输入与结果">
          {cameraActive ? <div className={cx("live-confirmed-result", confirmedLiveIdentity ? "is-confirmed" : "is-waiting")} role="status">
            <span className="live-confirmed-result__label">最近确认</span>
            {confirmedLiveIdentity ? <><strong>{confirmedName}</strong><span>{confirmedSide}</span><small>{confirmedScore === undefined ? "身份已确认" : `身份分 ${confirmedScore.toFixed(3)}`} · {new Date(confirmedLiveIdentity.receivedAt).toLocaleTimeString("zh-CN", { hour12: false })} · 本次会话记录 {confirmedLiveHistory.length} 条</small></> : <span className="live-confirmed-result__empty">等待首次身份确认</span>}
          </div> : null}
          {cameraError || detectionError || recognitionError ? <div className="camera-controls camera-controls--actions">
            {cameraError ? <Button variant="secondary" icon={RefreshCw} onClick={() => setCameraRetryToken((value) => value + 1)}>重试摄像头</Button> : null}
            {!cameraError && (detectionError || recognitionError) ? <Button variant="secondary" icon={RefreshCw} onClick={retryLiveAnalysis}>重试检测</Button> : null}
          </div> : null}
          {cameraActive ? <div className="manual-sample-toolbar">
            <span className="manual-sample-toolbar__label"><Save aria-hidden="true" />保存当前帧</span>
            <Button variant="secondary" icon={Save} loading={savingSampleLabel === "palm"} disabled={Boolean(savingSampleLabel)} onClick={() => void saveManualSample("palm")}>掌心样本</Button>
            <Button variant="secondary" icon={Save} loading={savingSampleLabel === "back"} disabled={Boolean(savingSampleLabel)} onClick={() => void saveManualSample("back")}>手背样本</Button>
            {savedSample ? <span className="manual-sample-toolbar__saved" title={`${savedSample.path}\nSHA-256 ${savedSample.sha256}`}>{savedSample.meaning} · {savedSample.width}×{savedSample.height} · {savedSample.sha256.slice(0, 12)}…</span> : null}
          </div> : null}
          <ImageStage imageUrl={cameraActive ? liveAnalysis?.previewUrl : preview} mirror={cameraActive} boxes={cameraActive ? annotatedCameraBoxes : annotatedResultBoxes} showBoxLabels={!cameraActive} coordinateResolution={cameraActive ? liveAnalysis?.captureResolution : result?.captureResolution} statusOverlay={cameraActive ? <div className="live-status-stack" data-tone={cameraStatusTone}><div className="live-camera-status"><span className="live-dot" aria-hidden="true" />{cameraStatusText}<small>{liveFreshness}</small></div>{liveDecisionText ? <div className="live-decision-status">{liveDecisionText}</div> : null}</div> : undefined} title={captureSource === "upload" ? file ? "上传图像预览" : "请选择图像" : cameraError ? "摄像头会话失败" : detectionError ? "实时分析失败" : "正在连接摄像头"} description={captureSource === "upload" ? file ? "点击识别图像开始分析。" : "请在采集输入中选择图像。" : cameraError || detectionError || recognitionError || "每一张显示帧都完成检测、掌心判断和身份检索。"} active={cameraActive && !cameraError} error={captureSource === "camera" && Boolean(cameraError || detectionError)} objectFit="contain" onUpload={() => inputRef.current?.click()} />
        </section>
      </section>
    </div>
  </div>;
}

function ResultSummary({ result }: { result: RecognitionHand }) {
  const best = result.matches[0];
  const resultName = result.outcome === "roi_rejected" ? result.status : result.displayName || result.userName || best?.displayName || best?.userName || (result.matches.length ? "候选待复核" : "未找到模板");
  const totalMs = result.timing["total ms"];
  const thresholdMetadataReady = hasIdentityThresholdMetadata(result);
  const serverAcceptedIdentity = isAcceptedIdentity(result);
  const acceptedIdentity = isFailClosedIdentity(result);
  const thresholdText = typeof result.threshold === "number" && Number.isFinite(result.threshold)
    ? result.threshold.toFixed(3)
    : "未返回";
  const thresholdSource = result.thresholdSource || "未返回";
  const calibrationStatus = result.calibrationStatus || "未返回";
  return <div className="result-summary">
    <div className={cx("result-banner", acceptedIdentity ? "result-banner--success" : "result-banner--warning")}>
      <div>
        <span className="result-banner__label">{result.outcome === "candidates_only" ? "候选检索" : acceptedIdentity ? "最佳匹配" : "需要处理"}</span>
        <strong>{resultName}</strong>
        {best?.personId ? <span>{best.personId}</span> : null}
      </div>
      <strong className="result-banner__score">{result.outcome === "roi_rejected" || result.outcome === "no_templates" ? "--" : (result.score ?? best?.score ?? 0).toFixed(3)}</strong>
    </div>
    {serverAcceptedIdentity && !thresholdMetadataReady ? <Notice tone="warning">身份阈值、来源或校准状态未完整返回，结果已按 fail-closed 处理。</Notice> : null}
    {!serverAcceptedIdentity && !thresholdMetadataReady ? <Notice tone="info">服务未返回完整身份阈值元数据，当前不判定身份是否通过。</Notice> : null}
    <div className="result-facts">
      <div><span>模板库</span><strong>{result.templateSummary ? `${result.templateSummary.palmCount} 掌 / ${result.templateSummary.personCount} 人` : "--"}</strong></div>
      <div><span>候选数</span><strong>{result.matches.length}</strong></div>
      <div><span>ROI清晰度</span><strong>{typeof result.quality.sharpness === "number" ? result.quality.sharpness.toFixed(1) : "--"}</strong></div>
      <div><span>掌心概率</span><strong>{result.palmGate ? result.palmGate.palmProbability.toFixed(3) : "--"}</strong></div>
      <div><span>身份分</span><strong>{result.decision ? result.decision.identityScore.toFixed(3) : "--"}</strong></div>
      <div><span>身份阈值</span><strong>{thresholdText}</strong></div>
      <div><span>阈值来源</span><strong>{thresholdSource}</strong></div>
      <div><span>校准状态</span><strong>{calibrationStatus}</strong></div>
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

function EnrollmentPage({ bootstrap, cameras, modelInventory, config, setConfigValue, announce, openTemplates }: { bootstrap: BootstrapData; cameras: CameraDevice[]; modelInventory: ModelInventoryData; config: RecognitionConfig; setConfigValue: <K extends keyof RecognitionConfig>(key: K, value: RecognitionConfig[K]) => void; announce: (message: string, tone?: "success" | "warning" | "danger" | "info") => void; openTemplates: () => void }) {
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
  const mountedRef = useRef(false);
  const releasedEnrollmentSessionIds = useRef(new Set<string>());
  const releaseEnrollmentSession = useCallback(async (current: EnrollmentSession): Promise<void> => {
    if (releasedEnrollmentSessionIds.current.has(current.id)) return;
    releasedEnrollmentSessionIds.current.add(current.id);
    if (sessionRef.current?.id === current.id) sessionRef.current = undefined;
    try {
      await api.deleteEnrollmentSession(current.id);
    } catch (error) {
      releasedEnrollmentSessionIds.current.delete(current.id);
      throw error;
    }
  }, []);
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
  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      const current = sessionRef.current;
      if (current && !["completed", "cancelled"].includes(current.phase || "")) {
        void releaseEnrollmentSession(current).catch(() => undefined);
      }
    };
  }, [releaseEnrollmentSession]);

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
    : modelDisabledReason(enrollmentModel, modelInventory);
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
    const previewSession = preview.session;
    setBusy(true);
    try {
      terminalNotice.current = undefined;
      if (reenrollPalmId) {
        const latestTemplates = await api.templates(config);
        if (!mountedRef.current) return;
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
      if (!mountedRef.current) return;
      let startDevice = previewSession.device;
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
      if (!mountedRef.current) {
        await releaseEnrollmentSession(created).catch(() => undefined);
        return;
      }
      // Set ref synchronously so page navigation can release a just-created
      // session before React has committed the state update.
      sessionRef.current = created;
      setSession(created);
      setPersonId(created.personId || personId);
      let started: EnrollmentSession;
      try {
        started = await api.startEnrollmentAutoCapture(created.id, startDevice, startResolution);
      } catch (error) {
        await releaseEnrollmentSession(created).catch(() => undefined);
        if (mountedRef.current) setSession(undefined);
        throw error;
      }
      if (!mountedRef.current) {
        await releaseEnrollmentSession(created).catch(() => undefined);
        return;
      }
      sessionRef.current = started;
      setMode(started.mode === "assisted" ? "assisted" : "self_service");
      setSession(started);
      announce(
        started.mode === "assisted"
          ? "已启动管理员审阅采集，采满 5 张后可剔除样本或确认保存。"
          : `已启动自助自动采集，请保持${palmSide === "left" ? "左掌" : "右掌"}掌心朝向摄像头。`,
        "info",
      );
    } catch (error) {
      if (!mountedRef.current) return;
      if (reenrollPalmId && error instanceof ApiError && error.status === 404) {
        try {
          const latestTemplates = await api.templates(config);
          if (!mountedRef.current) return;
          setKnownTemplates(latestTemplates);
        } catch {
          if (mountedRef.current) setKnownTemplates([]);
        }
        if (!mountedRef.current) return;
        setReenrollPalmId(undefined);
        setEnrollmentTarget("__new__");
        setPersonId("");
        setDisplayName("");
        announce("原登记对象已被删除，模板列表已刷新并切换为新人员。请重新点击开始采集。", "warning");
      } else {
        announce(error instanceof ApiError ? error.message : "无法启动自动采集。", "danger");
      }
    } finally {
      if (mountedRef.current) setBusy(false);
    }
  };
  const cancel = async () => {
    if (session?.id) {
      try { await releaseEnrollmentSession(session); }
      catch (error) { announce(error instanceof Error ? error.message : "取消失败，请重试", "danger"); return; }
    }
    if (!mountedRef.current) return;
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
    <PageHeader eyebrow="02 / 注册" title="掌纹注册" description="默认先登记左掌，再继续登记同一人员的右掌；也可单独重录某一侧。自动采集5张合格样本，当前注册流程不执行掌心分类，需人工确认掌心朝向与左右侧别。" action={<Button variant="secondary" icon={Images} onClick={openTemplates}>掌纹模板管理</Button>} />
    <div className="enrollment-layout">
      <section className="enrollment-capture"><Panel title="自动采集画面" eyebrow="AUTO COLLECTION" action={<StatusPill tone={running ? "info" : session?.phase === "completed" ? "success" : session?.phase === "failed" ? "danger" : "neutral"}>{session?.phase || "ready"}</StatusPill>}>
        <div className="camera-controls camera-controls--compact"><SelectField label="摄像头" value={cameraDevice} onChange={(event) => selectEnrollmentCamera(event.target.value)} options={cameras.length ? cameras.map((camera) => ({ value: camera.device, label: `${camera.name} · ${camera.device}` })) : [{ value: "", label: "未检测到摄像头", disabled: true }]} /><SelectField label="分辨率" value={resolution} onChange={(event) => setResolution(event.target.value)} options={(selectedCamera?.resolutions || []).map((item) => ({ value: item, label: item }))} /></div>
        <ImageStage imageUrl={previewUrl} mirror title={enrollmentCameraError || session?.guide || "摄像头预览"} description={enrollmentCameraError || session?.guide || ""} active={running || previewActive} error={Boolean(enrollmentCameraError)} objectFit="contain" boxes={session?.detectionBoxes || enrollmentDetection?.hands} coordinateResolution={session?.actualResolution || enrollmentDetection?.captureResolution} countdown={session?.countdownRemaining} />
        {session?.phase === "reviewing" ? <div className="review-view"><div className="segmented"><button className={!reviewOriginal ? "is-active" : ""} onClick={() => setReviewOriginal(false)}>ROI</button><button className={reviewOriginal ? "is-active" : ""} onClick={() => setReviewOriginal(true)}>原图</button></div><SelectField label="审阅样本" value={reviewSample?.id || ""} onChange={(event) => setReviewSampleId(event.target.value)} options={session.samples.map((sample, index) => ({value: sample.id, label: `样本 ${index + 1}`}))} /></div> : null}
        <div className="enrollment-guide"><strong>{session?.guide || "自助模式采满 5 张后自动保存；管理员辅助模式支持审阅和剔除。"}</strong><small className="enrollment-mode">当前方式：{isAssistedSession ? reviewActionsEnabled ? "管理员审阅：可剔除样本或确认保存" : "管理员审阅（第 5 张后不会自动保存）" : "自助自动保存"}</small>{enrollmentDetectionError ? <span className="stage-error">{enrollmentDetectionError}</span> : null}{session?.lastError ? <span>{session.lastError}</span> : null}{session?.rejections && Object.keys(session.rejections).length ? <small>拒绝统计：{Object.entries(session.rejections).map(([reason, value]) => `${reason} ${value}`).join(" · ")}</small> : null}</div>
        <div className="sample-actions">{!session || terminalSession ? <Button variant="primary" icon={Camera} loading={busy} disabled={!canStart} onClick={() => void start()}>{mode === "assisted" ? "开始管理员采集" : "开始自动采集"}</Button> : null}{session?.phase === "completed" ? <><Button variant="secondary" icon={RefreshCw} disabled={busy || !session.palmId} onClick={startOtherHand}>{session.palmSide === "left" ? "继续登记右掌" : "登记同一人另一只掌"}</Button><Button variant="quiet" icon={RefreshCw} disabled={busy} onClick={startNextPerson}>登记下一位人员</Button></> : <Button variant="quiet" icon={RefreshCw} disabled={!session || busy} onClick={() => void cancel()}>{running ? "取消采集" : "清空本次注册"}</Button>}</div>
      </Panel></section>
      <aside className="enrollment-inspector"><Panel title="注册信息" eyebrow="PALM IDENTITY"><div className="identity-form"><SelectField label="登记对象" value={enrollmentTarget} disabled={running || Boolean(session)} onChange={(event) => selectEnrollmentTarget(event.target.value)} options={[{ value: "__new__", label: "新人员" }, ...knownTemplates.map((item) => ({ value: item.id, label: `${item.personId || item.userName} · ${item.palmSide === "left" ? "左掌" : item.palmSide === "right" ? "右掌" : "掌心"}` }))]} /><div className="field identity-auto-id"><span className="field__label">人员编号</span><strong>{activePersonId || "开始采集后自动分配"}</strong><small>系统按 P-000001 格式自动分配 · 当前登记{palmSide === "left" ? "左掌" : "右掌"}</small></div><TextField label="显示名（可选）" placeholder="例如：张三" value={displayName} disabled={running || session?.phase === "completed"} onChange={(event) => setDisplayName(event.target.value)} /><div className="field"><span className="field__label">手掌侧别</span><div className="segmented"><button type="button" disabled={running || Boolean(session)} className={cx(palmSide === "left" && "is-active")} onClick={() => setPalmSide("left")}>左掌</button><button type="button" disabled={running || Boolean(session)} className={cx(palmSide === "right" && "is-active")} onClick={() => setPalmSide("right")}>右掌</button></div></div><div className="field"><span className="field__label">注册方式</span><div className="segmented"><button type="button" disabled={running || Boolean(session)} className={cx(mode === "self_service" && "is-active")} onClick={() => setMode("self_service")}>自助自动保存</button><button type="button" disabled={running || Boolean(session)} className={cx(mode === "assisted" && "is-active")} onClick={() => setMode("assisted")}>管理员审阅</button></div></div><SelectField label="手掌检测模型" value={config.detectorId} disabled={running || Boolean(session)} onChange={(event) => setConfigValue("detectorId", event.target.value)} options={bootstrap.detectors.length ? [{ value: "", label: enrollmentDetector ? "请选择可运行检测模型" : "没有已解析检测器", disabled: true }, ...detectorOptions(bootstrap.detectors)] : [{ value: "", label: "服务未返回检测器记录", disabled: true }]} /><SelectField label="掌纹特征模型" value={config.modelId} disabled={running || Boolean(session)} onChange={(event) => changeEnrollmentModel(event.target.value)} options={bootstrap.models.length ? [{ value: "", label: enrollmentModel ? "请选择可运行掌纹模型" : "没有已解析模型", disabled: true }, ...modelOptions(bootstrap.models, modelInventory)] : [{ value: "", label: "服务未返回模型记录", disabled: true }]} />{enrollmentModelReason || enrollmentDetectorReason ? <Notice tone="warning">{enrollmentModelReason || enrollmentDetectorReason}。开始采集已禁用。</Notice> : null}</div><div className="sample-progress"><div className="sample-progress__header"><span>样本进度</span><strong>{count} / 5</strong></div><div className="progress-track"><span style={{ width: `${count * 20}%` }} /></div><p>只保存最终入选样本；拒绝帧不会落盘。</p></div><div className="sample-gallery">{Array.from({ length: 5 }).map((_, index) => { const sample = session?.samples[index]; return <div className={cx("sample-slot", sample && "is-filled")} key={sample?.id || index}>{sample ? <><img src={sample.roiUrl || sample.previewUrl} alt={`第 ${index + 1} 个掌纹样本`} />{mode === "assisted" && session?.phase === "reviewing" ? <button type="button" className="sample-remove" title="剔除该样本" onClick={() => void discard(sample.id)}><Trash2 aria-hidden="true" /></button> : null}</> : <span>{index + 1}</span>}</div>; })}</div>{mode === "assisted" ? <Button variant="primary" icon={Check} loading={busy} disabled={session?.phase !== "reviewing" || count !== 5} onClick={() => void commit()} className="save-template-button">确认并保存 5 张样本</Button> : null}<Notice tone="info">系统为新人员自动分配编号。默认先登记左掌；保存后点击“继续登记右掌”，同一人员可分别保存左右掌。</Notice></Panel></aside>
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
  if (item.runnable && item.fileReady) return "runnable";
  if (item.available) return "available";
  return "unavailable";
};

const inventoryTone = (item: ModelInventoryItem) => {
  if (!item.available) return "danger" as const;
  if (item.runnable && item.fileReady) return "success" as const;
  if (!item.fileReady) return "warning" as const;
  return "neutral" as const;
};

const inventoryBadge = (item: ModelInventoryItem): string => {
  if (item.runnable && item.fileReady) return "可运行";
  if (!item.artifacts.length) return "无产物";
  if (!item.fileReady) return "文件未就绪";
  if (!item.runnable) return "不可运行";
  return "仅清单";
};

const inventoryOnly = (item: ModelInventoryItem): boolean =>
  !item.runnable || !item.fileReady || item.artifacts.length === 0;

const isCandidateRuntimeInventory = (item: ModelInventoryItem): boolean =>
  item.category === "candidate_runtime";

const COMPARISON_MAX_MODELS = 16;
const COMPARISON_MAX_IDENTITIES = 100;
const COMPARISON_POLL_INTERVAL_MS = 900;
const COMPARISON_TERMINAL_STATUSES = new Set(["completed", "failed", "cancelled"]);

const comparisonTone = (status?: string) => {
  const normalized = (status || "").toLowerCase();
  if (normalized === "completed") return "success" as const;
  if (["failed", "cancelled"].includes(normalized)) return "danger" as const;
  if (normalized === "blocked") return "warning" as const;
  if (["queued", "running"].includes(normalized)) return "info" as const;
  return toneForStatus(status);
};

const comparisonMetric = (row: ComparisonRow, keys: string[]): [string, unknown] | undefined => {
  const entries = Object.entries(row.metrics);
  for (const key of keys) {
    const match = entries.find(([candidate]) => candidate.toLowerCase() === key.toLowerCase());
    if (match) return match;
  }
  return undefined;
};

const formatComparisonMetric = (row: ComparisonRow, keys: string[]): string => {
  const metric = comparisonMetric(row, keys);
  if (!metric) return "--";
  const [key, value] = metric;
  if (value === null || value === undefined || value === "") return "--";
  if (typeof value === "number") {
    if (/(eer|far|frr|rate)/i.test(key)) return `${(value * 100).toFixed(2)}%`;
    if (/(threshold|auc|rank1)$/i.test(key)) return value.toFixed(4);
    return Number.isInteger(value) ? String(value) : value.toFixed(4);
  }
  return displayValue(value);
};

function ComparisonPanel({ modelInventory, datasets, announce }: { modelInventory: ModelInventoryData; datasets: DatasetOption[]; announce: (message: string, tone?: "success" | "warning" | "danger" | "info") => void }) {
  const selectableModels = modelInventory.items.filter((item) =>
    item.taskType === "embedding" && item.runnable && item.fileReady,
  );
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [datasetId, setDatasetId] = useState(datasets[0]?.id || "");
  const [maxIdentitiesInput, setMaxIdentitiesInput] = useState("10");
  const [starting, setStarting] = useState(false);
  const [comparison, setComparison] = useState<ComparisonTask>();
  const [comparisonError, setComparisonError] = useState<string>();
  const comparisonId = comparison?.id || "";
  const comparisonActive = ["queued", "running"].includes(comparison?.status || "");
  const maxIdentities = Number(maxIdentitiesInput);
  const maxIdentitiesValid = Number.isInteger(maxIdentities)
    && maxIdentities >= 1
    && maxIdentities <= COMPARISON_MAX_IDENTITIES;
  const canStart = selectedIds.length > 0
    && selectedIds.length <= COMPARISON_MAX_MODELS
    && Boolean(datasetId)
    && maxIdentitiesValid
    && !starting
    && !comparisonActive;

  useEffect(() => {
    if (!datasets.some((dataset) => dataset.id === datasetId)) setDatasetId(datasets[0]?.id || "");
  }, [datasetId, datasets]);

  useEffect(() => {
    if (!comparisonId) return undefined;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let controller: AbortController | undefined;
    let announcedTerminal = false;
    const poll = async () => {
      controller = new AbortController();
      try {
        const next = await api.comparison(comparisonId, controller.signal);
        if (stopped) return;
        setComparison(next);
        setComparisonError(undefined);
        if (COMPARISON_TERMINAL_STATUSES.has(next.status.toLowerCase())) {
          if (!announcedTerminal) {
            announcedTerminal = true;
            announce(
              next.message || (next.status === "completed" ? "模型比较完成。" : "模型比较未完成。"),
              next.status === "completed" ? "success" : next.status === "cancelled" ? "warning" : "danger",
            );
          }
          return;
        }
      } catch (error) {
        if (stopped || isAbortError(error)) return;
        setComparisonError(error instanceof ApiError ? error.message : "模型比较状态读取失败。");
      }
      if (!stopped) timer = window.setTimeout(poll, COMPARISON_POLL_INTERVAL_MS);
    };
    timer = window.setTimeout(poll, COMPARISON_POLL_INTERVAL_MS);
    return () => {
      stopped = true;
      controller?.abort();
      if (timer !== undefined) window.clearTimeout(timer);
    };
  }, [announce, comparisonId]);

  const toggleModel = (modelId: string) => {
    if (comparisonActive) return;
    setSelectedIds((current) => current.includes(modelId)
      ? current.filter((id) => id !== modelId)
      : current.length >= COMPARISON_MAX_MODELS
        ? current
        : [...current, modelId]);
  };

  const start = async () => {
    if (!canStart) return;
    setStarting(true);
    setComparisonError(undefined);
    setComparison(undefined);
    try {
      const next = await api.startComparison({
        modelIds: selectedIds,
        datasetId,
        maxIdentities,
      });
      setComparison(next);
      announce("模型比较已启动。", "info");
    } catch (error) {
      const message = error instanceof ApiError ? error.message : "无法启动模型比较。";
      setComparisonError(message);
      announce(message, "danger");
    } finally {
      setStarting(false);
    }
  };

  const reportUrl = comparison?.id
    ? comparison.reportUrl || api.comparisonReportUrl(comparison.id)
    : undefined;
  return <Panel
    title="模型比较"
    eyebrow="MODEL COMPARISON"
    action={<StatusPill tone={comparison ? comparisonTone(comparison.status) : "neutral"}>{comparison?.status || "ready"}</StatusPill>}
    className="comparison-panel"
  >
    <div className="comparison-config">
      <SelectField
        label="数据集"
        value={datasetId}
        disabled={comparisonActive || starting}
        onChange={(event) => setDatasetId(event.target.value)}
        options={datasets.length
          ? datasets.map((dataset) => ({ value: dataset.id, label: dataset.status ? `${dataset.displayName} · ${dataset.status}` : dataset.displayName }))
          : [{ value: "", label: "暂无可用数据集", disabled: true }]}
      />
      <TextField
        label="最大身份数"
        type="number"
        min={1}
        max={COMPARISON_MAX_IDENTITIES}
        step={1}
        value={maxIdentitiesInput}
        disabled={comparisonActive || starting}
        hint={`1-${COMPARISON_MAX_IDENTITIES}`}
        onChange={(event) => setMaxIdentitiesInput(event.target.value)}
      />
      <Button
        variant="primary"
        icon={BarChart3}
        loading={starting}
        disabled={!canStart}
        onClick={() => void start()}
      >
        启动比较
      </Button>
    </div>
    <section className="comparison-model-picker" aria-label="可比较模型">
      <div className="comparison-model-picker__header">
        <div><span className="section-label">可比较模型</span><strong>{selectedIds.length} / {COMPARISON_MAX_MODELS} 已选</strong></div>
        <span>仅显示任务适配、可运行且文件就绪的 embedding 模型</span>
      </div>
      {selectableModels.length ? <div className="comparison-model-options">
        {selectableModels.map((item) => {
          const checked = selectedIds.includes(item.id);
          return <label className={cx("comparison-model-option", checked && "is-selected")} key={item.id}>
            <input
              type="checkbox"
              checked={checked}
              disabled={comparisonActive || starting || (!checked && selectedIds.length >= COMPARISON_MAX_MODELS)}
              onChange={() => toggleModel(item.id)}
            />
            <span><strong>{item.displayName}</strong><small>{item.id} · {item.precision || "精度未声明"}</small></span>
          </label>;
        })}
      </div> : <div className="empty-state candidate-empty"><Boxes /><strong>暂无可比较模型</strong><p>未发现同时满足 embedding 任务、可运行和文件就绪条件的模型。</p></div>}
    </section>
    {comparisonError ? <div className="comparison-message"><Notice tone="danger">{comparisonError}</Notice></div> : null}
    {comparison ? <section className="comparison-status" aria-label="模型比较进度">
      <div className="comparison-status__header">
        <div><span className="section-label">比较状态</span><strong>{comparison.message || comparison.status}</strong></div>
        <span>{Math.round(comparison.progress * 100)}%</span>
      </div>
      <div className="comparison-progress" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(comparison.progress * 100)}>
        <span style={{ width: `${comparison.progress * 100}%` }} />
      </div>
      {reportUrl && comparison.status.toLowerCase() === "completed" ? <a className="button button--secondary comparison-report" href={reportUrl} download><FileDown aria-hidden="true" /><span>下载报告</span></a> : null}
    </section> : null}
    {comparison?.rows.length ? <div className="comparison-results">
      <div className="comparison-results__header"><span className="section-label">比较结果</span><strong>{comparison.rows.length} 个模型</strong></div>
      <div className="comparison-table-wrap">
        <table className="comparison-table">
          <thead><tr><th scope="col">模型</th><th scope="col">状态</th><th scope="col">EER</th><th scope="col">AUC</th><th scope="col">Rank-1</th><th scope="col">阈值</th><th scope="col">FAR</th><th scope="col">FRR</th><th scope="col">身份数</th></tr></thead>
          <tbody>{comparison.rows.map((row) => <tr key={row.modelId}>
            <th scope="row"><strong>{row.displayName}</strong><small>{row.modelId}</small>{row.reason ? <small>{row.reason}</small> : null}</th>
            <td><StatusPill tone={comparisonTone(row.status)} icon={false}>{row.status}</StatusPill></td>
            <td>{formatComparisonMetric(row, ["eer"])}</td>
            <td>{formatComparisonMetric(row, ["auc"])}</td>
            <td>{formatComparisonMetric(row, ["closed_set_rank1", "rank1"])}</td>
            <td>{formatComparisonMetric(row, ["calibrated_threshold", "threshold"])}</td>
            <td>{formatComparisonMetric(row, ["far_at_threshold"])}</td>
            <td>{formatComparisonMetric(row, ["frr_at_threshold"])}</td>
            <td>{formatComparisonMetric(row, ["identities"])}</td>
          </tr>)}</tbody>
        </table>
      </div>
    </div> : null}
  </Panel>;
}

const shapeText = (shapes: number[][]): string =>
  shapes.length ? shapes.map((shape) => `[${shape.join(", ")}]`).join(" + ") : "未返回";

function CandidateRunResultView({ result }: { result: CandidateRunResult }) {
  const topK = result.topK || [];
  return <div className="candidate-run-result" data-task={result.taskType}>
    <div className="candidate-run-result__header">
      <div><span className="section-label">候选测试结果</span><strong>{result.displayName || result.candidateId}</strong></div>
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

function CandidateRuntimeRunner({ item, announce }: { item: ModelInventoryItem; announce: (message: string, tone?: "success" | "warning" | "danger" | "info") => void }) {
  const [image, setImage] = useState<File>();
  const [referenceImage, setReferenceImage] = useState<File>();
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<CandidateRunResult>();
  const [error, setError] = useState<string>();
  const referenceRequired = item.inputKind === "rgb_pair";
  const canRun = item.runnable && item.fileReady;
  const blockedReason = !item.fileReady
    ? "未找到通过字节数和 SHA-256 校验的可执行文件。"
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
      announce(`${item.displayName} 候选测试完成。`, "success");
    } catch (cause) {
      const message = cause instanceof ApiError ? cause.message : "候选测试失败。";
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
      <Button variant="primary" icon={Play} loading={busy} disabled={!canRun || !image || (referenceRequired && !referenceImage)} onClick={() => void run()}>运行候选测试</Button>
    </div>
    {blockedReason ? <Notice tone="warning">{blockedReason}</Notice> : null}
    {error ? <Notice tone="danger">{error}</Notice> : null}
    {result ? <CandidateRunResultView result={result} /> : null}
  </div>;
}

function EvaluationPage({ candidateInventory, modelInventory, datasets, announce }: { candidateInventory: CandidateInventoryData; modelInventory: ModelInventoryData; datasets: DatasetOption[]; announce: (message: string, tone?: "success" | "warning" | "danger" | "info") => void }) {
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
  const fileReadyCount = rows.filter((item) => item.fileReady).length;
  const taskOptions = Array.from(new Set(rows.map((item) => item.taskType))).sort();
  const modalityOptions = Array.from(new Set(rows.map((item) => item.modality || "未声明"))).sort();
  const categoryOptions = Array.from(new Set(rows.map((item) => item.category))).sort();
  const availabilityOptions = Array.from(new Set(rows.map(inventoryAvailability))).sort();
  const archivedIds = Array.from(new Set([...candidateInventory.archivedCandidateIds, ...modelInventory.archivedCandidateIds]));
  const archivedCount = Math.max(candidateInventory.archivedCount, modelInventory.archivedCount, archivedIds.length);
  return <div className="page page--evaluation">
    <PageHeader eyebrow="03 / 模型测试" title="模型测试矩阵" description="完整列出服务返回的每一个模型、检测器、候选运行时和无产物审计项；不可用项保留原因并禁用运行。" />
    <div className="inventory-meta-strip" aria-label="模型清单元数据">
      <span><strong>{rows.length}</strong><small>清单总行数</small></span>
      <span><strong>{rows.filter((item) => item.runnable && item.fileReady).length}</strong><small>可运行</small></span>
      <span><strong>{fileReadyCount}</strong><small>文件就绪</small></span>
      <span><strong>{archivedCount}</strong><small>归档候选</small></span>
    </div>
    <Notice tone="info">满足任务适配、可运行状态和可执行文件校验的候选均可直接上传测试或加入多模型比较。</Notice>
    <ComparisonPanel modelInventory={modelInventory} datasets={datasets} announce={announce} />
    {archivedIds.length ? <div className="inventory-archive"><strong>归档候选 ID</strong><span>{archivedIds.join(" · ")}</span></div> : null}
    <Panel title="完整模型清单" eyebrow="MODEL INVENTORY" action={<StatusPill tone={rows.length ? "info" : "warning"}>{rows.length} 条</StatusPill>} className="model-inventory-panel">
      <div className="model-inventory-summary">
        <div><span className="section-label">按分类</span><div className="inventory-count-list">{categoryCounts.map(([value, count]) => <span key={value}>{value} <strong>{count}</strong></span>)}</div></div>
        <div><span className="section-label">按状态</span><div className="inventory-count-list">{statusCounts.map(([value, count]) => <span key={value}>{value} <strong>{count}</strong></span>)}</div></div>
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
            <div><strong>{item.displayName}</strong><span>{item.id} · {item.category}</span></div>
            <div className="model-inventory-badges"><StatusPill tone={inventoryTone(item)}>{inventoryBadge(item)}</StatusPill>{inventoryOnly(item) ? <StatusPill tone="neutral">仅清单</StatusPill> : null}</div>
          </div>
          <div className="model-inventory-facts">
            <span><small>任务</small><strong>{item.taskType}</strong></span>
            <span><small>模态</small><strong>{item.modality || "未声明"}</strong></span>
            <span><small>后端 / 精度</small><strong>{item.backend || "未声明"} / {item.precision || "未声明"}</strong></span>
            <span><small>可用 / 可运行</small><strong>{item.available ? "是" : "否"} / {item.runnable ? "是" : "否"}</strong></span>
            <span><small>可执行文件</small><strong>{item.fileReady ? "已校验" : "未就绪"}</strong></span>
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
          {isCandidateRuntimeInventory(item) ? <CandidateRuntimeRunner item={item} announce={announce} /> : null}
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
