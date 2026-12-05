import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import test from "node:test";
import ts from "typescript";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const [app, styles, api, types, ui, imageStage] = await Promise.all([
  readFile(join(root, "src", "App.tsx"), "utf8"),
  readFile(join(root, "src", "styles.css"), "utf8"),
  readFile(join(root, "src", "lib", "api.ts"), "utf8"),
  readFile(join(root, "src", "lib", "types.ts"), "utf8"),
  readFile(join(root, "src", "components", "ui.tsx"), "utf8"),
  readFile(join(root, "src", "components", "ImageStage.tsx"), "utf8"),
]);
const compiledTypes = ts.transpileModule(types, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2020 },
}).outputText;
const typesModule = await import(`data:text/javascript;base64,${Buffer.from(compiledTypes).toString("base64")}`);

test("four task pages and primary API actions are present", () => {
  for (const label of ["实时识别", "掌纹注册", "模型测试", "系统状态"]) assert.match(app, new RegExp(label));
  for (const route of ["/api/bootstrap", "/api/candidates", "/api/model-inventory", "/api/comparisons", "/api/test/candidate-runs", "/api/recognitions", "/api/enrollment-sessions", "/api/evaluations", "/api/system-status"]) assert.match(api, new RegExp(route.replaceAll("/", "\\/")));
});

test("template deletion uses an in-page confirmation instead of a native dialog", () => {
  assert.doesNotMatch(app, /window\.confirm/);
  assert.match(app, /template-delete-confirm/);
  assert.match(app, /确认删除/);
  assert.match(app, /api\.deleteTemplate\(item\.id, config, controller\.signal\)/);
});

test("model entry is NPU-only and uses task, runnable, and file state", () => {
  assert.doesNotMatch(app, /label="计算后端"/);
  assert.doesNotMatch(app, /currentProfile|ReleaseProfile|releaseProfile/);
  assert.doesNotMatch(app, /productionEnabled|manualTestPending|productionAdmitted/);
  assert.doesNotMatch(app, /ARM CPU/);
  assert.match(app, /model\.usableForRecognition !== true/);
  assert.match(app, /model\.taskType && model\.taskType !== "embedding"/);
  assert.match(app, /inventoryItem\.taskType !== "embedding"/);
  assert.match(app, /inventoryItem\.runnable/);
  assert.match(app, /inventoryItem\.fileReady/);
  assert.match(app, /detector\.runnable === true && detector\.fileReady/);
  assert.match(api, /fileReady: boolValue\(item\.file_present/);
  assert.match(api, /backendSource\.includes\("npu"\) \? \["npu"\] as BackendId\[\] : \[\]/);
  assert.match(api, /precisionSource\.includes\("mixed_fp16"\)/);
  assert.match(api, /usableForRecognition: recognitionFlag === true/);
  assert.match(api, /fields\.file_present === true \|\| fields\.exists === true/);
  assert.match(app, /availableBackends\.includes\("npu"\)/);
});

test("model comparison selects runnable embeddings, polls progress, renders rows, and exposes the report", () => {
  assert.match(app, /function ComparisonPanel/);
  assert.match(app, /item\.taskType === "embedding" && item\.runnable && item\.fileReady/);
  assert.match(app, /type="checkbox"/);
  assert.match(app, /最大身份数/);
  assert.match(app, /启动比较/);
  assert.match(app, /api\.startComparison/);
  assert.match(app, /api\.comparison\(comparisonId/);
  assert.match(app, /api\.comparisonReportUrl/);
  assert.match(app, /COMPARISON_POLL_INTERVAL_MS/);
  assert.match(app, /comparison-table/);
  assert.match(app, /下载报告/);
  assert.doesNotMatch(app, /production/i);
  assert.match(api, /\/api\/comparisons/);
  assert.match(api, /candidate_ids: requestBody\.modelIds/);
  assert.match(api, /dataset_id: requestBody\.datasetId/);
  assert.match(api, /max_identities: requestBody\.maxIdentities/);
  assert.match(api, /const normalizeComparison =/);
  assert.match(types, /interface ComparisonTask/);
  assert.match(styles, /\.comparison-table\s*\{/);
});

test("model inventory uses the dedicated endpoint and renders every returned row", () => {
  assert.match(app, /api\.modelInventory\(\)/);
  assert.match(api, /\/api\/model-inventory/);
  assert.match(app, /const rows = modelInventory\.items/);
  assert.match(app, /const filteredRows = rows\.filter/);
  assert.match(app, /filteredRows\.map\(\(item\) => <article/);
  assert.match(app, /显示 \{filteredRows\.length\} \/ \{rows\.length\}/);
  assert.doesNotMatch(app, /modelInventory\.items\.filter\([^)]*runnable/);
  assert.match(app, /无产物/);
  assert.match(app, /仅清单/);
  assert.match(app, /\{item\.reasons\.length \? <ul>/);
  assert.match(app, /\{item\.artifacts\.length \? <div className="artifact-list">/);
});

test("normalization preserves runnable, file, conversion, archive, and inventory metadata", () => {
  for (const token of [
    "validationPending",
    "knownIssues",
    "runtimeReason",
    "comparisonScope",
    "conversion",
    "artifacts",
    "runnable",
    "fileReady",
  ]) {
    assert.match(types, new RegExp(token));
    assert.match(api, new RegExp(token));
  }
  assert.doesNotMatch(types, /ReleaseProfile|releaseProfile|manualTest/);
  assert.doesNotMatch(api, /release_profile|manual_test_model_ids|production_enabled/);
  assert.match(api, /normalizeModelInventoryItem/);
  assert.match(api, /normalizeCandidateInventory/);
  assert.match(api, /archivedCandidateIds/);
  assert.match(api, /archivedCount/);
  assert.match(types, /modelInventory\?: ModelInventoryItem\[\]/);
  assert.match(api, /modelInventory: list\(item, "model_inventory"\)/);
  assert.match(app, /modelInventory\.counts\?\.categories/);
});

test("model inventory exposes filters, grouped counts, and file readiness", () => {
  for (const label of ["任务类型", "模态", "可用性", "模型分类"]) assert.match(app, new RegExp(`label="${label}"`));
  for (const label of ["按分类", "按状态"]) assert.match(app, new RegExp(label));
  assert.match(app, /categoryCounts/);
  assert.match(app, /statusCounts/);
  assert.match(app, /fileReadyCount/);
  assert.match(app, /archivedCandidateIds/);
  assert.match(app, /archivedCount/);
});

test("candidate runner exposes files, API contract, and task-specific output", () => {
  assert.match(app, /<CandidateRuntimeRunner/);
  assert.match(app, /候选测试结果/);
  assert.match(app, /主输入图像/);
  assert.match(app, /参考图像（双输入必填）/);
  assert.match(app, /referenceRequired && !referenceImage/);
  assert.match(app, /运行候选测试/);
  assert.match(app, /api\.runCandidate\(item\.id, image, referenceImage\)/);
  assert.match(app, /分类 Top-K/);
  assert.match(app, /双输入相似度/);
  assert.match(app, /Embedding/);
  assert.match(app, /Theta/);
  assert.match(api, /form\.append\("candidate_id", candidateId\)/);
  assert.match(api, /form\.append\("image", image/);
  assert.match(api, /form\.append\("reference_image", referenceImage/);
  assert.match(api, /\/api\/test\/candidate-runs/);
  assert.doesNotMatch(api, /\/api\/candidate-runs"/);
});

test("every runnable candidate with a verified file is enabled and unavailable rows stay disabled", () => {
  assert.match(app, /const canRun = item\.runnable && item\.fileReady/);
  assert.match(app, /const blockedReason = !item\.fileReady/);
  assert.match(app, /未找到通过字节数和 SHA-256 校验的可执行文件/);
  assert.doesNotMatch(app, /manualProfile|manual_test|生产请求会返回 409/);
  assert.match(app, /disabled=\{!canRun \|\| !image \|\| \(referenceRequired && !referenceImage\)\}/);
  assert.match(app, /item\.reasons\[0\] \|\| "该候选产物未通过可运行校验。"/);
  assert.match(app, /cause\.status === 409/);
  assert.match(app, /409 · \$\{message\}/);
});

test("recognition result keeps uncalibrated results in candidate-only mode and uses explicit total timing", () => {
  assert.match(app, /候选检索/);
  assert.match(app, /不判定身份是否通过/);
  assert.match(app, /timing\["total ms"\]/);
});

test("dorsal hand gate probability is visible in recognition result", () => {
  assert.match(app, /掌心概率/);
  assert.match(app, /身份分/);
  assert.match(app, /palmGate\.palmProbability/);
  assert.match(api, /palm_probability/);
  assert.doesNotMatch(api, /fused_score/);
  assert.doesNotMatch(app, /融合分/);
});

test("identity threshold metadata is visible and missing fields fail closed", () => {
  assert.match(types, /thresholdSource\?: string/);
  assert.match(types, /calibrationStatus\?: string/);
  assert.match(api, /threshold_source/);
  assert.match(api, /calibration_status/);
  assert.match(types, /hasIdentityThresholdMetadata/);
  assert.match(types, /isFailClosedIdentity/);
  assert.match(app, /身份阈值/);
  assert.match(app, /阈值来源/);
  assert.match(app, /校准状态/);
  assert.match(app, /结果已按 fail-closed 处理/);
  assert.doesNotMatch(app, /manual_threshold|人工阈值匹配|人工测试阈值/);
});

test("identity success requires accepted, matched, and complete threshold metadata", () => {
  const fixtures = [
    [{ accepted: true, outcome: "matched" }, true],
    [{ accepted: false, outcome: "matched" }, false],
    [{ accepted: null, outcome: "matched" }, false],
    [{ accepted: true, outcome: "candidates_only" }, false],
    [{ accepted: true, outcome: "below_threshold" }, false],
    [{ accepted: true, outcome: "no_templates" }, false],
    [{ accepted: true, outcome: "roi_rejected" }, false],
    [{ accepted: false, outcome: "below_threshold" }, false],
    [undefined, false],
  ];
  for (const [hand, expected] of fixtures) {
    assert.equal(typesModule.isAcceptedIdentity(hand), expected, JSON.stringify(hand));
  }
  const metadata = { threshold: 0.82, thresholdSource: "calibration", calibrationStatus: "calibrated" };
  assert.equal(typesModule.isFailClosedIdentity({ accepted: true, outcome: "matched", ...metadata }), true);
  assert.equal(typesModule.isFailClosedIdentity({ accepted: true, outcome: "matched" }), false);
  assert.equal(typesModule.isFailClosedIdentity({ accepted: true, outcome: "matched", ...metadata, threshold: undefined }), false);
  assert.equal(typesModule.isFailClosedIdentity({ accepted: true, outcome: "matched", ...metadata, thresholdSource: "" }), false);
  assert.equal(typesModule.isFailClosedIdentity({ accepted: true, outcome: "matched", ...metadata, calibrationStatus: "" }), false);
  assert.match(types, /accepted === true && hand\.outcome === "matched"/);
  assert.match(app, /if \(isFailClosedIdentity\(hand\)\)/);
  assert.match(app, /const acceptedIdentity = isFailClosedIdentity\(result\)/);
  assert.doesNotMatch(app, /const matched = Boolean\(hand && !rejected && best\)/);
  assert.doesNotMatch(app, /result\.outcome === "matched" \? "result-banner--success"/);
});

test("operator can save explicitly labelled palm and back test frames", () => {
  assert.match(app, /保存当前帧/);
  assert.match(app, /掌心样本/);
  assert.match(app, /手背样本/);
  assert.match(app, /saveManualSample\("palm"\)/);
  assert.match(app, /saveManualSample\("back"\)/);
  assert.match(api, /saveManualPalmSample/);
  assert.match(api, /manual-samples/);
  assert.match(types, /ManualPalmSampleResult/);
  assert.match(styles, /\.manual-sample-toolbar\s*\{/);
});

test("live toolbar switches mutually exclusive camera and upload sources", () => {
  assert.match(app, /实时识别控制/);
  assert.match(app, /className="live-config-controls"/);
  assert.match(app, /className="live-recognition-surface"/);
  assert.doesNotMatch(app, /title="输入画面"/);
  assert.doesNotMatch(app, /摄像头已自动开启，无需手动拍照/);
  assert.match(app, /采集输入/);
  assert.match(app, /手掌检测/);
  assert.match(app, /掌纹特征/);
  assert.match(app, /掌心分类/);
  assert.match(app, /option value="__upload__">上传图像/);
  assert.match(app, /captureSource === "upload"/);
  assert.match(app, /selectCaptureInput/);
  assert.match(app, /<small>分辨率<\/small>/);
  assert.doesNotMatch(app, /<small>识别状态<\/small>/);
  assert.match(app, /className="live-camera-status"/);
  assert.match(styles, /\.live-config-controls\s*\{[^}]*grid-template-columns:\s*repeat\(7, minmax\(0, 1fr\)\)/);
  assert.match(styles, /\.live-config-control\s*\{[^}]*min-height:\s*72px/);
  assert.match(styles, /\.page--live\s*\{[^}]*gap:\s*12px/);
  assert.doesNotMatch(app, />识别配置</);
  assert.match(styles, /\.image-stage__status-layer\s*\{/);
});

test("enrollment uses manual left/right selection and can add the same person other hand", () => {
  assert.match(app, /P-000001/);
  assert.match(app, /开始采集后自动分配/);
  assert.match(app, /手掌侧别/);
  assert.match(app, /useState<"left" \| "right">\("left"\)/);
  assert.match(app, />左掌</);
  assert.match(app, />右掌</);
  assert.match(app, /继续登记右掌/);
  assert.match(app, /登记对象/);
  assert.match(app, /selectEnrollmentTarget/);
  assert.match(app, /原登记对象已被删除，已切换为新人员/);
  assert.match(app, /latestTemplates\.some/);
  assert.match(app, /登记同一人另一只掌/);
  assert.match(app, /默认先登记左掌/);
  assert.doesNotMatch(app, /不区分左右手/);
  assert.match(app, /reenrollPalmId/);
  assert.match(api, /palm_side: identity\.palmSide/);
  assert.match(api, /reenroll_palm_id: identity\.reenrollPalmId/);
});

test("administrator review uses the server session mode and makes review status explicit", () => {
  assert.match(app, /const sessionMode = session\?\.mode === "assisted"/);
  assert.match(app, /管理员审阅：可剔除样本或确认保存/);
  assert.match(app, /开始管理员采集/);
  assert.match(api, /review_actions_enabled/);
});

test("known board alarm remains a warning in the status palette", () => {
  assert.match(ui, /only an actual runtime failure/);
  assert.match(ui, /warning/);
});

test("touch sizing and desktop no-root-scroll layout are encoded in CSS", () => {
  assert.match(styles, /\.app-shell\s*\{[^}]*height:\s*100dvh/);
  assert.match(styles, /body\s*\{[^}]*overflow-x:\s*hidden/);
  assert.match(styles, /\.button\s*\{[^}]*min-height:\s*var\(--touch-min\)/);
  assert.match(styles, /--font-body:\s*22px/);
  assert.match(styles, /--font-aux:\s*18px/);
  assert.match(styles, /\.field__control\s*\{[^}]*font-size:\s*var\(--font-body\)/);
  assert.match(styles, /\.field__label\s*\{[^}]*font-size:\s*var\(--font-body\)/);
  assert.match(styles, /@media\s*\(max-width:\s*1199px\)/);
  assert.match(styles, /\.model-inventory-list\s*\{/);
  assert.match(styles, /\.model-inventory-row\s*\{/);
  assert.match(styles, /\.page--evaluation\s*\{\s*overflow-y:\s*auto/);
});

test("camera leases are serialized, exact-token, and abortable", () => {
  assert.match(app, /function useCameraLease/);
  assert.match(app, /operationChain\s*=\s*useRef<Promise<void>>/);
  assert.match(app, /await lease\.openPromise\.catch\(\(\) => undefined\)/);
  assert.match(app, /next\.stale \|\| requestGeneration !== generation\.current/);
  assert.match(app, /api\.closeCamera\(lease\.device, lease\.resolution, lease\.token\)/);
  assert.match(app, /sameCameraSession\(cameraRef\.current, expectedSession\)/);
  assert.match(app, /controller\.signal/);
  assert.match(app, /CAMERA_PREVIEW_DELAY_MS\s*=\s*80/);
  assert.match(api, /preview:\s*"true"/);
  assert.match(api, /max_width:\s*"960"/);
  assert.match(api, /openCamera\(device: string, resolution: string, session: string\)/);
  assert.match(api, /closeCamera\(device: string, resolution\?: string, session\?: string\)/);
  assert.match(app, /摄像头节点已变化/);
  assert.match(api, /1920x1080/);
});

test("live camera analysis binds displayed pixels, boxes, gates, and identity to one frame", () => {
  assert.match(app, /const \[captureSource, setCaptureSource\] = useState<"camera" \| "upload">\("camera"\)/);
  assert.match(app, /const cameraActive = captureSource === "camera" && Boolean\(cameraDevice\)/);
  assert.match(app, /const \[liveAnalysis, setLiveAnalysis\] = useState<LiveCameraAnalysisResult>\(\)/);
  assert.match(app, /const \[confirmedLiveIdentity, setConfirmedLiveIdentity\]/);
  assert.match(app, /const \[confirmedLiveHistory, setConfirmedLiveHistory\]/);
  assert.match(app, /const acceptedHand = next\.hands\.find\(\(hand\) => isFailClosedIdentity\(hand\)\)/);
  assert.match(app, /lastConfirmedIdentityKey\.current !== identityKey/);
  assert.match(app, /className=\{cx\("live-confirmed-result", confirmedLiveIdentity/);
  assert.match(app, /最近确认/);
  assert.match(app, /等待首次身份确认/);
  assert.match(app, /api\.analyzeLiveCamera\(/);
  assert.match(app, /LIVE_ANALYSIS_DELAY_MS = 0/);
  assert.match(app, /timer = window\.setTimeout\(poll, LIVE_ANALYSIS_DELAY_MS\)/);
  assert.match(app, /sameCameraSession\(cameraRef\.current, expectedSession\)/);
  assert.match(app, /recognitionConfigKey\(configRef\.current\) === requestConfigKey/);
  assert.doesNotMatch(app, /lastAutoRecognitionAt/);
  assert.doesNotMatch(app, /AUTO_RECOGNITION_INTERVAL_MS/);
  assert.doesNotMatch(app, /void runCamera\(false\)/);
  assert.doesNotMatch(app, /boxIntersectionOverUnion/);
  assert.match(app, /function recognitionBoxPresentation/);
  assert.match(app, /const showLivePalmBoxes = liveAnalysis\?\.hands\.every\(\(hand\) => hand\.palmGate\?\.passed === true\) === true/);
  assert.match(app, /const annotatedCameraBoxes = showLivePalmBoxes/);
  assert.match(app, /const annotatedResultBoxes/);
  assert.match(app, /const \[liveFrameSequence, setLiveFrameSequence\] = useState\(0\)/);
  assert.match(app, /const result = cameraActive\s*\? liveAnalysis/);
  assert.match(app, /showBoxLabels=\{!cameraActive\}/);
  assert.match(app, /index === 0 \? boxPresentation : neutralBox/);
  assert.match(app, /boxes=\{cameraActive \? annotatedCameraBoxes : annotatedResultBoxes\}/);
  assert.match(app, /等待手部区域进入画面/);
  assert.match(app, /正在建立实时分析流/);
  assert.match(app, /检测到手背或非掌心，未执行身份识别/);
  assert.match(app, /手背\/非掌心/);
  assert.match(app, /掌心概率/);
  assert.match(app, /掌心\/手背未确认/);
  assert.match(app, /palm_uncertain/);
  assert.match(types, /confirmation\?: \{/);
  assert.match(api, /confirmation: Object\.keys\(asRecord\(palmGate\.confirmation\)\)/);
  assert.doesNotMatch(app, /palmGate\?\.confirmation\?\.palmProbability/);
  assert.match(app, /ROI清晰度不足/);
  assert.doesNotMatch(app, /formatQuality\(currentHand\.quality\.sharpness\)/);
  assert.doesNotMatch(app, /清晰度 \$\{formatQuality\(currentHand\.quality\.sharpness\)\}\/30/);
  assert.match(app, /className="live-status-stack"/);
  assert.match(app, /statusOverlay=\{cameraActive \? <div className="live-status-stack"/);
  assert.doesNotMatch(app, /auto-recognition-state/);
  assert.match(imageStage, /statusOverlay\?: ReactNode/);
  assert.match(imageStage, /showBoxLabels\?: boolean/);
  assert.match(imageStage, /showBoxLabels \? <StageBoxLabel/);
  assert.match(styles, /\.image-stage__status-layer\s*\{/);
  assert.match(styles, /\.live-camera-status small\s*\{/);
  assert.match(styles, /\.live-decision-status\s*\{/);
  assert.doesNotMatch(app, /className="live-inspector"/);
  assert.doesNotMatch(app, />拍摄并识别</);
  assert.match(imageStage, /image-stage__box-label/);
  assert.match(styles, /\.image-stage__box-label\s*\{/);
  assert.match(styles, /top:\s*calc\(100%\s*\+\s*6px\)/);
  assert.match(styles, /data-placement="above"/);
  assert.match(styles, /flex-flow:\s*row nowrap/);
  assert.match(styles, /width:\s*max-content/);
  assert.doesNotMatch(styles, /\.live-result-overlay\s*\{/);
});

test("live analysis polls serially and renders only its returned frame", () => {
  assert.match(api, /async analyzeLiveCamera/);
  assert.match(api, /\/live-analysis/);
  assert.match(api, /const normalizeLiveCameraAnalysis/);
  assert.match(api, /实时分析响应缺少同帧标识或预览图像/);
  assert.match(types, /interface LiveCameraAnalysisResult extends RecognitionResult/);
  assert.match(app, /await api\.analyzeLiveCamera\([\s\S]*?expectedSession\.token,[\s\S]*?controller\.signal/);
  assert.match(app, /timer = window\.setTimeout\(poll, LIVE_ANALYSIS_DELAY_MS\)/);
  assert.match(app, /const liveAnalysisEnabled = cameraActive/);
  assert.match(app, /const result = cameraActive\s*\? liveAnalysis/);
  assert.match(app, /const preferredLiveResolution/);
  assert.match(app, /resolutionPixelArea\(second\) - resolutionPixelArea\(first\)/);
  assert.match(app, /onChange=\{\(event\) => selectCaptureInput\(event\.target\.value\)\}/);
  assert.match(app, /option value="__upload__">上传图像/);
  assert.match(app, /className="live-upload-action"/);
  assert.match(app, /setCaptureSource\("upload"\)/);
  assert.match(app, /setCaptureSource\("camera"\)/);
  assert.doesNotMatch(app, /className="capture-input-row"/);
  assert.match(styles, /\.live-upload-action\s*\{/);
  assert.match(app, /useCameraLease\([\s\S]*?cameraRetryToken/);
  assert.match(app, /cameraActive \? liveAnalysis\?\.previewUrl : preview/);
  assert.match(app, /coordinateResolution=\{cameraActive \? liveAnalysis\?\.captureResolution : result\?\.captureResolution\}/);
  assert.match(app, /mirror=\{cameraActive\}/);
  assert.match(imageStage, /coordinateResolution\?: string/);
  assert.match(imageStage, /const coordinateSize = parseResolution\(coordinateResolution\) \|\| imageSize/);
  assert.match(imageStage, /const boxScaleX = coordinateSize\.width > 0 \? imageSize\.width \/ coordinateSize\.width : 1/);
  assert.match(imageStage, /const boxScaleY = coordinateSize\.height > 0 \? imageSize\.height \/ coordinateSize\.height : 1/);
  assert.match(imageStage, /const x1 = mirror \? coordinateSize\.width - bbox\[2\] : bbox\[0\]/);
  assert.match(imageStage, /const x2 = mirror \? coordinateSize\.width - bbox\[0\] : bbox\[2\]/);
  assert.match(styles, /aspect-ratio:\s*16\s*\/\s*9/);
  assert.match(styles, /object-position:\s*center/);
  assert.match(styles, /\.image-stage__image--contain\s*\{\s*object-fit:\s*contain/);
  assert.match(styles, /\.image-stage__image--mirror\s*\{\s*transform:\s*scaleX\(-1\)/);
  assert.match(styles, /@media \(max-width: 1500px\)/);
  assert.match(styles, /\.page--live \.live-layout\s*\{\s*grid-template-columns:\s*minmax\(0, 1fr\)/);
});

test("registration disables start until preview ownership settles, then releases its exact token", () => {
  assert.match(app, /const previewActive = !busy && !running && \(!session \|\| terminalSession\)/);
  assert.match(app, /const preview = useCameraPreview/);
  assert.match(app, /await preview\.release\(\)/);
  assert.match(app, /const created = await api\.createEnrollmentSession/);
  assert.ok(app.indexOf("await preview.release()") < app.indexOf("const created = await api.createEnrollmentSession"));
  assert.match(app, /preview\.ready[\s\S]*?preview\.session/);
  assert.match(app, /disabled=\{!canStart\}/);
  assert.match(app, /原摄像头节点已移除，已切换到/);
  assert.match(app, /sessionRef\.current = session/);
  assert.match(app, /const mountedRef = useRef\(false\)/);
  assert.match(app, /const releaseEnrollmentSession = useCallback/);
  assert.match(app, /mountedRef\.current = false/);
  assert.match(app, /sessionRef\.current = created/);
  assert.match(app, /if \(!mountedRef\.current\) \{\s*await releaseEnrollmentSession\(created\)/);
  assert.match(app, /<ImageStage imageUrl=\{previewUrl\} mirror title=/);
  assert.match(app, /api\.deleteEnrollmentSession\(current\.id\)/);
  assert.match(styles, /\.enrollment-inspector\s*\{[^}]*overflow-y:\s*auto/);
  assert.match(styles, /\.enrollment-inspector > \.panel\s*\{[^}]*min-height:\s*100%/);
  assert.match(styles, /@media \(min-width: 900px\)/);
  assert.match(styles, /\.page, \.page--live\s*\{[^}]*overflow: hidden/);
  assert.match(styles, /\.hand-results\s*\{[^}]*overflow-y: auto/);
});

test("camera, detector, and recognition failures use separate state", () => {
  assert.match(app, /摄像头服务未连接/);
  assert.match(app, /已发现节点，取流失败/);
  assert.match(app, /暂无可用检测模型/);
  assert.match(app, /暂无可用模型/);
  assert.match(app, /const cameraError = camera\.error/);
  assert.match(app, /const \[detectionError, setDetectionError\]/);
  assert.match(app, /const \[recognitionError, setRecognitionError\]/);
  assert.match(app, /cameraStatusText = cameraError[\s\S]*?detectionError/);
  assert.match(app, /title=\{captureSource === "upload" \? file \? "上传图像预览" : "请选择图像" : cameraError \? "摄像头会话失败"/);
  assert.match(app, /重试摄像头/);
  assert.match(app, /重试检测/);
  assert.doesNotMatch(app, /const cameraError = detectionError/);
});

test("live analysis retry rotates the camera lease after a queue failure", () => {
  assert.match(app, /A queue overflow invalidates the server's capture stream/);
  assert.match(app, /const retryLiveAnalysis = \(\) =>/);
  assert.match(app, /setCameraRetryToken\(\(value\) => value \+ 1\)/);
  assert.match(app, /setDetectionRetryToken\(\(value\) => value \+ 1\)/);
  assert.match(app, /onClick=\{retryLiveAnalysis\}>重试检测/);
  assert.ok(app.indexOf("setCameraRetryToken((value) => value + 1)") < app.indexOf("setDetectionRetryToken((value) => value + 1)"));
});

test("template refresh and deletion invalidate stale reads and lock conflicting actions", () => {
  assert.match(app, /const generation = useRef\(0\)/);
  assert.match(app, /loadController\.current\?\.abort\(\)/);
  assert.match(app, /const mutationGeneration = \+\+generation\.current/);
  assert.match(app, /api\.templates\(config, controller\.signal\)/);
  assert.match(app, /api\.deleteTemplate\(item\.id, config, controller\.signal\)/);
  assert.match(app, /mutationGeneration !== generation\.current/);
  assert.match(app, /disabled=\{Boolean\(deletingId\) \|\| loading\}/);
  assert.match(app, /disabled=\{loading \|\| Boolean\(deletingId\)\}/);
  assert.match(api, /templates\(config: Partial<RecognitionConfig> = \{\}, signal\?: AbortSignal\)/);
  assert.match(api, /deleteTemplate\(templateId: string, config: Partial<RecognitionConfig> = \{\}, signal\?: AbortSignal\)/);
});

test("box labels clamp horizontally, flip near the bottom, and stay on one line", () => {
  assert.match(imageStage, /export function clampLabelShift/);
  assert.match(imageStage, /const minShift = stageLeft \+ padding - labelLeft/);
  assert.match(imageStage, /const maxShift = stageRight - padding - labelRight/);
  assert.match(imageStage, /labelRect\.bottom > stageRect\.bottom - LABEL_STAGE_PADDING/);
  assert.match(imageStage, /setPlacement\("above"\)/);
  assert.match(imageStage, /"--label-shift": `\$\{shift\}px`/);
  assert.match(styles, /transform:\s*translateX\(var\(--label-shift, 0px\)\)/);
  assert.match(styles, /\.image-stage__box-label\[data-placement="above"\]/);
  assert.match(styles, /bottom:\s*calc\(100%\s*\+\s*6px\)/);
  assert.match(styles, /white-space:\s*nowrap/);
  assert.match(styles, /width:\s*max-content/);
});

test("toast timers cancel the previous timeout", () => {
  assert.match(app, /const timer = useRef<number>\(\)/);
  assert.match(app, /if \(timer\.current !== undefined\) window\.clearTimeout\(timer\.current\)/);
  assert.match(app, /timer\.current = window\.setTimeout/);
});

test("camera paths always use automatic ROI localization", () => {
  assert.match(app, /assumeRoi:\s*false/);
  assert.match(api, /async recognizeCamera[\s\S]*?assume_roi:\s*false/);
  assert.match(api, /async createEnrollmentSession[\s\S]*?assume_roi:\s*false/);
  assert.match(api, /options\.file \? options\.assumeRoi : false/);
});

test("palm gate is explicit in the UI and every recognition request", () => {
  assert.match(app, /掌心分类/);
  assert.match(app, /执行掌心判断/);
  assert.match(app, /<Toggle label="执行掌心判断" checked=\{config\.usePalmGate\}/);
  assert.match(app, /setConfigValue\("usePalmGate", checked\)/);
  assert.match(app, /config\.usePalmGate/);
  assert.match(app, /const runnable = item\.runnable && item\.fileReady/);
  assert.match(app, /palm_reject_/);
  assert.match(api, /form\.append\("use_palm_gate", String\(config\.usePalmGate\)\)/);
  assert.match(api, /form\.append\("palm_gate_threshold", String\(config\.palmGateThreshold\)\)/);
  assert.match(api, /use_palm_gate:\s*config\.usePalmGate/);
  assert.match(api, /palm_gate_threshold:\s*config\.palmGateThreshold/);
  assert.match(app, /aria-label="掌心分类阈值"/);
  assert.match(app, /config\.palmGateThreshold < 0\.15/);
  assert.match(api, /palm_gate_id:\s*config\.palmGateId/);
  assert.match(api, /form\.append\("palm_gate_id", config\.palmGateId\)/);
});

test("missing or object-valued model thresholds are normalized without becoming zero", () => {
  assert.match(api, /const value = typeof item\.threshold === "object" && item\.threshold !== null/);
  assert.match(api, /asRecord\(item\.threshold\)\.value/);
  assert.match(api, /const threshold = numberValue\(value, Number\.NaN\)/);
  assert.match(api, /return Number\.isFinite\(threshold\) \? threshold : undefined/);
  assert.match(app, /if \(next\?\.threshold !== undefined\) setConfigValue\("threshold", next\.threshold\)/);
  assert.doesNotMatch(api, /item\.threshold === undefined \? undefined : numberValue\(item\.threshold\)/);
});

test("palm detector selection is separate from the palmprint embedding model", () => {
  assert.match(app, /手掌检测/);
  assert.match(app, /掌纹特征/);
  assert.match(app, /liveDetectorChoices/);
  assert.match(app, /config\.detectorId/);
  assert.doesNotMatch(app, /直接拉伸到方形输入/);
  assert.match(api, /form\.append\("detector_id", config\.detectorId\)/);
  assert.match(api, /detector_id: config\.detectorId/);
  assert.match(api, /defaults\.detector_id/);
});

test("live and enrollment selectors retain all returned models and detectors", () => {
  assert.match(app, /const liveModelChoices = modelOptions\(bootstrap\.models, modelInventory\)/);
  assert.match(app, /const liveDetectorChoices = detectorOptions\(bootstrap\.detectors\)/);
  assert.match(app, /const modelDisabledReason =/);
  assert.match(app, /disabled: Boolean\(reason\)/);
  assert.match(app, /bootstrap\.models\.length \? \[\{ value: "", label: enrollmentModel/);
  assert.match(app, /\.\.\.modelOptions\(bootstrap\.models, modelInventory\)/);
  assert.match(app, /bootstrap\.detectors\.length \? \[\{ value: "", label: enrollmentDetector/);
  assert.doesNotMatch(app, /options=\{bootstrap\.models\.filter\(\(model\) => model\.usableForRecognition/);
  assert.doesNotMatch(app, /options=\{bootstrap\.detectors\.filter\(\(detector\) => detector\.available/);
});

test("enrollment start requires the selected model and detector to resolve", () => {
  assert.match(app, /const enrollmentModelReason = !enrollmentModel/);
  assert.match(app, /const enrollmentDetectorReason = !enrollmentDetector/);
  assert.match(app, /const enrollmentConfigurationReady = !enrollmentModelReason && !enrollmentDetectorReason/);
  assert.match(app, /if \(!enrollmentConfigurationReady \|\| !enrollmentModel \|\| !enrollmentDetector\)/);
  assert.match(app, /&& enrollmentConfigurationReady[\s\S]*?&& preview\.ready/);
  assert.match(app, /disabled=\{!canStart\}/);
});

test("single-class detector boxes expose only palm indices", () => {
  assert.doesNotMatch(api, /detectedPalmSide|surfaceAccepted|surfaceAcceptThreshold/);
  assert.match(app, /boxes=\{session\?\.detectionBoxes \|\| enrollmentDetection\?\.hands\}/);
  assert.match(imageStage, /aria-label=\{`\$\{box\.label \|\| "手掌"\} \$\{box\.index\}`\}/);
  assert.match(imageStage, /image-stage__box-label/);
  assert.match(app, /not_palm/);
  assert.match(app, /检测到手背或非掌心/);
  assert.doesNotMatch(app, /surface_rejected/);
  assert.doesNotMatch(imageStage, /左掌|右掌|手背|侧面/);
  assert.match(app, /手掌侧别/);
  assert.match(app, /setPalmSide\("left"\)/);
  assert.match(app, /setPalmSide\("right"\)/);
});
