export type PageKey = "live" | "enrollment" | "evaluation" | "system";
/** Browser inference is deliberately NPU-only. CPU remains an offline CLI concern. */
export type BackendId = "npu";
export type PrecisionId = "mixed_fp16";

export interface ModelArtifact {
  label: string;
  fields: Record<string, unknown>;
}

export interface CandidateInventoryData {
  items: CandidateOption[];
  activeCandidateIds: string[];
  archivedCandidateIds: string[];
  archivedCount: number;
}

export type CandidateTaskType =
  | "embedding"
  | "roi"
  | "detector"
  | "segmentation"
  | "classifier"
  | "pair_comparison"
  | "vein_classifier"
  | "vein_embedding"
  | "sdk"
  | "code"
  | "audit";

export type CandidateStatus = "ready" | "pending" | "audit-only" | "failed" | string;

export interface ModelOption {
  id: string;
  displayName: string;
  license?: string;
  source?: string;
  revision?: string;
  availableBackends: BackendId[];
  precisionOptions: PrecisionId[];
  conversionOnly?: boolean;
  usableForRecognition?: boolean;
  status?: string;
  taskType?: CandidateTaskType;
  modality?: string;
  featureDim?: number;
  trainingDomains?: string[];
  weightStatus?: string;
  npuStatus?: string;
  eligibilityReason?: string;
  runtimeReason?: string;
  knownIssues?: string[];
  threshold?: number;
  comparisonScope?: string;
  conversion: Record<string, unknown>;
  artifacts: ModelArtifact[];
  assetStatus?: Record<string, unknown>;
}

export interface DetectorOption {
  id: string;
  displayName: string;
  family: "nanodet" | "picodet" | string;
  geometry: "palm_letterbox";
  status: string;
  catalogStatus?: string;
  available: boolean;
  runnable?: boolean;
  fileReady: boolean;
  reason?: string;
  source?: string;
  revision?: string;
  license?: string;
  artifacts?: ModelArtifact[];
  inputShape: number[];
  scoreThreshold?: number;
  notice?: string;
  taskMap?: number;
  rawNumericalGateOk?: boolean;
}

export interface DatasetOption {
  id: string;
  displayName: string;
  status?: string;
  description?: string;
}

export interface CameraDevice {
  device: string;
  name: string;
  resolutions: string[];
  state?: string;
  physicalId?: string;
  aliases?: string[];
  actualResolution?: string;
  frameFormat?: string;
}

export interface BootstrapData {
  appVersion?: string;
  releaseId?: string;
  models: ModelOption[];
  detectors: DetectorOption[];
  datasets: DatasetOption[];
  candidates?: CandidateOption[];
  modelInventory?: ModelInventoryItem[];
  defaults: {
    modelId: string;
    detectorId: string;
    palmGateId: string;
    backend: BackendId;
    precision: PrecisionId;
    threshold: number;
    thresholdSource?: string;
    thresholdCalibrated?: boolean;
    usePalmGate?: boolean;
    palmGateThreshold?: number;
    palmGateThresholdSource?: string;
    cameraResolution: string;
  };
}

export interface CandidateOption {
  id: string;
  displayName: string;
  source?: string;
  revision?: string;
  taskType: CandidateTaskType;
  modality?: string;
  license?: string;
  comparisonScope?: string;
  validationPending?: boolean;
  knownIssues?: string[];
  conversion: Record<string, unknown>;
  artifacts: ModelArtifact[];
  weightStatus?: string;
  weightSha256?: string;
  exportStatus?: string;
  omStatus?: string;
  boardNpuStatus?: string;
  onnxSha256?: string;
  onnxBytes?: number;
  npuStatus?: string;
  metricsStatus?: string;
  usableForRecognition?: boolean;
  eligibilityReason?: string;
  reproducible?: boolean;
  reproducibilityReason?: string;
  trainingDomains?: string[];
  metrics?: Record<string, number | string | null>;
  performance?: Record<string, number | string | null>;
  naReasons?: Record<string, string>;
  diagnosticStatus?: string;
  diagnosticBlockingCategories?: string[];
}

export interface CandidateRuntimeOption {
  id: string;
  displayName: string;
  taskType: CandidateTaskType | string;
  modality?: string;
  inputKind: string;
  inputContract?: string;
  inputShape: number[] | number[][];
  outputKind: string;
  omPath: string;
  bytes: number;
  sha256: string;
  available: boolean;
  reason?: string;
  artifacts?: ModelArtifact[];
}

export interface ModelInventoryItem {
  id: string;
  displayName: string;
  category: string;
  taskType: string;
  modality?: string;
  inputKind?: string;
  inputContract?: string;
  outputKind?: string;
  backend?: string;
  precision?: string;
  source?: string;
  revision?: string;
  license?: string;
  available: boolean;
  runnable: boolean;
  fileReady: boolean;
  threshold?: number;
  thresholdSource?: string;
  reasons: string[];
  artifacts: ModelArtifact[];
  status: string;
  comparisonScope?: string;
  conversion: Record<string, unknown>;
}

export interface ModelInventoryCounts {
  total: number;
  categories: Record<string, number>;
  taskTypes: Record<string, number>;
  available: number;
  runnable: number;
  fileReady: number;
}

export interface ModelInventoryData {
  items: ModelInventoryItem[];
  releaseId?: string;
  archivedCandidateIds: string[];
  archivedCount: number;
  counts?: ModelInventoryCounts;
}

export interface CandidateRunResult {
  candidateId: string;
  displayName: string;
  taskType: string;
  modality?: string;
  backend: BackendId;
  precision: PrecisionId;
  tier?: string;
  omPath: string;
  omBytes: number;
  omSha256: string;
  inputShapes: number[][];
  outputShapes: number[][];
  outputDtypes: string[];
  outputFinite: boolean;
  inferenceMs: number;
  totalMs: number;
  topK?: Array<{ classId: number; logit: number }>;
  theta?: number[];
  embeddingDim?: number;
  embeddingL2Norm?: number;
  embeddingDims?: number[];
  cosineSimilarity?: number;
  additionalFields: Record<string, unknown>;
}

export interface RecognitionConfig {
  modelId: string;
  detectorId: string;
  palmGateId: string;
  backend: BackendId;
  precision: PrecisionId;
  threshold: number;
  palmGateThreshold: number;
  assumeRoi: boolean;
  usePalmGate: boolean;
}

export interface MatchItem {
  palmId?: string;
  personId?: string;
  displayName?: string;
  userId?: string;
  userName: string;
  palmSide?: "palm" | "left" | "right" | string;
  score: number;
  samples?: number;
}

export interface RecognitionHand {
  index: number;
  bboxXyxy?: [number, number, number, number];
  detectionScore?: number;
  accepted?: boolean | null;
  outcome?: "roi_rejected" | "no_templates" | "candidates_only" | "below_threshold" | "matched" | string;
  score?: number;
  threshold?: number;
  thresholdSource?: string;
  calibrationStatus?: string;
  palmId?: string;
  personId?: string;
  displayName?: string;
  userName?: string;
  palmSide?: "palm" | "left" | "right" | string;
  status: string;
  previewUrl?: string;
  roiUrl?: string;
  quality: Record<string, number | string | boolean>;
  matches: MatchItem[];
  timing: Record<string, number>;
  geometry?: Record<string, number | string | boolean | unknown[]>;
  roiPipelineId?: string;
  templateSummary?: { palmCount: number; personCount: number; sampleCount: number; roiPipelineId?: string };
  calibrationReady?: boolean;
  calibrationMode?: string;
  calibrationThreshold?: number;
  palmGate?: {
    modelId: string;
    palmProbability: number;
    rejectProbability: number;
    threshold: number;
    thresholdSource?: string;
    passed: boolean;
    confirmation?: {
      modelId: string;
      palmProbability: number;
      rejectProbability: number;
      threshold: number;
      passed: boolean;
    };
  };
  decision?: {
    identityScore: number;
    palmProbability?: number;
    threshold: number;
  };
}

export interface ManualPalmSampleResult {
  ok: boolean;
  label: "palm" | "back";
  meaning: string;
  createdAt: number;
  path: string;
  metadataPath: string;
  relativePath: string;
  width: number;
  height: number;
  bytes: number;
  sha256: string;
}

export interface LiveCameraAnalysisResult extends RecognitionResult {
  frameId: string;
  frameTimestampNs: number;
  previewUrl: string;
  captureResolution: string;
  previewResolution: string;
  requestedCaptureFps?: number;
  captureFps?: number;
  stream?: {
    queuedFrames: number;
    capturedFrames: number;
    deliveredFrames: number;
    queueCapacity: number;
  };
}

export interface RecognitionResult {
  status: string;
  detectorId?: string;
  threshold?: number;
  thresholdSource?: string;
  calibrationStatus?: string;
  captureResolution?: string;
  previewResolution?: string;
  detectionCount: number;
  hands: RecognitionHand[];
  previewUrl?: string;
  timing: Record<string, number>;
  roiPipelineId?: string;
}

export type IdentityVerdict = Pick<RecognitionHand, "accepted" | "outcome">;

/** A positive identity requires both server signals; either one alone is not enough. */
export function isAcceptedIdentity(hand?: IdentityVerdict | null): boolean {
  return hand?.accepted === true && hand.outcome === "matched";
}

export function hasIdentityThresholdMetadata(hand?: RecognitionHand | null): boolean {
  return Boolean(
    hand
    && typeof hand.threshold === "number"
    && Number.isFinite(hand.threshold)
    && hand.thresholdSource
    && hand.calibrationStatus,
  );
}

export function isFailClosedIdentity(hand?: RecognitionHand | null): boolean {
  return isAcceptedIdentity(hand) && hasIdentityThresholdMetadata(hand);
}

export interface EnrollmentSample {
  id: string;
  captureId?: string;
  previewUrl?: string;
  roiUrl?: string;
  originalUrl?: string;
  quality?: Record<string, number | string | boolean>;
  geometry?: Record<string, number | string | boolean | unknown[]>;
}

export interface EnrollmentSession {
  id: string;
  status?: string;
  phase?: string;
  guide?: string;
  mode?: "self_service" | "assisted" | string;
  reviewActionsEnabled?: boolean;
  personId?: string;
  displayName?: string;
  palmId?: string;
  palmSide?: "palm" | "left" | "right" | string;
  countdownRemaining?: number;
  detectionBoxes?: Array<{index: number; bboxXyxy?: [number, number, number, number]}>;
  samples: EnrollmentSample[];
  maxSamples: number;
  minSamples: number;
  previewUrl?: string;
  roiUrl?: string;
  quality?: Record<string, number | string | boolean>;
  geometry?: Record<string, number | string | boolean | unknown[]>;
  rejections?: Record<string, number>;
  lastError?: string;
  actualResolution?: string;
}

export interface TemplateItem {
  id: string;
  palmId?: string;
  personId?: string;
  displayName?: string;
  userName: string;
  palmSide?: "palm" | "left" | "right" | string;
  samples?: number;
  modelId?: string;
  updatedAt?: string;
}

export interface ComparisonRequest {
  modelIds: string[];
  datasetId: string;
  maxIdentities: number;
}

export type ComparisonMetricValue = number | string | boolean | null;

export interface ComparisonRow {
  modelId: string;
  displayName: string;
  status: string;
  reason?: string;
  metrics: Record<string, ComparisonMetricValue>;
}

export interface ComparisonTask {
  id: string;
  status: "queued" | "running" | "completed" | "failed" | "cancelled" | string;
  progress: number;
  message?: string;
  datasetId?: string;
  rows: ComparisonRow[];
  reportUrl?: string;
}

export interface EvaluationRequest extends RecognitionConfig {
  datasetId: string;
  spectrum: string;
  maxIdentities: number;
}

export interface EvaluationTask {
  id: string;
  status: "queued" | "running" | "completed" | "failed" | string;
  progress: number;
  message?: string;
  metrics: Record<string, number | string>;
  performance: {
    pureModelP50Ms?: number;
    pipelineP50Ms?: number;
    [key: string]: number | undefined;
  };
  reportUrl?: string;
}

export interface HealthStatus {
  status: "ok" | "warning" | "error" | "unknown" | string;
  message?: string;
  transportReady?: boolean;
  runtimeImportable?: boolean;
  modelReady?: boolean;
  runnableModelIds?: string[];
}

export interface SystemItem {
  id?: string;
  title: string;
  status?: string;
  description?: string;
  fields?: Record<string, string | number | boolean | undefined>;
}

export interface SystemStatus {
  summary: Record<string, string | number | boolean | undefined>;
  models: SystemItem[];
  datasets: SystemItem[];
  cameras: SystemItem[];
}
