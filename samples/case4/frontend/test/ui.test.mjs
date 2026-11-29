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
  for (const route of ["/api/bootstrap", "/api/candidates", "/api/model-inventory", "/api/test/candidate-runs", "/api/recognitions", "/api/enrollment-sessions", "/api/evaluations", "/api/system-status"]) assert.match(api, new RegExp(route.replaceAll("/", "\\/")));
});

test("template deletion uses an in-page confirmation instead of a native dialog", () => {
  assert.doesNotMatch(app, /window\.confirm/);
  assert.match(app, /template-delete-confirm/);
  assert.match(app, /确认删除/);
  assert.match(app, /api\.deleteTemplate\(item\.id, config, controller\.signal\)/);
});

test("production UI is NPU-only and resolves only runnable admitted choices", () => {
  assert.doesNotMatch(app, /label="计算后端"/);
  assert.match(app, /currentProfile\(profile\) === "production"/);
  assert.match(app, /model\.productionEnabled === false \|\| model\.manualTestPending/);
  assert.match(app, /if \(model\.admissionStatus/);
  assert.doesNotMatch(app, /label="计算后端"/);
  assert.doesNotMatch(app, /ARM CPU/);
  assert.match(api, /backendSource\.includes\("npu"\) \? \["npu"\] as BackendId\[\] : \[\]/);
  assert.match(api, /precisionSource\.includes\("mixed_fp16"\)/);
  assert.match(api, /usableForRecognition: recognitionFlag === true/);
  assert.match(app, /model\.usableForRecognition !== true/);
  assert.doesNotMatch(app, /usableForRecognition !== false/);
  assert.match(app, /availableBackends\.includes\("npu"\)/);
});

test("runtime model status is read-only and never calls the blocked comparison API", () => {
  assert.match(app, /MODEL INVENTORY/);
  assert.match(app, /完整模型清单/);
  assert.match(app, /model-inventory-list/);
  assert.doesNotMatch(app, /startComparison|api\.comparison|ComparisonTask|ComparisonRequest/);
  assert.doesNotMatch(api, /\/api\/comparisons/);
});

test("model inventory uses the dedicated endpoint and renders every returned row", () => {
  assert.match(app, /api\.modelInventory\(\)/);
  assert.match(api, /\/api\/model-inventory/);
  assert.match(app, /const rows = modelInventory\.items/);
  assert.match(app, /const filteredRows = rows\.filter/);
  assert.match(app, /filteredRows\.map\(\(item\) => <article/);
  assert.match(app, /显示 \{filteredRows\.length\} \/ \{rows\.length\}/);
  assert.doesNotMatch(app, /modelInventory\.items\.filter\([^)]*runnable/);
  assert.match(app, /无产物 · 仅清单/);
  assert.match(app, /仅清单/);
  assert.match(app, /\{item\.reasons\.length \? <ul>/);
  assert.match(app, /\{item\.artifacts\.length \? <div className="artifact-list">/);
});

test("normalization preserves admission, production, conversion, archive, and inventory metadata", () => {
  for (const token of [
    "admissionStatus",
    "admissionReasons",
    "productionEnabled",
    "productionListed",
    "comparisonScope",
    "conversion",
    "artifacts",
  ]) {
    assert.match(types, new RegExp(token));
    assert.match(api, new RegExp(token));
  }
  assert.match(api, /normalizeModelInventoryItem/);
  assert.match(api, /normalizeCandidateInventory/);
  assert.match(api, /archivedCandidateIds/);
  assert.match(api, /archivedCount/);
  assert.match(api, /releaseProfile/);
  assert.match(api, /manualTestModelIds/);
  assert.match(types, /modelInventory\?: ModelInventoryItem\[\]/);
  assert.match(types, /manifestMembership: string\[\]/);
  assert.match(api, /modelInventory: list\(item, "model_inventory"\)/);
  assert.match(api, /counts\.manifest_membership/);
  assert.match(app, /modelInventory\.counts\?\.manifestMembership/);
});

test("model inventory exposes all required filters and grouped counts", () => {
  for (const label of ["任务类型", "模态", "可用性", "模型分类"]) assert.match(app, new RegExp(`label="${label}"`));
  for (const label of ["按分类", "按状态", "按清单归属"]) assert.match(app, new RegExp(label));
  assert.match(app, /categoryCounts/);
  assert.match(app, /statusCounts/);
  assert.match(app, /manifestCounts/);
  assert.match(app, /archivedCandidateIds/);
  assert.match(app, /archivedCount/);
});

test("manual candidate runner exposes files, API contract, and task-specific output", () => {
  assert.match(app, /<CandidateRuntimeRunner/);
  assert.match(app, /人工测试结果/);
  assert.match(app, /主输入图像/);
  assert.match(app, /参考图像（双输入必填）/);
  assert.match(app, /referenceRequired && !referenceImage/);
  assert.match(app, /运行人工测试/);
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

test("unavailable and non-manual rows stay visible but disabled with reasons", () => {
  assert.match(app, /const blockedReason = !manualProfile/);
  assert.match(app, /候选运行只在 manual_test 发布通道开放；生产请求会返回 409/);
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
  assert.match(app, /融合分/);
  assert.match(app, /palmGate\.palmProbability/);
  assert.match(api, /palm_probability/);
  assert.match(api, /fused_score/);
});

test("manual-test threshold is explicit and does not masquerade as calibration", () => {
  assert.match(app, /manual_threshold/);
  assert.match(app, /人工阈值匹配/);
  assert.match(app, /不能替代本机正式校准/);
});

test("identity success fixture matrix requires accepted true and matched outcome", () => {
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
  assert.match(types, /accepted === true && hand\.outcome === "matched"/);
  assert.match(app, /if \(isAcceptedIdentity\(hand\)\)/);
  assert.match(app, /const acceptedIdentity = isAcceptedIdentity\(result\)/);
  assert.doesNotMatch(app, /const matched = Boolean\(hand && !rejected && best\)/);
  assert.doesNotMatch(app, /result\.outcome === "matched" \? "result-banner--success"/);
});

test("live toolbar places six direct controls with the video status", () => {
  assert.match(app, /实时识别控制/);
  assert.match(app, /className="live-config-controls"/);
  assert.match(app, /className="live-recognition-surface"/);
  assert.doesNotMatch(app, /title="输入画面"/);
  assert.doesNotMatch(app, /摄像头已自动开启，无需手动拍照/);
  assert.match(app, /采集输入/);
  assert.match(app, /手掌检测/);
  assert.match(app, /掌纹特征/);
  assert.match(app, /掌心分类/);
  assert.match(app, /上传图像/);
  assert.match(app, /<small>分辨率<\/small>/);
  assert.doesNotMatch(app, /<small>识别状态<\/small>/);
  assert.match(app, /className="live-camera-status"/);
  assert.match(styles, /\.live-config-controls\s*\{[^}]*grid-template-columns:\s*repeat\(6, minmax\(0, 1fr\)\)/);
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

test("camera recognition clears stale results and labels only one current hand", () => {
  assert.match(app, /setCameraActive\(true\)/);
  assert.match(app, /lastAutoRecognitionAt/);
  assert.match(app, /AUTO_RECOGNITION_INTERVAL_MS = 1500/);
  assert.match(app, /now - lastAutoRecognitionAt\.current < AUTO_RECOGNITION_INTERVAL_MS/);
  assert.match(app, /interface RecognitionBinding/);
  assert.match(app, /interface ActiveRecognition/);
  assert.match(app, /activeRecognition\.current\?\.controller\.abort\(\)/);
  assert.match(app, /activeRecognition\.current\?\.generation !== generation/);
  assert.match(app, /handTrackId\.current === expectedTrack/);
  assert.match(app, /boxIntersectionOverUnion\(expectedBox, currentBox\) >= 0\.12/);
  assert.match(app, /detectionAt: latestDetectionAt\.current \|\| expectedDetectionAt/);
  assert.match(app, /boundResult\.handTrackId === handTrackId\.current/);
  assert.match(app, /void runCamera\(false\)/);
  assert.match(app, /function recognitionBoxPresentation/);
  assert.match(app, /const annotatedCameraBoxes/);
  assert.match(app, /const annotatedResultBoxes/);
  assert.match(app, /index === 0 \? boxPresentation : neutralBox/);
  assert.match(app, /boxes=\{cameraActive \? annotatedCameraBoxes : annotatedResultBoxes\}/);
  assert.match(app, /等待手部区域进入画面/);
  assert.match(app, /正在判断掌心\/手背/);
  assert.match(app, /检测到手背或非掌心，未执行身份识别/);
  assert.match(app, /statusOverlay=\{cameraActive \? <div className="live-camera-status"/);
  assert.doesNotMatch(app, /auto-recognition-state/);
  assert.match(imageStage, /statusOverlay\?: ReactNode/);
  assert.match(styles, /\.image-stage__status-layer\s*\{/);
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

test("live detector polls serially and laptop camera view preserves the full image", () => {
  assert.match(api, /async detectCamera/);
  assert.match(api, /\/detections/);
  assert.match(app, /await api\.detectCamera\([\s\S]*?expectedSession\.token,[\s\S]*?controller\.signal/);
  assert.match(app, /if \(!stopped\) timer = setTimeout\(poll, 500\)/);
  assert.match(app, /const preferredLiveResolution/);
  assert.match(app, /resolutionPixelArea\(second\) - resolutionPixelArea\(first\)/);
  assert.match(app, /onChange=\{\(event\) => selectCamera\(event\.target\.value\)\}/);
  assert.match(app, /live-config-control--upload/);
  assert.match(app, /className="live-upload-action"/);
  assert.doesNotMatch(app, /className="capture-input-row"/);
  assert.match(styles, /\.live-upload-action\s*\{/);
  assert.match(app, /const frameUrl = liveDetection\?\.previewUrl/);
  assert.match(app, /useCameraLease\([\s\S]*?cameraRetryToken/);
  assert.match(app, /cameraActive \? liveDetection\?\.previewUrl \|\| frameUrl : preview/);
  assert.match(app, /coordinateResolution=\{cameraActive \? liveDetection\?\.captureResolution : result\?\.captureResolution\}/);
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
  assert.match(app, /title=\{cameraError \? "摄像头会话失败" : detectionError \? "手掌检测失败"/);
  assert.match(app, /重试摄像头/);
  assert.match(app, /重试检测/);
  assert.doesNotMatch(app, /const cameraError = detectionError/);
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

test("palm classifier is directly selectable and participates in request identity", () => {
  assert.match(app, /掌心分类/);
  assert.match(app, /palm_reject_/);
  assert.match(app, /liveClassifierChoices/);
  assert.match(app, /config\.palmGateId/);
  assert.match(app, /config\.palmGateId,/);
  assert.match(api, /palm_gate_id:\s*config\.palmGateId/);
  assert.match(api, /form\.append\("palm_gate_id", config\.palmGateId\)/);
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
  assert.match(app, /const liveModelChoices = modelOptions\(bootstrap\.models, profile\)/);
  assert.match(app, /const liveDetectorChoices = detectorOptions\(bootstrap\.detectors\)/);
  assert.match(app, /const modelDisabledReason =/);
  assert.match(app, /disabled: Boolean\(reason\)/);
  assert.match(app, /bootstrap\.models\.length \? \[\{ value: "", label: enrollmentModel/);
  assert.match(app, /\.\.\.modelOptions\(bootstrap\.models, bootstrap\.releaseProfile\)/);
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
