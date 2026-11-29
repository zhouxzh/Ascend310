import type {
  BackendId,
  BootstrapData,
  CandidateInventoryData,
  CandidateOption,
  CandidateRunResult,
  CandidateRuntimeOption,
  CameraDevice,
  DatasetOption,
  DetectorOption,
  EnrollmentSession,
  EvaluationRequest,
  EvaluationTask,
  HealthStatus,
  MatchItem,
  ModelArtifact,
  ModelInventoryData,
  ModelInventoryItem,
  ModelOption,
  PrecisionId,
  RecognitionConfig,
  RecognitionResult,
  SystemItem,
  SystemStatus,
  TemplateItem,
} from "./types";

type JsonRecord = Record<string, unknown>;

export class ApiError extends Error {
  readonly status: number;
  readonly code?: string;
  readonly inventoryEndpoint?: string;

  constructor(message: string, status = 0, details: { code?: string; inventoryEndpoint?: string } = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = details.code;
    this.inventoryEndpoint = details.inventoryEndpoint;
  }
}

export interface CameraFrameResult {
  url: string;
  captureResolution?: string;
  previewResolution?: string;
}

const asRecord = (value: unknown): JsonRecord =>
  value && typeof value === "object" && !Array.isArray(value) ? (value as JsonRecord) : {};

const asArray = (value: unknown): unknown[] => (Array.isArray(value) ? value : []);

const stringValue = (value: unknown, fallback = ""): string =>
  typeof value === "string" || typeof value === "number" ? String(value) : fallback;

const numberValue = (value: unknown, fallback = 0): number => {
  const parsed = typeof value === "number" ? value : Number(value);
  return Number.isFinite(parsed) ? parsed : fallback;
};

const boolValue = (value: unknown, fallback = false): boolean =>
  typeof value === "boolean" ? value : fallback;

const optionalBool = (value: unknown): boolean | undefined =>
  typeof value === "boolean" ? value : undefined;

const textValue = (value: unknown): string => {
  if (typeof value === "string" || typeof value === "number" || typeof value === "boolean") return String(value);
  if (value === null || value === undefined) return "";
  try {
    return JSON.stringify(value);
  } catch {
    return String(value);
  }
};

const uniqueText = (values: unknown[]): string[] =>
  Array.from(new Set(values.map(textValue).filter(Boolean)));

const normalizeArtifacts = (value: unknown): ModelArtifact[] =>
  list(asRecord({ artifacts: value }), "artifacts").map((entry, index) => {
    const fields = asRecord(entry);
    const label = stringValue(fields.name || fields.filename || fields.path || fields.kind || fields.id, `artifact-${index + 1}`);
    return { label, fields };
  });

const errorDetails = (body: unknown): { message: string; code?: string; inventoryEndpoint?: string } => {
  const error = asRecord(body);
  const detail = asRecord(error.detail);
  const message = stringValue(
    detail.message || detail.detail || error.message || error.error
      || (typeof error.detail === "string" ? error.detail : ""),
    "",
  );
  return {
    message,
    code: stringValue(detail.code || error.code) || undefined,
    inventoryEndpoint: stringValue(detail.inventory_endpoint || error.inventory_endpoint) || undefined,
  };
};

const payload = (value: unknown): JsonRecord => {
  const object = asRecord(value);
  const nested = asRecord(object.data);
  return Object.keys(nested).length ? nested : object;
};

const list = (object: JsonRecord, ...keys: string[]): unknown[] => {
  for (const key of keys) {
    const candidate = asArray(object[key]);
    if (candidate.length || Array.isArray(object[key])) return candidate;
  }
  return [];
};

const request = async <T>(path: string, init?: RequestInit): Promise<T> => {
  let response: Response;
  try {
    response = await fetch(path, {
      credentials: "same-origin",
      ...init,
      headers: {
        Accept: "application/json",
        ...(init?.body instanceof FormData ? {} : { "Content-Type": "application/json" }),
        ...init?.headers,
      },
    });
  } catch {
    throw new ApiError("无法连接工作台服务，请检查服务状态。", 0);
  }

  const text = await response.text();
  let body: unknown = {};
  try {
    body = text ? JSON.parse(text) : {};
  } catch {
    body = { message: text };
  }
  if (!response.ok) {
    const details = errorDetails(body);
    throw new ApiError(
      details.message || `请求失败（${response.status}）`,
      response.status,
      { code: details.code, inventoryEndpoint: details.inventoryEndpoint },
    );
  }
  return body as T;
};

const json = <T>(path: string, method = "GET", body?: unknown, signal?: AbortSignal): Promise<T> =>
  request<T>(path, {
    method,
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
    ...(signal ? { signal } : {}),
  });

const urlForImage = (value: unknown): string | undefined => {
  const url = stringValue(value);
  if (!url) return undefined;
  return url.startsWith("data:") || url.startsWith("/") || url.startsWith("http") ? url : undefined;
};

const normalizeModel = (value: unknown): ModelOption => {
  const item = asRecord(value);
  const id = stringValue(item.id || item.model_id, "unknown");
  const backendSource = list(item, "available_backends", "availableBackends", "backends").map(String);
  const precisionSource = list(item, "precision_options", "precisionOptions").map(String);
  const recognitionFlag = item.usable_for_recognition ?? item.usableForRecognition;
  const taskType = stringValue(item.task_type || item.taskType) || undefined;
  const sourceInfo = asRecord(item.source);
  const assetStatus = asRecord(item.asset_status);
  return {
    id,
    displayName: stringValue(item.display_name || item.displayName || item.name, id),
    license: stringValue(item.license || asRecord(item.license).spdx) || undefined,
    source: stringValue(item.source_url || sourceInfo.url || item.source) || undefined,
    revision: stringValue(item.source_revision || sourceInfo.revision || item.revision) || undefined,
    // Fail closed: an omitted backend/precision claim remains unavailable
    // instead of being upgraded to an NPU production model in the browser.
    availableBackends: backendSource.includes("npu") ? ["npu"] as BackendId[] : [],
    precisionOptions: precisionSource.includes("mixed_fp16") ? ["mixed_fp16"] as PrecisionId[] : [],
    conversionOnly: boolValue(item.conversion_only || item.conversionOnly),
    usableForRecognition: recognitionFlag === true,
    status: textValue(item.status) || undefined,
    taskType: taskType as ModelOption["taskType"],
    modality: stringValue(item.modality) || undefined,
    featureDim: item.feature_dim === undefined ? undefined : numberValue(item.feature_dim),
    trainingDomains: list(item, "training_domains", "trainingDomains").map(String),
    weightStatus: stringValue(item.weight_status) || undefined,
    npuStatus: stringValue(item.npu_status) || undefined,
    eligibilityReason: stringValue(item.eligibility_reason) || undefined,
    threshold: item.threshold === undefined ? undefined : numberValue(item.threshold),
    manualTestPending: boolValue(item.manual_test_pending),
    admissionStatus: stringValue(item.admission_status) || undefined,
    admissionReasons: uniqueText([
      ...list(item, "admission_reasons"),
      item.eligibility_reason,
      ...list(assetStatus, "reasons"),
    ]),
    productionEnabled: optionalBool(item.production_enabled),
    productionListed: optionalBool(item.production_listed),
    comparisonScope: stringValue(item.comparison_scope) || undefined,
    conversion: asRecord(item.conversion),
    artifacts: normalizeArtifacts(item.artifacts || asRecord(item.weights).artifacts),
    assetStatus: Object.keys(assetStatus).length ? assetStatus : undefined,
  };
};

const normalizeDetector = (value: unknown): DetectorOption => {
  const item = asRecord(value);
  const sourceInfo = asRecord(item.source);
  const geometry = stringValue(item.geometry);
  if (geometry !== "palm_letterbox") {
    throw new Error(`不支持的检测器输入几何：${geometry || "missing"}`);
  }
  return {
    id: stringValue(item.id, "unknown"),
    displayName: stringValue(item.display_name || item.displayName, "未命名检测模型"),
    family: stringValue(item.family),
    geometry,
    status: stringValue(item.status),
    catalogStatus: stringValue(item.catalog_status) || undefined,
    available: boolValue(item.available),
    runnable: optionalBool(item.runnable),
    reason: stringValue(item.reason) || undefined,
    source: stringValue(sourceInfo.url || item.source) || undefined,
    revision: stringValue(sourceInfo.revision || item.revision) || undefined,
    license: stringValue(item.license || asRecord(item.license).spdx) || undefined,
    artifacts: normalizeArtifacts(item.artifacts),
    inputShape: list(item, "input_shape").map(numberValue),
    scoreThreshold: item.score_threshold === undefined ? undefined : numberValue(item.score_threshold),
    notice: stringValue(item.notice) || undefined,
    taskMap: item.task_mAP50_95 === undefined ? undefined : numberValue(item.task_mAP50_95),
    rawNumericalGateOk: item.raw_numerical_gate_ok === undefined
      ? undefined : boolValue(item.raw_numerical_gate_ok),
  };
};

const normalizeCandidate = (value: unknown): CandidateOption => {
  const item = asRecord(value);
  const metrics = asRecord(item.metrics);
  const performance = asRecord(item.performance);
  const sourceInfo = asRecord(item.source);
  return {
    id: stringValue(item.id || item.candidate_id || item.model_id, "unknown"),
    displayName: stringValue(item.display_name || item.displayName || item.name, "未命名候选"),
    source: stringValue(sourceInfo.url || item.source) || undefined,
    revision: stringValue(sourceInfo.revision || item.revision) || undefined,
    taskType: (stringValue(item.task_type || item.taskType, "embedding") as CandidateOption["taskType"]),
    modality: stringValue(item.modality) || undefined,
    license: stringValue(item.license || item.weight_license || asRecord(item.license).spdx) || undefined,
    comparisonScope: stringValue(item.comparison_scope) || undefined,
    admissionStatus: stringValue(item.admission_status) || undefined,
    admissionReasons: uniqueText([
      ...list(item, "admission_reasons"),
      item.eligibility_reason,
    ]),
    productionEnabled: optionalBool(item.production_enabled),
    productionListed: optionalBool(item.production_listed),
    conversion: asRecord(item.conversion),
    artifacts: normalizeArtifacts(item.artifacts || asRecord(item.weights).artifacts),
    weightStatus: stringValue(item.weight_status) || undefined,
    weightSha256: stringValue(item.weight_sha256) || undefined,
    exportStatus: stringValue(item.export_status) || undefined,
    omStatus: stringValue(item.om_status) || undefined,
    boardNpuStatus: stringValue(item.board_npu_status) || undefined,
    onnxSha256: stringValue(item.onnx_sha256) || undefined,
    onnxBytes: item.onnx_bytes === undefined ? undefined : numberValue(item.onnx_bytes),
    npuStatus: stringValue(item.npu_status) || undefined,
    metricsStatus: stringValue(item.metrics_status) || undefined,
    usableForRecognition: item.usable_for_recognition === undefined ? undefined : boolValue(item.usable_for_recognition),
    eligibilityReason: stringValue(item.eligibility_reason) || undefined,
    reproducible: item.reproducible === undefined ? undefined : boolValue(item.reproducible),
    reproducibilityReason: stringValue(item.reproducibility_reason) || undefined,
    trainingDomains: list(item, "training_domains", "trainingDomains").map(String),
    metrics: Object.fromEntries(Object.entries(metrics).map(([key, metric]) => [key, metric === null ? null : typeof metric === "number" ? metric : stringValue(metric)])),
    performance: Object.fromEntries(Object.entries(performance).map(([key, metric]) => [key, metric === null ? null : typeof metric === "number" ? metric : stringValue(metric)])),
    naReasons: Object.fromEntries(Object.entries(asRecord(item.na_reasons)).map(([key, reason]) => [key, stringValue(reason)])),
    manualTestPending: boolValue(item.manual_test_pending),
    diagnosticStatus: stringValue(item.diagnostic_status) || undefined,
    diagnosticBlockingCategories: list(item, "diagnostic_blocking_categories").map(String),
  };
};

const normalizeCandidateRuntime = (value: unknown): CandidateRuntimeOption => {
  const item = asRecord(value);
  const inputShape = item.input_shape;
  const normalizedShape = Array.isArray(inputShape)
    ? inputShape.map((shape) => Array.isArray(shape) ? shape.map((dimension) => numberValue(dimension)) : numberValue(shape))
    : [];
  return {
    id: stringValue(item.id || item.candidate_id, "unknown"),
    displayName: stringValue(item.display_name || item.displayName || item.name, "未命名候选"),
    taskType: stringValue(item.task_type || item.taskType, "unknown"),
    modality: stringValue(item.modality) || undefined,
    inputKind: stringValue(item.input_kind || item.inputKind),
    inputContract: textValue(item.input_contract || item.inputContract) || undefined,
    inputShape: normalizedShape as CandidateRuntimeOption["inputShape"],
    outputKind: stringValue(item.output_kind || item.outputKind),
    omPath: stringValue(item.om_path || item.omPath),
    bytes: numberValue(item.bytes),
    sha256: stringValue(item.sha256),
    available: boolValue(item.available),
    reason: stringValue(item.reason) || undefined,
    artifacts: normalizeArtifacts(item.artifacts),
  };
};

const normalizeModelInventoryItem = (value: unknown): ModelInventoryItem => {
  const item = asRecord(value);
  const id = stringValue(item.id || item.model_id || item.candidate_id, "unknown");
  const runnable = boolValue(item.runnable);
  const available = boolValue(item.available);
  const reasons = uniqueText([
    ...list(item, "reasons", "admission_reasons"),
    item.reason,
    item.eligibility_reason,
  ]);
  const membershipSource = item.manifest_membership ?? item.manifestMembership;
  const manifestMembership = Array.isArray(membershipSource)
    ? membershipSource.map(textValue).filter(Boolean)
    : [textValue(membershipSource)].filter(Boolean);
  return {
    id,
    displayName: stringValue(item.display_name || item.displayName || item.name, id),
    category: stringValue(item.category, "uncategorized"),
    taskType: stringValue(item.task_type || item.taskType, "unknown"),
    modality: stringValue(item.modality) || undefined,
    inputKind: stringValue(item.input_kind || item.inputKind) || undefined,
    inputContract: textValue(item.input_contract || item.inputContract) || undefined,
    outputKind: stringValue(item.output_kind || item.outputKind) || undefined,
    backend: stringValue(item.backend) || undefined,
    precision: stringValue(item.precision) || undefined,
    source: stringValue(item.source || asRecord(item.source).url) || undefined,
    revision: stringValue(item.revision || asRecord(item.source).revision) || undefined,
    license: stringValue(item.license || asRecord(item.license).spdx) || undefined,
    productionAdmitted: boolValue(item.production_admitted ?? item.productionAdmitted),
    manualTestPending: boolValue(item.manual_test_pending ?? item.manualTestPending),
    executionScope: stringValue(item.execution_scope || item.executionScope, "inventory_only"),
    available,
    runnable,
    reasons,
    artifacts: normalizeArtifacts(item.artifacts),
    manifestMembership: manifestMembership.length ? manifestMembership : ["未声明"],
    status: stringValue(item.status) || (runnable ? "runnable" : available ? "available" : "unavailable"),
    admissionStatus: stringValue(item.admission_status) || undefined,
    comparisonScope: stringValue(item.comparison_scope) || undefined,
    conversion: asRecord(item.conversion),
  };
};

const normalizeModelInventory = (value: unknown): ModelInventoryData => {
  const item = payload(value);
  const counts = asRecord(item.counts);
  return {
    items: list(item, "items", "models").map(normalizeModelInventoryItem),
    releaseProfile: stringValue(item.release_profile || item.releaseProfile) || undefined,
    releaseId: stringValue(item.release_id || item.releaseId) || undefined,
    manualTestModelIds: list(item, "manual_test_model_ids").map(String),
    archivedCandidateIds: list(item, "archived_candidate_ids").map(String),
    archivedCount: numberValue(item.archived_count),
    counts: Object.keys(counts).length ? {
      total: numberValue(counts.total),
      categories: Object.fromEntries(Object.entries(asRecord(counts.categories)).map(([key, count]) => [key, numberValue(count)])),
      manifestMembership: Object.fromEntries(Object.entries(asRecord(counts.manifest_membership)).map(([key, count]) => [key, numberValue(count)])),
      executionScope: Object.fromEntries(Object.entries(asRecord(counts.execution_scope)).map(([key, count]) => [key, numberValue(count)])),
      taskTypes: Object.fromEntries(Object.entries(asRecord(counts.task_types)).map(([key, count]) => [key, numberValue(count)])),
      available: numberValue(counts.available),
      runnable: numberValue(counts.runnable),
    } : undefined,
    testExecutionEnabled: item.test_execution_enabled === undefined ? undefined : boolValue(item.test_execution_enabled),
    testEndpoint: stringValue(item.test_endpoint) || undefined,
  };
};

const normalizeCandidateInventory = (value: unknown): CandidateInventoryData => {
  const item = payload(value);
  return {
    items: list(item, "items", "candidates").map(normalizeCandidate),
    activeCandidateIds: list(item, "active_candidate_ids").map(String),
    archivedCandidateIds: list(item, "archived_candidate_ids").map(String),
    archivedCount: numberValue(item.archived_count),
    releaseProfile: stringValue(item.release_profile) || undefined,
    manualTestModelIds: list(item, "manual_test_model_ids").map(String),
  };
};

const normalizeCandidateRun = (value: unknown): CandidateRunResult => {
  const outer = payload(value);
  const item = { ...outer, ...asRecord(outer.result) };
  const knownKeys = new Set([
    "candidate_id", "display_name", "task_type", "modality", "backend", "precision", "tier",
    "om_path", "om_bytes", "om_sha256", "input_shapes", "output_shapes", "output_dtypes",
    "output_finite", "inference_ms", "total_ms", "top_k", "theta", "embedding_dim",
    "embedding_l2_norm", "embedding_dims", "cosine_similarity", "data", "result",
  ]);
  const topK = list(item, "top_k").map((entry) => {
    const top = asRecord(entry);
    return { classId: numberValue(top.class_id || top.classId), logit: numberValue(top.logit) };
  });
  return {
    candidateId: stringValue(item.candidate_id || item.candidateId),
    displayName: stringValue(item.display_name || item.displayName),
    taskType: stringValue(item.task_type || item.taskType),
    modality: stringValue(item.modality) || undefined,
    backend: "npu",
    precision: "mixed_fp16",
    tier: stringValue(item.tier) || undefined,
    omPath: stringValue(item.om_path || item.omPath),
    omBytes: numberValue(item.om_bytes || item.omBytes),
    omSha256: stringValue(item.om_sha256 || item.omSha256),
    inputShapes: list(item, "input_shapes").map((shape) => Array.isArray(shape) ? shape.map(numberValue) : []),
    outputShapes: list(item, "output_shapes").map((shape) => Array.isArray(shape) ? shape.map(numberValue) : []),
    outputDtypes: list(item, "output_dtypes").map(String),
    outputFinite: boolValue(item.output_finite ?? item.outputFinite),
    inferenceMs: numberValue(item.inference_ms ?? item.inferenceMs),
    totalMs: numberValue(item.total_ms ?? item.totalMs),
    topK: topK.length ? topK : undefined,
    theta: list(item, "theta").map(numberValue),
    embeddingDim: item.embedding_dim === undefined ? undefined : numberValue(item.embedding_dim),
    embeddingL2Norm: item.embedding_l2_norm === undefined ? undefined : numberValue(item.embedding_l2_norm),
    embeddingDims: list(item, "embedding_dims").map(numberValue),
    cosineSimilarity: item.cosine_similarity === undefined ? undefined : numberValue(item.cosine_similarity),
    additionalFields: Object.fromEntries(Object.entries(item).filter(([key]) => !knownKeys.has(key))),
  };
};

const normalizeDataset = (value: unknown): DatasetOption => {
  const item = asRecord(value);
  const id = stringValue(item.id || item.dataset_id, "unknown");
  return {
    id,
    displayName: stringValue(item.display_name || item.displayName || item.name, id),
    status: stringValue(item.status) || undefined,
    description: stringValue(item.description || item.reason) || undefined,
  };
};

const normalizeCamera = (value: unknown): CameraDevice => {
  const item = asRecord(value);
  const resolutions = list(item, "resolutions", "available_resolutions").map(String);
  return {
    device: stringValue(item.device || item.path || item.id),
    name: stringValue(item.name || item.label || item.device, "V4L2 摄像头"),
    resolutions: resolutions.length ? resolutions : ["1280x720", "1920x1080", "640x480"],
    state: stringValue(item.state || item.status) || undefined,
    physicalId: stringValue(item.physical_id) || undefined,
    aliases: list(item, "aliases").map(String),
    actualResolution: stringValue(item.actual_resolution) || undefined,
    frameFormat: stringValue(item.frame_format) || undefined,
  };
};

const normalizeRecognitionHand = (value: unknown): RecognitionResult["hands"][number] => {
  const item = payload(value);
  const matches = list(item, "matches", "top_k").map((entry): MatchItem => {
    const match = asRecord(entry);
    return {
      palmId: stringValue(match.palm_id || match.user_id || match.id) || undefined,
      personId: stringValue(match.person_id) || undefined,
      displayName: stringValue(match.display_name || match.user_name || match.name) || undefined,
      userId: stringValue(match.palm_id || match.user_id || match.id) || undefined,
      userName: stringValue(match.display_name || match.user_name || match.name, "未知模板"),
      palmSide: stringValue(match.palm_side) || undefined,
      score: numberValue(match.score),
      samples: numberValue(match.samples, 0) || undefined,
    };
  });
  const timingSource = asRecord(item.timing);
  const qualitySource = asRecord(item.quality);
  const calibration = asRecord(item.calibration);
  const palmGate = asRecord(item.palm_gate);
  const decision = asRecord(item.decision);
  const templateSummary = asRecord(item.template_summary);
  return {
    accepted: item.accepted === undefined ? undefined : item.accepted === null ? null : boolValue(item.accepted),
    outcome: stringValue(item.outcome) || undefined,
    score: item.score === undefined ? undefined : numberValue(item.score),
    palmId: stringValue(item.palm_id || item.user_id) || undefined,
    personId: stringValue(item.person_id) || undefined,
    displayName: stringValue(item.display_name || item.user_name || item.userName) || undefined,
    userName: stringValue(item.display_name || item.user_name || item.userName) || undefined,
    palmSide: stringValue(item.palm_side) || undefined,
    status: stringValue(item.status || item.message, "等待识别"),
    previewUrl: urlForImage(item.preview_url || item.preview),
    roiUrl: urlForImage(item.roi_url || item.roi),
    quality: qualitySource as RecognitionResult["hands"][number]["quality"],
    geometry: asRecord(item.geometry) as RecognitionResult["hands"][number]["geometry"],
    index: numberValue(item.index),
    bboxXyxy: Array.isArray(item.bbox_xyxy) && item.bbox_xyxy.length === 4
      ? item.bbox_xyxy.map(numberValue) as [number, number, number, number] : undefined,
    detectionScore: item.detection_score === null || item.detection_score === undefined ? undefined : numberValue(item.detection_score),
    roiPipelineId: stringValue(item.roi_pipeline_id) || undefined,
    templateSummary: Object.keys(templateSummary).length ? {
      palmCount: numberValue(templateSummary.palm_count),
      personCount: numberValue(templateSummary.person_count),
      sampleCount: numberValue(templateSummary.sample_count),
      roiPipelineId: stringValue(templateSummary.roi_pipeline_id) || undefined,
    } : undefined,
    calibrationReady: calibration.ready === undefined ? undefined : boolValue(calibration.ready),
    calibrationMode: stringValue(calibration.mode) || undefined,
    calibrationThreshold: calibration.threshold === undefined ? undefined : numberValue(calibration.threshold),
    palmGate: Object.keys(palmGate).length ? {
      modelId: stringValue(palmGate.model_id, "palm_gate"),
      palmProbability: numberValue(palmGate.palm_probability),
      rejectProbability: numberValue(palmGate.reject_probability),
      threshold: numberValue(palmGate.threshold),
      passed: boolValue(palmGate.passed),
    } : undefined,
    decision: Object.keys(decision).length ? {
      identityScore: numberValue(decision.identity_score),
      palmProbability: decision.palm_probability === null || decision.palm_probability === undefined
        ? undefined : numberValue(decision.palm_probability),
      fusedScore: decision.fused_score === null || decision.fused_score === undefined
        ? undefined : numberValue(decision.fused_score),
      threshold: numberValue(decision.threshold),
      identityWeight: numberValue(decision.identity_weight),
      palmWeight: numberValue(decision.palm_weight),
    } : undefined,
    matches,
    timing: Object.fromEntries(
      Object.entries(timingSource).map(([key, timing]) => [key, numberValue(timing)]),
    ),
  };
};

const normalizeRecognition = (value: unknown): RecognitionResult => {
  const item = payload(value);
  return {
    status: stringValue(item.status),
    detectorId: stringValue(item.detector_id) || undefined,
    captureResolution: stringValue(item.capture_resolution) || undefined,
    previewResolution: stringValue(item.preview_resolution) || undefined,
    detectionCount: numberValue(item.detection_count),
    hands: list(item, "hands").map(normalizeRecognitionHand),
    previewUrl: urlForImage(item.preview_url),
    roiPipelineId: stringValue(item.roi_pipeline_id) || undefined,
    timing: Object.fromEntries(Object.entries(asRecord(item.timing)).map(([key, timing]) => [key, numberValue(timing)])),
  };
};

const normalizeSession = (value: unknown): EnrollmentSession => {
  const item = payload(value);
  const sampleSource = list(item, "samples", "sample_urls");
  return {
    id: stringValue(item.id || item.session_id),
    status: stringValue(item.status || item.message) || undefined,
    phase: stringValue(item.phase) || undefined,
    guide: stringValue(item.guide || item.status || item.message) || undefined,
    mode: stringValue(item.mode) || undefined,
    reviewActionsEnabled: boolValue(item.review_actions_enabled || item.reviewActionsEnabled),
    personId: stringValue(item.person_id) || undefined,
    displayName: stringValue(item.display_name) || undefined,
    palmId: stringValue(item.palm_id) || undefined,
    palmSide: stringValue(item.palm_side) || undefined,
    countdownRemaining: numberValue(item.countdown_remaining),
    detectionBoxes: list(item, "detection_boxes").map((entry) => {
      const box = asRecord(entry);
      return {index: numberValue(box.index), bboxXyxy: Array.isArray(box.bbox_xyxy) && box.bbox_xyxy.length === 4
        ? box.bbox_xyxy.map(numberValue) as [number, number, number, number] : undefined};
    }),
    samples: sampleSource.map((sample, index) => {
      const record = asRecord(sample);
      return {
        id: stringValue(record.id || record.sample_id, String(index)),
        captureId: stringValue(record.capture_id) || undefined,
        previewUrl: urlForImage(record.preview_url || record.preview),
        roiUrl: urlForImage(record.roi_url || record.roi),
        originalUrl: urlForImage(record.original_url),
        quality: asRecord(record.quality) as EnrollmentSession["quality"],
        geometry: asRecord(record.geometry) as EnrollmentSession["geometry"],
      };
    }),
    maxSamples: numberValue(item.max_samples || item.maxSamples, 5),
    minSamples: numberValue(item.min_samples || item.minSamples, 3),
    previewUrl: urlForImage(item.preview_url || item.preview),
    roiUrl: urlForImage(item.roi_url || item.roi),
    quality: asRecord(item.quality) as EnrollmentSession["quality"],
    geometry: asRecord(item.geometry) as EnrollmentSession["geometry"],
    rejections: Object.fromEntries(Object.entries(asRecord(item.rejections)).map(([key, count]) => [key, numberValue(count)])),
    lastError: stringValue(item.last_error) || undefined,
    actualResolution: stringValue(item.actual_resolution) || undefined,
  };
};

const normalizeTemplates = (value: unknown): TemplateItem[] => {
  const item = payload(value);
  return list(item, "items", "templates", "users").map((entry): TemplateItem => {
    const template = asRecord(entry);
    return {
      id: stringValue(template.id || template.palm_id || template.user_id),
      palmId: stringValue(template.palm_id || template.id || template.user_id) || undefined,
      personId: stringValue(template.person_id) || undefined,
      displayName: stringValue(template.display_name || template.user_name || template.name) || undefined,
      userName: stringValue(template.display_name || template.user_name || template.name, "未命名"),
      palmSide: stringValue(template.palm_side) || undefined,
      samples: numberValue(template.samples, 0) || undefined,
      modelId: stringValue(template.model_id) || undefined,
      updatedAt: stringValue(template.updated_at || template.updatedAt) || undefined,
    };
  });
};

const normalizeEvaluation = (value: unknown): EvaluationTask => {
  const item = payload(value);
  const performanceSource = asRecord(item.performance);
  const metrics = asRecord(item.metrics);
  const pureModel = asRecord(performanceSource.pure_model);
  const pipeline = asRecord(performanceSource.pipeline);
  return {
    id: stringValue(item.id || item.evaluation_id),
    status: stringValue(item.status, "queued"),
    progress: Math.min(1, Math.max(0, numberValue(item.progress, 0))),
    message: stringValue(item.message || item.detail) || undefined,
    metrics: Object.fromEntries(
      Object.entries(metrics).map(([key, metric]) => [key, typeof metric === "number" ? metric : stringValue(metric)]),
    ),
    performance: {
      pureModelP50Ms: numberValue(performanceSource.pure_model_p50_ms || pureModel.p50_ms, 0) || undefined,
      pipelineP50Ms: numberValue(performanceSource.pipeline_p50_ms || pipeline.p50_ms, 0) || undefined,
    },
    reportUrl: urlForImage(item.report_url) || (stringValue(item.report_path) ? `/api/evaluations/${encodeURIComponent(stringValue(item.id || item.evaluation_id))}/report` : undefined),
  };
};

const normalizeSystemItem = (value: unknown): SystemItem => {
  const item = asRecord(value);
  const nestedFields = asRecord(item.fields);
  const sourceEntries = Object.keys(nestedFields).length
    ? Object.entries(nestedFields)
    : Object.entries(item).filter(([key]) => !["id", "title", "name", "display_name", "status", "description", "reason", "fields"].includes(key));
  const fields = Object.fromEntries(
    sourceEntries.map(([key, fieldValue]) => [
      key,
      fieldValue && typeof fieldValue === "object" ? JSON.stringify(fieldValue) : fieldValue,
    ]),
  ) as SystemItem["fields"];
  return {
    id: stringValue(item.id || item.device || item.path) || undefined,
    title: stringValue(item.title || item.display_name || item.name || item.id || item.device, "未命名项目"),
    status: stringValue(item.status) || undefined,
    description: stringValue(item.description || item.reason || item.state) || undefined,
    fields,
  };
};

export const api = {
  async bootstrap(): Promise<BootstrapData> {
    const item = payload(await json<unknown>("/api/bootstrap"));
    const defaults = asRecord(item.defaults);
    return {
      appVersion: stringValue(item.app_version || item.version) || undefined,
      releaseId: stringValue(item.release_id) || undefined,
      releaseProfile: stringValue(item.release_profile) || undefined,
      models: list(item, "models").map(normalizeModel),
      detectors: list(item, "detectors").map(normalizeDetector),
      datasets: list(item, "datasets").map(normalizeDataset),
      candidates: list(item, "candidates").map(normalizeCandidate),
      manualTestPendingModelIds: list(item, "manual_test_pending_model_ids").map(String),
      modelInventory: list(item, "model_inventory").map(normalizeModelInventoryItem),
      defaults: {
        modelId: stringValue(defaults.model_id || defaults.modelId),
        detectorId: stringValue(defaults.detector_id || defaults.detectorId),
        palmGateId: stringValue(defaults.palm_gate_id || defaults.palmGateId),
        backend: "npu",
        precision: stringValue(defaults.precision, "mixed_fp16") as PrecisionId,
        threshold: numberValue(defaults.threshold, 0.75),
        cameraResolution: stringValue(defaults.camera_resolution || defaults.cameraResolution, "1280x720"),
      },
    };
  },

  async health(): Promise<HealthStatus> {
    const item = payload(await json<unknown>("/api/health"));
    return {
      status: stringValue(item.status, "unknown"),
      message: stringValue(item.message || item.detail) || undefined,
      releaseProfile: stringValue(item.release_profile) || undefined,
      transportReady: item.transport_ready === undefined ? undefined : boolValue(item.transport_ready),
      runtimeImportable: item.runtime_importable === undefined ? undefined : boolValue(item.runtime_importable),
      modelReady: item.model_ready === undefined ? undefined : boolValue(item.model_ready),
      admittedModelIds: list(item, "admitted_model_ids").map(String),
    };
  },

  async cameras(): Promise<CameraDevice[]> {
    const item = payload(await json<unknown>("/api/cameras"));
    return list(item, "items", "cameras", "devices").map(normalizeCamera).filter((camera) => Boolean(camera.device));
  },

  cameraFrameUrl(device: string, resolution: string, session?: string): string {
    const query = new URLSearchParams({
      resolution,
      // The preview is deliberately smaller than the capture mode.  The
      // server still captures at the selected mode (including 1920x1080),
      // but avoids pushing a multi-megapixel JPEG through the touch browser.
      preview: "true",
      max_width: "960",
      quality: "72",
      t: String(Date.now()),
    });
    if (session) query.set("session", session);
    return `/api/cameras/${encodeURIComponent(device)}/frame?${query.toString()}`;
  },

  async fetchCameraFrame(
    device: string,
    resolution: string,
    signal?: AbortSignal,
    session?: string,
  ): Promise<CameraFrameResult> {
    const response = await fetch(api.cameraFrameUrl(device, resolution, session), {
      method: "GET",
      credentials: "same-origin",
      cache: "no-store",
      signal,
    });
    if (!response.ok) {
      let detail = `摄像头请求失败（${response.status}）`;
      try {
        const body = (await response.json()) as Record<string, unknown>;
        if (typeof body.detail === "string") detail = body.detail;
      } catch {
        // Keep the status fallback when the board returned a non-JSON error.
      }
      throw new ApiError(detail, response.status);
    }
    const blob = await response.blob();
    return {
      url: URL.createObjectURL(blob),
      captureResolution: response.headers.get("X-Capture-Resolution") || undefined,
      previewResolution: response.headers.get("X-Preview-Resolution") || undefined,
    };
  },

  async recognize(file: File, config: RecognitionConfig, signal?: AbortSignal): Promise<RecognitionResult> {
    const form = new FormData();
    form.append("image", file, file.name || "palm-image.png");
    form.append("model_id", config.modelId);
    form.append("detector_id", config.detectorId);
    form.append("palm_gate_id", config.palmGateId);
    form.append("backend", config.backend);
    form.append("precision", config.precision);
    form.append("threshold", String(config.threshold));
    form.append("assume_roi", String(config.assumeRoi));
    return normalizeRecognition(await request<unknown>("/api/recognitions", { method: "POST", body: form, signal }));
  },

  async detectCamera(device: string, resolution: string, detectorId: string, session?: string, signal?: AbortSignal): Promise<RecognitionResult> {
    const query = new URLSearchParams();
    if (session) query.set("session", session);
    const suffix = query.size ? `?${query.toString()}` : "";
    return normalizeRecognition(await json<unknown>(
      `/api/cameras/${encodeURIComponent(device)}/detections${suffix}`, "POST", {
        resolution,
        detector_id: detectorId,
      }, signal,
    ));
  },

  async recognizeCamera(device: string, resolution: string, config: RecognitionConfig, session?: string, signal?: AbortSignal): Promise<RecognitionResult> {
    const query = new URLSearchParams();
    if (session) query.set("session", session);
    const suffix = query.size ? `?${query.toString()}` : "";
    return normalizeRecognition(
      await json<unknown>(`/api/cameras/${encodeURIComponent(device)}/recognitions${suffix}`, "POST", {
        model_id: config.modelId,
        detector_id: config.detectorId,
        palm_gate_id: config.palmGateId,
        backend: config.backend,
        precision: config.precision,
        threshold: config.threshold,
        // V4L2 supplies a full frame.  The server repeats this guard for
        // direct or cached clients, but send the correct contract as well.
        assume_roi: false,
        resolution,
      }, signal),
    );
  },

  async openCamera(device: string, resolution: string, session: string): Promise<void> {
    const query = new URLSearchParams({ resolution, session });
    await json<unknown>(`/api/cameras/${encodeURIComponent(device)}/open?${query.toString()}`, "POST");
  },

  async closeCamera(device: string, resolution?: string, session?: string): Promise<void> {
    const query = new URLSearchParams();
    if (resolution) query.set("resolution", resolution);
    if (session) query.set("session", session);
    const suffix = query.size ? `?${query.toString()}` : "";
    await json<unknown>(`/api/cameras/${encodeURIComponent(device)}/close${suffix}`, "POST");
  },

  async createEnrollmentSession(
    config: RecognitionConfig,
    identity: { displayName?: string; mode: "self_service" | "assisted"; palmSide: "left" | "right"; reenrollPalmId?: string },
  ): Promise<EnrollmentSession> {
    return normalizeSession(
      await json<unknown>("/api/enrollment-sessions", "POST", {
        model_id: config.modelId,
        detector_id: config.detectorId,
        backend: config.backend,
        precision: config.precision,
        // Automatic enrollment always starts from full camera frames.
        assume_roi: false,
        display_name: identity.displayName || undefined,
        mode: identity.mode,
        palm_side: identity.palmSide,
        reenroll_palm_id: identity.reenrollPalmId || undefined,
      }),
    );
  },

  async enrollmentSession(sessionId: string): Promise<EnrollmentSession> {
    return normalizeSession(await json<unknown>(`/api/enrollment-sessions/${encodeURIComponent(sessionId)}`));
  },

  async startEnrollmentAutoCapture(sessionId: string, device: string, resolution: string): Promise<EnrollmentSession> {
    return normalizeSession(
      await json<unknown>(`/api/enrollment-sessions/${encodeURIComponent(sessionId)}/auto-capture`, "POST", {
        device,
        resolution,
      }),
    );
  },

  async discardEnrollmentSample(sessionId: string, sampleId: string): Promise<EnrollmentSession> {
    return normalizeSession(
      await json<unknown>(`/api/enrollment-sessions/${encodeURIComponent(sessionId)}/samples/${encodeURIComponent(sampleId)}`, "DELETE"),
    );
  },

  async addEnrollmentSample(
    sessionId: string,
    options: { file?: File; cameraDevice?: string; resolution?: string; assumeRoi: boolean },
  ): Promise<EnrollmentSession> {
    const form = new FormData();
    if (options.file) form.append("image", options.file, options.file.name || "palm-image.png");
    form.append("source", options.file ? "upload" : "camera");
    // A camera sample must be localized.  The opt-in bypass is only for an
    // administrator-uploaded, pre-cropped ROI image.
    form.append("assume_roi", String(options.file ? options.assumeRoi : false));
    if (options.cameraDevice) form.append("camera_device", options.cameraDevice);
    if (options.resolution) form.append("resolution", options.resolution);
    return normalizeSession(
      await request<unknown>(`/api/enrollment-sessions/${encodeURIComponent(sessionId)}/samples`, {
        method: "POST",
        body: form,
      }),
    );
  },

  async commitEnrollmentSession(
    sessionId: string,
    requestBody: { personId?: string; displayName?: string; config: RecognitionConfig },
  ): Promise<EnrollmentSession> {
    return normalizeSession(
      await json<unknown>(`/api/enrollment-sessions/${encodeURIComponent(sessionId)}/commit`, "POST", {
        person_id: requestBody.personId,
        display_name: requestBody.displayName,
        model_id: requestBody.config.modelId,
        backend: requestBody.config.backend,
        precision: requestBody.config.precision,
      }),
    );
  },

  deleteEnrollmentSession(sessionId: string): Promise<void> {
    return json<void>(`/api/enrollment-sessions/${encodeURIComponent(sessionId)}`, "DELETE");
  },

  async templates(config: Partial<RecognitionConfig> = {}, signal?: AbortSignal): Promise<TemplateItem[]> {
    const query = new URLSearchParams();
    if (config.modelId) query.set("model_id", config.modelId);
    if (config.backend) query.set("backend", config.backend);
    if (config.precision) query.set("precision", config.precision);
    const suffix = query.size ? `?${query.toString()}` : "";
    return normalizeTemplates(await json<unknown>(`/api/templates${suffix}`, "GET", undefined, signal));
  },

  deleteTemplate(templateId: string, config: Partial<RecognitionConfig> = {}, signal?: AbortSignal): Promise<void> {
    const query = new URLSearchParams();
    if (config.modelId) query.set("model_id", config.modelId);
    if (config.backend) query.set("backend", config.backend);
    if (config.precision) query.set("precision", config.precision);
    const suffix = query.size ? `?${query.toString()}` : "";
    return json<void>(`/api/templates/${encodeURIComponent(templateId)}${suffix}`, "DELETE", undefined, signal);
  },

  async startEvaluation(requestBody: EvaluationRequest): Promise<EvaluationTask> {
    return normalizeEvaluation(
      await json<unknown>("/api/evaluations", "POST", {
        dataset_id: requestBody.datasetId,
        spectrum: requestBody.spectrum,
        model_id: requestBody.modelId,
        backend: requestBody.backend,
        precision: requestBody.precision,
        threshold: requestBody.threshold,
        assume_roi: requestBody.assumeRoi,
        max_identities: requestBody.maxIdentities,
      }),
    );
  },

  async evaluation(taskId: string): Promise<EvaluationTask> {
    return normalizeEvaluation(await json<unknown>(`/api/evaluations/${encodeURIComponent(taskId)}`));
  },

  evaluationReportUrl(taskId: string): string {
    return `/api/evaluations/${encodeURIComponent(taskId)}/report`;
  },

  async systemStatus(): Promise<SystemStatus> {
    const item = payload(await json<unknown>("/api/system-status"));
    return {
      summary: asRecord(item.summary) as SystemStatus["summary"],
      models: list(item, "models").map(normalizeSystemItem),
      datasets: list(item, "datasets").map(normalizeSystemItem),
      cameras: list(item, "cameras").map(normalizeSystemItem),
    };
  },

  async candidates(): Promise<CandidateOption[]> {
    return (await api.candidateInventory()).items;
  },

  async candidateInventory(): Promise<CandidateInventoryData> {
    return normalizeCandidateInventory(await json<unknown>("/api/candidates"));
  },

  async candidateRuntimes(): Promise<CandidateRuntimeOption[]> {
    const item = payload(await json<unknown>("/api/candidate-runtimes"));
    return list(item, "items", "candidates").map(normalizeCandidateRuntime);
  },

  async modelInventory(): Promise<ModelInventoryData> {
    return normalizeModelInventory(await json<unknown>("/api/model-inventory"));
  },

  async runCandidate(candidateId: string, image: File, referenceImage?: File): Promise<CandidateRunResult> {
    const form = new FormData();
    form.append("candidate_id", candidateId);
    form.append("image", image, image.name || "candidate-image.png");
    if (referenceImage) form.append("reference_image", referenceImage, referenceImage.name || "candidate-reference.png");
    return normalizeCandidateRun(await request<unknown>("/api/test/candidate-runs", { method: "POST", body: form }));
  },

};
