/**
 * Ascend 310B debug assistant — Harness host half.
 *
 * Registers five model-facing tools plus two read-only HTTP routes the browser
 * panel uses, and stays useful in every composition: the tools work headless,
 * and only the routes need a Web server.
 *
 * The one design rule that shapes everything here: **the plugin never asserts a
 * board fact it did not read from that board.** Board model, driver, firmware
 * and CANN versions come from a live probe or a saved snapshot. Everything the
 * plugin knows ahead of time — version pairing rules, failure procedures,
 * sample entry points — is labelled `documented`, `inferred` or `untested`.
 *
 * @module dsh-plugin-ascend310b-debug
 */

import { existsSync, readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { dirname, isAbsolute, join, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';


import { assembleReport, indexQuery, indexSampleIndex, loadSampleIndex } from './report.js';
import {
	assessVersionPairing,
	assessUnifiedEnvironment,
	ACCEPTANCE_GATES,
	CANN_RELEASE_LINES,
	OBSERVED_STACKS,
	PLUGIN_DISPLAY_NAME,
	SUPPORTED_SOCS,
	UPGRADE_ORDER
} from './compat.js';
import { buildPlan, renderPlan } from './plan.js';
import { AREAS, ENTRIES } from './knowledge.js';
import { buildAudioProbeScript, buildCameraProbeScript, buildProbeScript, buildSystemProbeScript, parseProbeOutput } from './probe.js';
import { inventoryPath, inventoryTargets, normalizeMac, observeBoard, pruneInventory, readInventory, systemFromFacts, updateInventory, updateJsonFile } from './inventory.js';
import { captureScreenshot, findBrowser } from './capture.js';
import { loadCaseDependencies } from './dependencies.js';
import { installAptPackages, validateAptPackages } from './install.js';
import {
	CAMERA_IMAGE_PATH,
	buildCameraCommand,
	buildMicrophoneCommand,
	buildRecordedPlaybackCommand,
	buildSpeakerCommand,
	normalizeCameraOptions,
	normalizeMicrophoneOptions,
	normalizeRecordedPlaybackOptions,
	normalizeSpeakerOptions,
	parsePeripheralResult,
	peripheralLockKey,
	withPeripheralLock
} from './peripherals.js';
import { discoverNetwork, discoveryOptions, isLocalScanCandidate, parseIPv4, probeCandidate, registerDiscoveryTool, resolveDiscoveryCidrsForScan, tcpProbe } from './discovery.js';
import { SERIAL_PROBE_COMMANDS, runSerialCommand, runSerialProbe, runSerialSystem, validateSerialSettings } from './serial.js';
import {
	appendSerialSessionPhase,
	clearSerialSessionLogs,
	createSerialSessionLog,
	finishSerialSessionLog,
	listSerialSessionLogs,
	persistSerialSessionLog,
	readSerialSessionLog
} from './serial-log.js';
import { execFileCapture, isSafeHost, runLocalScript, runLocalShell, runRemoteScript, runRemoteShell, shellQuote, validateReadOnlyCommand, validateTaskCommand } from './shell.js';
import {
	ensureIdentityFile,
	installPublicKey,
	normalizeIdentityFile,
	redactSshPassword,
	resolveSshPassword,
	runPasswordSshCommand,
	verifyIdentity
} from './ssh-key.js';

const require = createRequire(import.meta.url);

/** Cordis plugin name used by loader diagnostics. */
export const name = 'dsh-plugin-ascend310b-debug';

/** Host services this plugin needs before it may mount. */
export const inject = ['tools'];

/** Read-only panel route: current report, optionally freshly probed. */
const REPORT_PATH = '/ascend310b-debug/report.json';

/** Route that runs the probe against a configured target. */
const PROBE_PATH = '/ascend310b-debug/probe';

/** Route that discovers boards and refreshes the local inventory. */
const DISCOVER_PATH = '/ascend310b-debug/discover';

/** Route that reads network facts from the serial console. */
const SERIAL_PATH = '/ascend310b-debug/serial-probe';
const SERIAL_SESSIONS_PATH = '/ascend310b-debug/serial-sessions';
const SERIAL_SESSION_CLEAR_PATH = '/ascend310b-debug/serial-sessions/clear';

/** Route that explicitly binds a configured target to a discovered board. */
const BIND_PATH = '/ascend310b-debug/bind';

/** Route that checks current SSH reachability without running a board probe. */
const LIVENESS_PATH = '/ascend310b-debug/liveness';

/** Dedicated routes for fixed peripheral actions. */
const CAMERA_REFRESH_PATH = '/ascend310b-debug/camera-refresh';
const CAMERA_PREVIEW_PATH = '/ascend310b-debug/camera-preview';
const AUDIO_REFRESH_PATH = '/ascend310b-debug/audio-refresh';
const SYSTEM_REFRESH_PATH = '/ascend310b-debug/system-refresh';
const CAMERA_CAPTURE_PATH = '/ascend310b-debug/camera-capture';
const MICROPHONE_RECORD_PATH = '/ascend310b-debug/microphone-record';
const SPEAKER_TEST_PATH = '/ascend310b-debug/speaker-test';
const PLAY_RECORDING_PATH = '/ascend310b-debug/play-recording';

/** Maximum stdout kept in a tool response. */
const MAX_EXCERPT = 4000;

/** Curated per-case system-program metadata from data/case-dependencies.json. */
const CASE_DEPENDENCIES = loadCaseDependencies();

/**
 * Enforce the documented HTTP verb and a same-origin boundary for browser
 * actions. Requests without an Origin header are allowed for CLI/tests and
 * same-origin browser navigations; a supplied cross-origin Origin is rejected.
 */
function httpRequestError(request, methods) {
	const method = String(request?.method ?? 'GET').toUpperCase();
	if (!methods.includes(method)) return { status: 405, error: `只允许 ${methods.join('/')} 请求。` };
	if (method !== 'GET' && method !== 'HEAD') {
		const contentType = String(request?.headers?.['content-type'] ?? request?.headers?.['Content-Type'] ?? '');
		if (!/^application\/json(?:\s*;|$)/iu.test(contentType)) {
			return { status: 415, error: '变更请求必须使用 application/json。' };
		}
	}
	const headers = request?.headers ?? {};
	const origin = headers.origin ?? headers.Origin;
	if (origin !== undefined && origin !== null && String(origin) !== '') {
		try {
			const host = String(headers.host ?? headers.Host ?? '');
			if (new URL(String(origin)).host !== host) return { status: 403, error: '拒绝跨源请求。' };
		} catch {
			return { status: 403, error: 'Origin 无效。' };
		}
	}
	const fetchSite = headers['sec-fetch-site'] ?? headers['Sec-Fetch-Site'];
	if (fetchSite !== undefined && !['same-origin', 'none'].includes(String(fetchSite).toLowerCase())) {
		return { status: 403, error: '拒绝非同源浏览器请求。' };
	}
	return null;
}

/** Cached report for the panel, keyed by target id. */
const reportCache = new Map();

/** Persisted board snapshot fields shown by the panel. */
const SAVED_REPORT_FIELDS = [
	'ok',
	'probedAt',
	'generatedAt',
	'cameraUpdatedAt',
	'categoryUpdatedAt',
	'source',
	'target',
	'board',
	'facts',
	'scope',
	'pairing',
	'missingCore',
	'inventoryChange',
	'transport',
	'rawExcerpt'
];

const CATEGORY_FACT_KEYS = Object.freeze({
	system: [
		'hostname', 'ipAddress', 'macAddress', 'machineId', 'boardModel', 'os', 'osVersion', 'kernel', 'arch',
		'soc', 'chipName', 'socTier', 'health', 'temperatureC', 'powerW', 'memoryUsedMb', 'memoryTotalMb',
		'npuSmiPath', 'npuSmiVersion', 'cannVersion', 'cannPackageVersion', 'driverVersion', 'cannLatestPath',
		'ascendDriverPath', 'setEnvPresent', 'atcOnPath', 'aclImport', 'aclImportSourced', 'deviceNodes', 'kernelModules', 'storage'
	],
	camera: ['videoDevices', 'videoDetails', 'videoFormats', 'usbDevices'],
	audio: [
		'soundCards',
		'audioPlayback',
		'audioCapture',
		'audioSinks',
		'audioSources',
		'pulseCards',
		'pulseCardDetails',
		'bluetoothController',
		'bluetoothDevices',
		'bluetoothInfo'
	]
});

/** Saved panel reports are a short-lived diagnostics cache. */
const SAVED_REPORT_RETENTION_MS = 30 * 24 * 60 * 60 * 1000;
const SAVED_REPORT_LIMIT = 50;

/** Local file holding the last successful panel report for each target. */
function savedReportsPath(config) {
	const configured = config?.reportStorePath;
	if (typeof configured === 'string' && configured.trim() !== '') return resolve(configured.trim());
	return join(dirname(inventoryPath(config)), 'ascend310b-reports.json');
}

function readSavedReports(config) {
	const path = savedReportsPath(config);
	if (!existsSync(path)) return {};
	try {
		const parsed = JSON.parse(readFileSync(path, 'utf8'));
		const reports = parsed?.reports !== null && typeof parsed?.reports === 'object' ? parsed.reports : {};
		const cutoff = Date.now() - SAVED_REPORT_RETENTION_MS;
		const retained = Object.fromEntries(
			Object.entries(reports)
				.filter(([, report]) => {
					const observedAt = Date.parse(report?.generatedAt ?? report?.probedAt ?? report?.cameraUpdatedAt ?? '');
					return !Number.isFinite(observedAt) || observedAt >= cutoff;
				})
				.sort((left, right) => {
					const leftAt = Date.parse(left[1]?.generatedAt ?? left[1]?.probedAt ?? '') || 0;
					const rightAt = Date.parse(right[1]?.generatedAt ?? right[1]?.probedAt ?? '') || 0;
					return rightAt - leftAt;
				})
				.slice(0, SAVED_REPORT_LIMIT)
		);
		return retained;
	} catch {
		return {};
	}
}

function readSavedReport(config, targetId) {
	const saved = readSavedReports(config)[targetId];
	return saved !== null && typeof saved === 'object' ? saved : null;
}

function rememberSavedReport(config, value) {
	if (value?.ok !== true || typeof value?.target?.id !== 'string') return;
	try {
		const saved = {};
		for (const field of SAVED_REPORT_FIELDS) {
			if (value[field] !== undefined) saved[field] = value[field];
		}
		saved.target = publicTargets(config).find((target) => target.id === value.target.id) ?? {
			id: value.target.id,
			label: value.target.label ?? value.target.id,
			transport: value.target.transport ?? 'ssh',
			host: value.target.host ?? '',
			user: value.target.user ?? ''
		};
		updateJsonFile(savedReportsPath(config), (store) => {
			if (store.reports === null || typeof store.reports !== 'object' || Array.isArray(store.reports)) store.reports = {};
			store.reports[value.target.id] = saved;
		});
	} catch {
		// A cache-write failure must not discard a probe result already produced.
	}
}

/** Drop stale board facts for one configured target after an identity rebind. */
function forgetSavedReport(config, targetId) {
	if (typeof targetId !== 'string' || targetId === '') return;
	try {
		updateJsonFile(savedReportsPath(config), (store) => {
			if (store.reports === null || typeof store.reports !== 'object' || Array.isArray(store.reports)) return;
			delete store.reports[targetId];
		});
	} catch {
		// Report invalidation is best-effort; reportCache is cleared by the caller.
	}
}

/**
 * Resolve the repository root from the call argument, plugin config, or
 * environment. No checkout path is baked in: a hardcoded root would silently
 * index the wrong repository.
 *
 * @param {object} config - plugin configuration.
 * @param {string} [argument] - per-call override.
 * @returns {string} absolute repository root.
 * @throws {Error} when nothing is configured.
 */
function resolveRepoRoot(config, argument) {
	if (typeof argument === 'string' && argument.trim() !== '') return argument.trim();
	if (typeof config?.repoRoot === 'string' && config.repoRoot.trim() !== '') return config.repoRoot.trim();
	const fromEnv = process.env.DSH_ASCEND310B_ROOT;
	if (typeof fromEnv === 'string' && fromEnv.trim() !== '') return fromEnv.trim();
	throw new Error(
		'dsh-plugin-ascend310b-debug: 未配置教材仓库根目录。请任选其一——' +
			'① 给工具传 repoRoot 参数；' +
			'② 在 profile 的 cordis.patch.yml 里为 id `dsh-plugin-ascend310b-debug` 设置 config.repoRoot；' +
			'③ 设置环境变量 DSH_ASCEND310B_ROOT。'
	);
}

/** Normalize a host for target/inventory matching. */
function normalizedHost(value) {
	return String(value ?? '').trim().toLowerCase().replace(/\.$/, '');
}

/** Whether a discovered target carries a MAC alias. */
function entryHasMac(entry, mac) {
	const wanted = normalizeMac(mac);
	if (wanted === null) return false;
	return [entry?.mac, ...(Array.isArray(entry?.macs) ? entry.macs : [])]
		.map(normalizeMac)
		.some((candidate) => candidate === wanted);
}

/** Merge discovered metadata into one configured target. */
function attachDiscovered(target, entry) {
	target.mac = target.mac ?? entry.mac ?? null;
	target.macs = [...new Set([...(target.macs ?? []), ...(entry.macs ?? []), target.mac, entry.mac].filter(Boolean))];
	target.memoryUsedMb = entry.memoryUsedMb ?? target.memoryUsedMb ?? null;
	target.memoryTotalMb = entry.memoryTotalMb ?? target.memoryTotalMb ?? null;
	target.discoveredId = target.discoveredId ?? entry.id ?? null;
	target.observedIp = target.observedIp ?? entry.host ?? null;
	target.hostname = target.hostname ?? entry.hostname ?? null;
	target.port = target.port ?? entry.port ?? null;
	target.user = target.user ?? entry.user ?? null;
	target.workdir = target.workdir ?? entry.workdir ?? null;
	target.identityFile = target.identityFile ?? entry.identityFile ?? null;
	// Discovery is a live network observation. Prefer its concrete IPv4 for
	// execution so a stale .local or DHCP address does not outlive the scan.
	if (entry.recent === true && typeof entry.host === 'string' && parseIPv4(entry.host) !== null) target.host = entry.host;
	target.lastSeen = target.lastSeen ?? entry.lastSeen ?? null;
	target.systemObservedAt = target.systemObservedAt ?? entry.systemObservedAt ?? null;
	target.authMethod = target.authMethod ?? entry.authMethod ?? null;
	if (entry.authMethod) target.passwordless = entry.passwordless === true;
	target.authVerifiedAt = target.authVerifiedAt ?? entry.authVerifiedAt ?? null;
	return target;
}

/** Normalize the configured target list into a lookup table. */
function targetTable(config) {
	const table = new Map();
	const configured = Array.isArray(config?.targets) ? config.targets : [];
	for (const entry of configured) {
		if (typeof entry?.id !== 'string' || entry.id.trim() === '') continue;
		if (table.has(entry.id)) throw new Error(`开发板target id重复：${entry.id}`);
		const transport = entry.transport === 'local' ? 'local' : 'ssh';
		const host = transport === 'local' ? 'localhost' : String(entry.host ?? '');
		table.set(entry.id, {
			id: entry.id,
			label: typeof entry.label === 'string' && entry.label !== '' ? entry.label : entry.id,
			transport,
			host,
			hostname: null,
			mac: normalizeMac(entry.mac),
			discoveredId: null,
			observedIp: null,
			lastSeen: null,
			systemObservedAt: null,
			authMethod: null,
			passwordless: false,
			authVerifiedAt: null,
			user: typeof entry.user === 'string' && entry.user.trim() !== '' ? entry.user.trim() : null,
			port: Number.isInteger(entry.port) ? entry.port : null,
			identityFile: typeof entry.identityFile === 'string' ? entry.identityFile : null,
			workdir: typeof entry.workdir === 'string' ? entry.workdir : null,
			note: typeof entry.note === 'string' ? entry.note : null,
			isConfigured: true
		});
	}
	const inventory = readInventory(inventoryPath(config));
	const bindings = inventory.preferences?.bindings !== null && typeof inventory.preferences?.bindings === 'object'
		? inventory.preferences.bindings
		: {};
	const sshIdentityFiles = inventory.preferences?.sshIdentityFiles !== null && typeof inventory.preferences?.sshIdentityFiles === 'object'
		? inventory.preferences.sshIdentityFiles
		: {};
	const targetPasswordless = inventory.preferences?.sshPasswordless !== null && typeof inventory.preferences?.sshPasswordless === 'object'
		? inventory.preferences.sshPasswordless
		: {};
	for (const target of table.values()) {
		if (target.identityFile !== null) continue;
		const stored = sshIdentityFiles[target.id];
		if (typeof stored === 'string' && stored.trim() !== '') target.identityFile = stored.trim();
		if (targetPasswordless[target.id] === true) target.passwordless = true;
	}
	const discovered = inventoryTargets(
		inventory,
		typeof config?.discovery?.user === 'string' ? config.discovery.user.trim() : null
	).map((entry) => ({ ...entry, identityFile: sshIdentityFiles[entry.id] ?? entry.identityFile })).sort((left, right) => {
		const leftAt = Date.parse(left.lastSeen ?? '') || 0;
		const rightAt = Date.parse(right.lastSeen ?? '') || 0;
		return rightAt - leftAt;
	});
	const merged = new Set();
	const boundEntries = new Set();
	const boundDiscoveredIds = new Set();
	for (const [configuredId, discoveredId] of Object.entries(bindings)) {
		if (boundDiscoveredIds.has(discoveredId)) continue;
		const configuredTarget = table.get(configuredId);
		const entry = discovered.find((candidate) => candidate.id === discoveredId);
		if (configuredTarget === undefined || entry === undefined) continue;
		// An explicit user binding overrides a stale configured MAC. This is the
		// only path that may attach a different MAC set to a configured target.
		configuredTarget.mac = null;
		configuredTarget.macs = [];
		attachDiscovered(configuredTarget, entry);
		merged.add(configuredId);
		boundEntries.add(entry.id);
		boundDiscoveredIds.add(discoveredId);
	}
	const hostnameCounts = new Map();
	const configuredIdCounts = new Map();
	for (const entry of discovered) {
		const hostname = normalizedHost(entry.hostname);
		if (hostname !== '') hostnameCounts.set(hostname, (hostnameCounts.get(hostname) ?? 0) + 1);
		if (entry.configuredId) configuredIdCounts.set(entry.configuredId, (configuredIdCounts.get(entry.configuredId) ?? 0) + 1);
	}
	for (const entry of discovered) {
		if (boundEntries.has(entry.id)) continue;
		const configuredTarget = entry.configuredId ? table.get(entry.configuredId) : undefined;
		const configuredIsUnique = entry.configuredId ? configuredIdCounts.get(entry.configuredId) === 1 : false;
		if (
			configuredTarget !== undefined &&
			!merged.has(entry.configuredId) &&
			(configuredTarget.mac !== null
				? entryHasMac(entry, configuredTarget.mac)
				: configuredIsUnique)
		) {
			attachDiscovered(configuredTarget, entry);
			merged.add(entry.configuredId);
			continue;
		}
		const hostNames = [entry.host, entry.hostname, entry.hostname ? `${entry.hostname}.local` : null]
			.map(normalizedHost)
			.filter(Boolean);
		const hostnameIsUnique = normalizedHost(entry.hostname) !== '' && hostnameCounts.get(normalizedHost(entry.hostname)) === 1;
		const target = [...table.values()].find(
			(candidate) =>
				candidate.transport === 'ssh' &&
				!merged.has(candidate.id) &&
				hostNames.includes(normalizedHost(candidate.host)) &&
				(candidate.mac !== null
					? entryHasMac(entry, candidate.mac)
					: hostnameIsUnique)
		);
		if (target !== undefined) {
			attachDiscovered(target, entry);
			merged.add(target.id);
		} else if (!table.has(entry.id) && entry.recent === true) {
			table.set(entry.id, entry);
		}
	}
	// Discovered targets are inserted after the configured entries. Apply the
	// persisted identity preference once more so `ascend_ssh_key_setup` also
	// makes the newly discovered board immediately usable.
	for (const target of table.values()) {
		if (target.identityFile !== null && target.identityFile !== undefined) continue;
		const stored = sshIdentityFiles[target.id];
		if (typeof stored === 'string' && stored.trim() !== '') target.identityFile = stored.trim();
		if (targetPasswordless[target.id] === true) target.passwordless = true;
	}
	return table;
}

/**
 * Resolve which board to talk to.
 *
 * Priority: explicit argument, environment default, configured default, then a
 * single configured target. Two configured boards with no default is a
 * mistake the user must resolve, so the error names the candidates instead of
 * picking one.
 *
 * @param {object} config - plugin configuration.
 * @param {string} [argument] - configured id or configured `user@host` selector.
 * @returns {object} resolved target.
 * @throws {Error} when the selector is unknown or ambiguous.
 */
export function resolveTarget(config, argument) {
	const table = targetTable(config);
	const requested = typeof argument === 'string' && argument.trim() !== '' ? argument.trim() : null;
	if (requested !== null) {
		const named = table.get(requested);
		if (named !== undefined) return named;
		for (const candidate of table.values()) {
			if (`${candidate.user ? `${candidate.user}@` : ''}${candidate.host}` === requested) return candidate;
		}
		if (requested === 'local') return { id: 'local', label: '本机（无 NPU）', transport: 'local', host: 'localhost' };
		throw new Error(
			`dsh-plugin-ascend310b-debug: 未配置目标 ${requested}。已配置：${[...table.keys()].join('、') || '（无）'}；` +
				'也可以用 `local` 在本机执行（本机没有 NPU 运行时）。'
		);
	}
	const fromEnv = process.env.DSH_ASCEND310B_TARGET;
	if (typeof fromEnv === 'string' && fromEnv.trim() !== '') return resolveTarget(config, fromEnv.trim());
	const defaultId = typeof config?.defaultTarget === 'string' ? config.defaultTarget.trim() : '';
	if (defaultId !== '') return resolveTarget(config, defaultId);
	if (table.size === 1) return [...table.values()][0];
	if (table.size === 0) return { id: 'local', label: '本机（无 NPU）', transport: 'local', host: 'localhost' };
	throw new Error(
		'dsh-plugin-ascend310b-debug: 配置了多个开发板但没有默认值。请给工具传 target 参数，或在 profile 配置里设置 config.defaultTarget。' +
			`候选：${[...table.keys()].join('、')}`
	);
}

/** Persist the verified identity-file choice without editing the profile YAML. */
function rememberSshIdentity(config, targetId, identityFile) {
	updateInventory(inventoryPath(config), (inventory) => {
		const preferences = inventory.preferences !== null && typeof inventory.preferences === 'object' && !Array.isArray(inventory.preferences)
			? inventory.preferences
			: {};
		const identities = preferences.sshIdentityFiles !== null && typeof preferences.sshIdentityFiles === 'object' && !Array.isArray(preferences.sshIdentityFiles)
			? preferences.sshIdentityFiles
			: {};
		identities[targetId] = identityFile;
		preferences.sshIdentityFiles = identities;
		const passwordless = preferences.sshPasswordless !== null && typeof preferences.sshPasswordless === 'object' && !Array.isArray(preferences.sshPasswordless)
			? preferences.sshPasswordless
			: {};
		passwordless[targetId] = true;
		preferences.sshPasswordless = passwordless;
		inventory.preferences = preferences;
	});
}

/**
 * Generate or reuse one local key, authorize its public half for the fixed
 * HwHiAiUser account, and prove that BatchMode authentication now works.
 */
async function provisionSshIdentity(config, { targetSelector, identityFile, dryRun = false, signal }) {
	const target = resolveTarget(config, targetSelector);
	if (target.transport !== 'ssh') throw new Error('免密登录只适用于SSH开发板target。');
	if (target.user !== 'HwHiAiUser') {
		throw new Error(`开发板管理员账号不是HwHiAiUser（当前为${target.user ?? '未配置'}），不能按固定账号策略配置免密登录。`);
	}
	const privateKey = normalizeIdentityFile(identityFile ?? target.identityFile, config);
	const publicKey = `${privateKey}.pub`;
	const password = resolveSshPassword(config, (config.targets ?? []).find((entry) => entry.id === target.id) ?? target);
	const keyExists = existsSync(privateKey);
	if (dryRun) {
		return {
			ok: true,
			dryRun: true,
			executed: false,
			target,
			identityFile: privateKey,
			publicKey,
			keyExists,
			keyGenerated: false,
			passwordAvailable: password !== null,
			alreadyVerified: false,
			verified: false,
			message: keyExists
				? '将验证现有密钥；若未授权，则使用profile密码追加一次公钥。'
				: '将生成Ed25519密钥，并使用profile密码追加一次公钥。'
		};
	}
	if (keyExists) {
		const existing = await verifyIdentity(target, privateKey, { signal });
		if (existing.code === 0) {
			rememberSshIdentity(config, target.id, privateKey);
			return {
				ok: true,
				dryRun: false,
				executed: false,
				target,
				identityFile: privateKey,
				publicKey,
				keyExists: true,
				keyGenerated: false,
				passwordAvailable: password !== null,
				alreadyVerified: true,
				verified: true,
				message: '现有SSH密钥已经可以免密登录，无需修改开发板。'
			};
		}
	}
	if (password === null) {
		throw new Error('profile未配置sshPassword、serial.password或sudoPassword，无法完成首次公钥登记。');
	}
	const key = await ensureIdentityFile(privateKey);
	const installed = await installPublicKey(target, privateKey, password, { config, signal });
	if (installed.code !== 0) {
		const detail = redactSshPassword(installed.stderr || installed.stdout || installed.error || '密码认证失败', password);
		throw new Error(`SSH公钥登记失败：${detail}`);
	}
	const verified = await verifyIdentity(target, privateKey, { signal });
	if (verified.code !== 0) {
		const detail = redactSshPassword(verified.stderr || verified.stdout || verified.error || 'BatchMode验证失败', password);
		throw new Error(`公钥已提交但免密验证失败：${detail}`);
	}
	rememberSshIdentity(config, target.id, privateKey);
	return {
		ok: true,
		dryRun: false,
		executed: true,
		target,
		identityFile: privateKey,
		publicKey,
		keyExists: true,
		keyGenerated: key.generated,
		passwordAvailable: true,
		alreadyVerified: false,
		verified: true,
		message: 'SSH公钥已登记，BatchMode免密登录验证通过。'
	};
}

/** Targets for panel display, without secrets. */
function publicTargets(config) {
	const table = targetTable(config);
	const defaultId = typeof config?.defaultTarget === 'string' ? config.defaultTarget : null;
	return [...table.values()].map((target) => ({
		id: target.id,
		label: target.label,
		transport: target.transport,
		host: target.host,
		hostname: target.hostname ?? null,
		mac: target.mac ?? null,
		macs: Array.isArray(target.macs) ? target.macs : (target.mac ? [target.mac] : []),
		memoryUsedMb: target.memoryUsedMb ?? null,
		memoryTotalMb: target.memoryTotalMb ?? null,
		discoveredId: target.discoveredId ?? null,
		observedIp: target.observedIp ?? null,
		lastSeen: target.lastSeen ?? null,
		systemObservedAt: target.systemObservedAt ?? null,
		authMethod: target.authMethod ?? null,
		passwordless: target.passwordless === true,
		authVerifiedAt: target.authVerifiedAt ?? null,
		user: target.user,
		port: target.port,
		isDefault: target.id === defaultId,
		isConfigured: target.isConfigured === true,
		note: target.note
	}));
}

/** All MAC aliases attached to one liveness result. */
function livenessMacs(entry) {
	return [...new Set([entry?.mac, ...(Array.isArray(entry?.macs) ? entry.macs : [])]
		.map(normalizeMac)
		.filter(Boolean))];
}

/**
 * A hostname and an IP can reach the same SSH endpoint. Count that endpoint
 * once for online lamps, while keeping both identity records visible as a
 * conflict that requires an explicit binding. Never merge their MACs here.
 */
function annotateLivenessEndpoints(results) {
	const groups = new Map();
	for (const result of results) {
		if (result.online !== true || typeof result.remoteAddress !== 'string' || result.remoteAddress === '') continue;
		const endpoint = `${result.remoteAddress}:${result.port ?? 22}`;
		result.endpoint = endpoint;
		const group = groups.get(endpoint) ?? [];
		group.push(result);
		groups.set(endpoint, group);
	}
	const conflicts = [];
	for (const [endpoint, group] of groups) {
		if (group.length < 2) continue;
		const canonical = group.find((entry) => entry.isConfigured !== true && livenessMacs(entry).length > 0) ?? group[0];
		const targetIds = group.map((entry) => entry.id);
		for (const entry of group) {
			entry.sameEndpointTargetIds = targetIds.filter((id) => id !== entry.id);
			if (entry.id === canonical.id) continue;
			entry.duplicateOf = canonical.id;
			const observed = livenessMacs(entry);
			const expected = livenessMacs(canonical);
			entry.identityConflict = observed.length > 0 && expected.length > 0 && !observed.some((mac) => expected.includes(mac));
		}
		if (group.some((entry) => entry.duplicateOf !== undefined && entry.identityConflict === true)) {
			conflicts.push({ endpoint, targetIds });
		}
	}
	return { targets: results, conflicts };
}

/**
 * Check whether each selected target accepts an SSH connection right now.
 *
 * This is intentionally a transport-level liveness check: a green result means
 * "SSH port reachable", not "the full 310B environment passed". Full identity
 * and environment evidence still come from ascend_probe.
 */
async function checkTargetLiveness(config, { targetIds = null, timeoutMs = 1500 } = {}) {
	const table = targetTable(config);
	const requested = Array.isArray(targetIds) && targetIds.length > 0
		? new Set(targetIds.map(String))
		: null;
	const targets = [...table.values()].filter((target) => requested === null || requested.has(target.id));
	const effectiveTimeout = Math.max(250, Math.min(Number(timeoutMs) || 1500, 5000));
	const results = await Promise.all(targets.map(async (target) => {
		const identity = {
			mac: target.mac ?? null,
			macs: Array.isArray(target.macs) ? target.macs : [],
			isConfigured: target.isConfigured === true
		};
		if (target.transport === 'local') {
			return { id: target.id, host: target.host, port: null, ...identity, online: true, state: 'local', reason: '本机目标。' };
		}
		if (!isSafeHost(target.host)) {
			return { id: target.id, host: target.host, port: target.port ?? 22, ...identity, online: false, state: 'invalid', reason: '目标地址无效。' };
		}
		const port = Number.isInteger(target.port) ? target.port : 22;
		const probe = await tcpProbe(target.host, port, effectiveTimeout);
		return {
			id: target.id,
			host: target.host,
			port,
			...identity,
			remoteAddress: probe.remoteAddress,
			online: probe.open,
			state: probe.open ? 'ssh-open' : 'unreachable',
			reason: probe.open ? `SSH ${target.host}:${port} 可达。` : `SSH ${target.host}:${port} 不可达。`
		};
	}));
	const annotated = annotateLivenessEndpoints(results);
	return {
		checkedAt: new Date().toISOString(),
		timeoutMs: effectiveTimeout,
		...annotated
	};
}

/**
 * Probe addresses learned over serial and merge the result into the MAC-keyed
 * inventory. The serial observation is retained even when SSH is unavailable.
 */
export async function discoverSerialBoard(serial, config, { signal = null, onEvent = null } = {}) {
	const candidates = [];
	const seen = new Set();
	for (const value of [serial.ipAddress, ...(serial.hostnameIps ?? []), ...(serial.interfaces ?? []).map((entry) => entry.ipv4)]) {
		if (typeof value !== 'string') continue;
		const numeric = parseIPv4(value);
		if (numeric === null || !isLocalScanCandidate(numeric)) continue;
		if (/^(?:127\.|169\.254\.|172\.17\.)/u.test(value) || seen.has(value)) continue;
		seen.add(value);
		candidates.push(value);
	}
	const inventoryFile = inventoryPath(config);
	const sshPort = Number.isInteger(config?.discovery?.port) ? config.discovery.port : 22;
	const systemObservedAt = serial.system ? new Date().toISOString() : null;
	const serialObservation = {
		status: 'reachable',
		port: serial.port,
		user: serial.user,
		ip: candidates[0] ?? null,
		hostname: serial.hostname
	};
	const found = [];
	const errors = [];
	let matched = null;
	for (const ip of candidates) {
		if (signal?.aborted === true) throw Object.assign(new Error('串口后的 SSH 验证已取消。'), { code: 'ABORT_ERR' });
		onEvent?.({ at: new Date().toISOString(), phase: 'ssh-verify', status: 'running', detail: `trying SSH ${ip}:${sshPort}`, data: { ip, port: sshPort } });
		try {
			const candidate = await probeCandidate({ host: ip, user: 'HwHiAiUser', port: sshPort, timeoutMs: 20000, light: true, signal });
			if (candidate.ok === true && candidate.scope?.applicable === true) {
				matched = { ip, candidate };
				break;
			}
			if (candidate.ok !== true) {
				errors.push(`${ip}: ${candidate.error}`);
				onEvent?.({ at: new Date().toISOString(), phase: 'ssh-verify', status: 'failed', detail: `${ip}: ${candidate.error}`, data: { ip, port: sshPort } });
			}
		} catch (error) {
			if (error?.code === 'ABORT_ERR' || signal?.aborted === true) throw error;
			errors.push(`${ip}: ${String(error?.message ?? error)}`);
			onEvent?.({ at: new Date().toISOString(), phase: 'ssh-verify', status: 'failed', detail: `${ip}: ${String(error?.message ?? error)}`, data: { ip, port: sshPort } });
		}
	}
	if (matched !== null || (typeof serial.macAddress === 'string' && serial.macAddress !== '')) {
		updateInventory(inventoryFile, (inventory) => {
			if (matched !== null) {
				serialObservation.ip = matched.ip;
				const observed = observeBoard(inventory, {
					ip: matched.ip,
					user: 'HwHiAiUser',
					mac: matched.candidate.mac,
					macs: matched.candidate.macs,
					interfaceMacs: matched.candidate.interfaceMacs,
					hostname: matched.candidate.hostname,
					port: sshPort,
					system: serial.system ?? matched.candidate.system,
					systemObservedAt,
					serial: serialObservation
				});
				found.push({
					id: observed.board.id,
					mac: observed.board.mac,
					ip: observed.board.lastIp,
					hostname: observed.board.hostname,
					model: observed.board.system.boardModel,
					soc: observed.board.system.soc,
					tier: observed.board.system.tier,
					driver: observed.board.system.driverVersion,
					cann: observed.board.system.cannVersion,
					status: observed.status,
					identity: 'mac',
					loadable: true,
					sshAvailable: true
				});
				return;
			}
			const serialMac = normalizeMac(serial.macAddress);
			const existing = Object.values(inventory.boards ?? {}).find(
				(board) => board !== null && [board.mac, ...(Array.isArray(board.macs) ? board.macs : [])].map(normalizeMac).includes(serialMac)
			) ?? inventory.boards?.[serial.macAddress] ?? null;
			const observed = observeBoard(inventory, {
				ip: candidates[0] ?? null,
				user: 'HwHiAiUser',
				mac: serial.macAddress,
				macs: [serial.macAddress],
				hostname: serial.hostname,
				port: sshPort,
				system: serial.system ?? existing?.system,
				systemObservedAt,
				serial: serialObservation,
				clearIp: candidates.length === 0
			});
			found.push({
				id: observed.board.id,
				mac: observed.board.mac,
				ip: serialObservation.ip,
				hostname: observed.board.hostname,
				model: observed.board.system.boardModel,
				soc: observed.board.system.soc,
				tier: observed.board.system.tier,
				driver: observed.board.system.driverVersion,
				cann: observed.board.system.cannVersion,
				status: observed.status,
				identity: 'serial-mac',
				loadable: false,
				sshAvailable: false
			});
			errors.push(
				`串口 ${serial.port}: 已按 MAC ${serial.macAddress} 发现开发板；当前没有已确认的SSH IPv4，记录为仅串口可见，不能作为SSH target加载。`
			);
		});
	}
	return { found, errors, inventoryPath: inventoryFile, serial: serialObservation };
}

/** Remember the last board selected in the panel without changing the profile. */
function rememberLastTarget(config, targetId) {
	if (typeof targetId !== 'string' || targetId.trim() === '') return;
	try {
		updateInventory(inventoryPath(config), (inventory) => {
			if (inventory.preferences?.lastTarget === targetId) return;
			inventory.preferences = { ...(inventory.preferences ?? {}), lastTarget: targetId };
		});
	} catch {
		// A read-only or unavailable inventory must not break report loading.
	}
}

/** Store an explicit user binding between a configured target and a discovered board. */
function rememberBinding(config, configuredId, discoveredId) {
	const configuredTargets = Array.isArray(config?.targets) ? config.targets : [];
	if (!configuredTargets.some((target) => target?.id === configuredId)) {
		throw new Error(`未找到配置目标：${configuredId}`);
	}
	const invalidatedConfiguredIds = new Set([configuredId]);
	updateInventory(inventoryPath(config), (inventory) => {
		const board = Object.values(inventory.boards ?? {}).find((candidate) => candidate?.id === discoveredId);
		if (board === undefined) throw new Error(`未找到开发板记录：${discoveredId}`);
		const bindings = { ...(inventory.preferences?.bindings ?? {}) };
		for (const [candidateConfiguredId, candidateDiscoveredId] of Object.entries(bindings)) {
			if (candidateDiscoveredId === discoveredId && candidateConfiguredId !== configuredId) {
				delete bindings[candidateConfiguredId];
				invalidatedConfiguredIds.add(candidateConfiguredId);
			}
		}
		for (const candidate of Object.values(inventory.boards ?? {})) {
			if (candidate?.id === discoveredId) continue;
			if (candidate?.configuredId === configuredId || (candidate?.configuredId && bindings[candidate.configuredId] === undefined)) {
				invalidatedConfiguredIds.add(candidate.configuredId);
				candidate.configuredId = null;
			}
		}
		board.configuredId = configuredId;
		bindings[configuredId] = discoveredId;
		inventory.preferences = {
			...(inventory.preferences ?? {}),
			bindings
		};
	});
	for (const targetId of invalidatedConfiguredIds) forgetSavedReport(config, targetId);
}

/** Public inventory summaries for the Assets tab (never expose SSH secrets). */
function publicInventory(config) {
	const inventory = readInventory(inventoryPath(config));
	const bindings = inventory.preferences?.bindings !== null && typeof inventory.preferences?.bindings === 'object'
		? inventory.preferences.bindings
		: {};
	const configuredIds = new Set(
		(Array.isArray(config?.targets) ? config.targets : [])
			.map((target) => target?.id)
			.filter((id) => typeof id === 'string' && id !== '')
	);
	const boundBoardIds = new Map(
		Object.entries(bindings)
			.filter(([configuredId]) => configuredIds.has(configuredId))
			.map(([configuredId, boardId]) => [boardId, configuredId])
	);
	return Object.values(inventory.boards ?? {})
		.filter((board) => board !== null && typeof board === 'object')
		.map((board) => {
			const latestChange = Array.isArray(board.changes) && board.changes.length > 0
				? board.changes[board.changes.length - 1]
				: null;
			const boundConfiguredId = boundBoardIds.get(board.id) ?? null;
			const rawConfiguredId = configuredIds.has(board.configuredId) ? board.configuredId : null;
			const staleConfiguredId = rawConfiguredId && bindings[rawConfiguredId] && bindings[rawConfiguredId] !== board.id
				? null
				: rawConfiguredId;
			return {
				id: board.id,
				mac: board.mac ?? null,
				macs: Array.isArray(board.macs) ? board.macs : (board.mac ? [board.mac] : []),
				hostname: board.hostname ?? null,
				lastIp: board.lastIp ?? null,
				model: board.system?.boardModel ?? null,
				soc: board.system?.soc ?? null,
				tier: board.system?.tier ?? null,
				// Version fields without a recorded full-probe timestamp are
				// inventory history, not current board evidence.
				driver: board.systemObservedAt ? board.system?.driverVersion ?? null : null,
				cann: board.systemObservedAt ? board.system?.cannVersion ?? null : null,
				memoryUsedMb: board.system?.memoryUsedMb ?? null,
				memoryTotalMb: board.system?.memoryTotalMb ?? null,
				firstSeen: board.firstSeen ?? null,
				lastSeen: board.lastSeen ?? null,
				systemObservedAt: board.systemObservedAt ?? null,
				lastChangeAt: board.lastChangeAt ?? null,
				configuredId: boundConfiguredId ?? staleConfiguredId,
				serial: board.serial ?? null,
				authMethod: board.auth?.method ?? null,
				passwordless: board.auth?.passwordless === true,
				authVerifiedAt: board.auth?.lastVerifiedAt ?? null,
				changesCount: Array.isArray(board.changes) ? board.changes.length : 0,
				latestChange: latestChange === null
					? null
					: {
							at: latestChange.at,
							fromIp: latestChange.fromIp ?? null,
							toIp: latestChange.toIp ?? null,
							fields: (latestChange.fields ?? []).map((field) => ({
								name: field.name,
								from: field.from ?? null,
								to: field.to ?? null
							}))
						}
			};
		})
		.sort((left, right) => String(right.lastSeen ?? '').localeCompare(String(left.lastSeen ?? '')));
}

/** Flatten probe output into the JSON-safe shape the tools return. */
function serializeEnvironment(environment) {
	const facts = {};
	for (const [key, fact] of Object.entries(environment.facts ?? {})) {
		facts[key] = {
			value: fact.value === undefined || fact.value === null
				? null
				: typeof fact.value === 'object'
					? fact.value
					: String(fact.value),
			source: fact.source ?? '',
			evidence: fact.evidence === undefined || fact.evidence === null ? '' : String(fact.evidence),
			evidenceLabel: fact.evidenceLabel ?? 'board-output'
		};
	}
	return { facts, board: environment.board ?? null, missingCore: environment.missingCore ?? [], sections: environment.sections ?? {} };
}

/** Read one file as text, returning null instead of throwing. */
function readText(path) {
	try {
		return readFileSync(path, 'utf8');
	} catch {
		return null;
	}
}

/** Read one JSON file, returning null instead of throwing. */
function readJson(path) {
	const text = readText(path);
	if (text === null) return null;
	try {
		return JSON.parse(text);
	} catch {
		return null;
	}
}

/** Resolve a path against the repository root without escaping it. */
function resolveInside(root, candidate) {
	if (typeof candidate !== 'string' || candidate.trim() === '') return null;
	const normalizedRoot = resolve(root);
	const absolute = isAbsolute(candidate) ? resolve(candidate) : resolve(normalizedRoot, candidate);
	const relative = absolute.slice(normalizedRoot.length);
	return absolute !== normalizedRoot && (relative.startsWith('\\') || relative.startsWith('/')) ? absolute : null;
}

/**
 * Load the sample index.
 *
 * A configured checkout is authoritative: scanning its `samples/` tree keeps
 * `ascend_sample_index` and `ascend_debug_plan` aligned with the code the user
 * is actually reading. The packaged JSON remains the fallback for a copied
 * installation without a checkout, so the plugin still works after a file-copy
 * install.
 */
function readSampleIndex(repoRoot) {
	const moduleRoot = dirname(fileURLToPath(import.meta.url));
	if (typeof repoRoot === 'string' && repoRoot.trim() !== '') {
		const samplesRoot = join(resolve(repoRoot), 'samples');
		if (existsSync(samplesRoot)) {
			const live = indexSampleIndex({
				root: samplesRoot,
				caseIndex: readJson(join(samplesRoot, 'case-index.json'))
			});
			if (live.entries.length > 0) return live;
		}
	}
	const candidates = [resolve(join(moduleRoot, '..', 'data', 'sample-index.json'))];
	for (const candidate of candidates) {
		if (candidate === null) continue;
		const parsed = readJson(candidate);
		if (parsed !== null) {
			try {
				return loadSampleIndex(parsed);
			} catch {
				// A malformed index should not take the tool down; fall through to a scan.
			}
		}
	}
	return indexSampleIndex({ root: join(repoRoot ?? process.cwd(), 'samples') });
}

/**
 * Build the sample index for a repository, degrading instead of throwing.
 *
 * The route handlers and the plan tool all want the index, but a composition
 * without `config.repoRoot` is still allowed to work: the shipped snapshot is
 * indexed from the package itself, so only the live rescan needs the checkout.
 *
 * @param {object} config - plugin configuration.
 * @param {string} [argument] - per-call root override.
 * @returns {{index: object, repoRoot: string|null, note: string|null}} index result.
 */
function sampleIndexFor(config, argument) {
	try {
		const repoRoot = resolveRepoRoot(config, argument);
		return { index: readSampleIndex(repoRoot), repoRoot, note: null };
	} catch (error) {
		return { index: readSampleIndex(process.cwd()), repoRoot: null, note: String(error?.message ?? error) };
	}
}

const REMOTE_WORKSPACE_ROOT = '/home/HwHiAiUser/Documents/Ascend310/workspaces';
const REMOTE_DEPLOYMENT_ROOT = '/home/HwHiAiUser/Documents/Ascend310/deployments';
const REMOTE_ASSET_ROOT = '/home/HwHiAiUser/Documents/Ascend310/assets';
const REMOTE_DEBUG_TMP_ROOT = '/tmp/ascend310b-debug';

/** Check whether a POSIX path is inside an allowed remote root. */
function isRemotePathInside(root, candidate) {
	const normalizedRoot = root.replace(/\/+$/, '');
	const normalizedCandidate = candidate.replace(/\/+$/, '');
	return normalizedCandidate === normalizedRoot || normalizedCandidate.startsWith(`${normalizedRoot}/`);
}

/** Require the single configured board workspace root. */
function configuredWorkspace(target) {
	const workdir = typeof target?.workdir === 'string' ? target.workdir.trim().replace(/\/+$/, '') : '';
	if (workdir === '') {
		throw new Error(`目标必须配置 workdir=${REMOTE_WORKSPACE_ROOT}；任务不会回退到开发板 home。`);
	}
	if (workdir !== REMOTE_WORKSPACE_ROOT) {
		throw new Error(`目标 workdir 必须严格为 ${REMOTE_WORKSPACE_ROOT}，收到 ${workdir}。`);
	}
	return workdir;
}

/** Resolve a task cwd to the configured workspace, a release, or fixed debug temporary root. */
function resolveTaskCwd(target, requested, { requireWorkspace = true } = {}) {
	if (target?.transport === 'local') throw new Error('板端任务不允许 local target。');
	const configured = typeof target?.workdir === 'string' ? target.workdir.trim().replace(/\/+$/u, '') : '';
	const workspace = requireWorkspace
		? configuredWorkspace(target)
		: configured === REMOTE_WORKSPACE_ROOT
			? configured
			: null;
	if (typeof requested !== 'string' || requested.trim() === '') {
		return workspace ?? REMOTE_DEBUG_TMP_ROOT;
	}
	const candidate = requested.trim().replace(/\/+$/u, '');
	if (!candidate.startsWith('/') || candidate.split('/').includes('..')) {
		throw new Error('任务 cwd 必须是开发板上的绝对 POSIX 路径，且不能包含 ..。');
	}
	const allowedRoots = [workspace, REMOTE_DEPLOYMENT_ROOT, REMOTE_DEBUG_TMP_ROOT].filter(Boolean);
	if (!allowedRoots.some((root) => isRemotePathInside(root, candidate))) {
		throw new Error(`任务 cwd 必须位于 ${workspace ?? REMOTE_DEBUG_TMP_ROOT}、${REMOTE_DEPLOYMENT_ROOT} 或 ${REMOTE_DEBUG_TMP_ROOT} 下。`);
	}
	return candidate;
}

/** Join a remote POSIX path with a relative destination. */
function remotePath(cwd, value) {
	if (typeof value !== 'string' || value.trim() === '') throw new Error('下载目标路径为空。');
	const candidate = value.trim();
	if (candidate.split('/').includes('..')) throw new Error('下载目标不能包含 ..。');
	return candidate.startsWith('/') ? candidate : `${cwd.replace(/\/+$/, '')}/${candidate}`;
}

/** Restrict downloads to the workspace, controlled assets, or plugin temporary evidence. */
function resolveDownloadDestination(target, cwd, value) {
	const workspace = configuredWorkspace(target);
	const destination = remotePath(cwd, value).replace(/\/+$/, '');
	const allowedRoots = [workspace, REMOTE_ASSET_ROOT, REMOTE_DEBUG_TMP_ROOT];
	if (!allowedRoots.some((root) => isRemotePathInside(root, destination))) {
		throw new Error(`下载目标必须位于 ${workspace}、${REMOTE_ASSET_ROOT} 或 ${REMOTE_DEBUG_TMP_ROOT} 下。`);
	}
	return destination;
}

/** Resolve a host-side screenshot path under the configured artifact root. */
function resolveCapturePath(config, output) {
	if (typeof output !== 'string' || output.trim() === '') throw new Error('截图输出路径为空。');
	const root = resolve(config?.artifactRoot ?? process.cwd());
	const candidate = resolve(root, output.trim());
	const rel = relative(root, candidate);
	if (rel === '' || rel.startsWith('..') || isAbsolute(rel)) throw new Error('截图输出必须位于 artifactRoot 内。');
	if (!candidate.toLowerCase().endsWith('.png')) throw new Error('截图输出必须是 .png 文件。');
	return candidate;
}

/** Encode one URL path segment, keeping it usable by wget/curl. */
function encodePathPart(value) {
	return encodeURIComponent(value).replaceAll('%2F', '/');
}

/** Derive an integrity status only from a successful atomic download task. */
export function downloadIntegrity(task, expectedSha256) {
	if (task?.executed !== true || task?.exitCode !== 0) return 'not-verified';
	return expectedSha256 === null ? 'not-provided' : 'verified';
}

/** Normalize a model download request and return the actual URL and command. */
function normalizeDownload({ source, url, repoId, filename, revision = 'main', githubProxy }) {
	if (source === 'hf') {
		if (typeof repoId !== 'string' || !/^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/.test(repoId)) {
			throw new Error('HF 下载需要合法的 repoId，例如 `org/model`。');
		}
		if (typeof filename !== 'string' || filename.trim() === '') throw new Error('HF 下载需要 filename。');
		if (typeof revision !== 'string' || !/^[A-Za-z0-9_.\/-]+$/.test(revision) || revision.split('/').includes('..')) {
			throw new Error('HF revision 不合法。');
		}
		const repo = repoId.split('/').map(encodePathPart).join('/');
		const file = filename.split('/').map(encodePathPart).join('/');
		return {
			url: `https://hf-mirror.com/${repo}/resolve/${encodePathPart(revision)}/${file}`,
			commandUrl: null
		};
	}
	if (typeof url !== 'string' || url.trim() === '') throw new Error(`${source} 下载需要 url。`);
	let parsed;
	try {
		parsed = new URL(url.trim());
	} catch {
		throw new Error('下载 URL 不合法。');
	}
	if (!/^https?:$/.test(parsed.protocol)) throw new Error('下载 URL 必须是 HTTP(S)。');
	if (parsed.username !== '' || parsed.password !== '') {
		throw new Error('下载 URL 不允许包含用户名或密码；请使用受控凭据而不是 URL userinfo。');
	}
	if (source === 'huawei') {
		if (!/(^|\.)myhuaweicloud\.com$|(^|\.)huaweicloud\.com$/i.test(parsed.hostname)) {
			throw new Error('华为云下载只接受 huaweicloud.com 或 myhuaweicloud.com 域名。');
		}
		return { url: parsed.toString(), commandUrl: null };
	}
	if (source === 'github') {
		if (!/(^|\.)github\.com$|(^|\.)githubusercontent\.com$/i.test(parsed.hostname)) {
			throw new Error('GitHub 下载只接受 github.com 或 githubusercontent.com URL。');
		}
		const prefix = typeof githubProxy === 'string' && githubProxy.trim() !== ''
			? githubProxy.trim()
			: 'https://gh-proxy.com/';
		let proxyUrl;
		try {
			proxyUrl = new URL(prefix);
		} catch {
			throw new Error('GitHub 网页代理 URL 不合法。');
		}
		if (!/^https?:$/.test(proxyUrl.protocol) || proxyUrl.username !== '' || proxyUrl.password !== '') {
			throw new Error('GitHub 网页代理必须是 HTTP(S) URL，且不能包含 userinfo。');
		}
		return { url: `${prefix.replace(/\/?$/, '/')}${parsed.toString()}`, commandUrl: null };
	}
	return { url: parsed.toString(), commandUrl: null };
}

/** Redact URL userinfo and common signed-query credentials for model output. */
function redactDownloadUrl(value) {
	try {
		const parsed = new URL(String(value));
		parsed.username = '';
		parsed.password = '';
		for (const key of [...parsed.searchParams.keys()]) {
			if (/token|secret|signature|credential|auth|policy|key|sig/i.test(key)) {
				parsed.searchParams.set(key, '<redacted>');
			}
		}
		return parsed.toString();
	} catch {
		return '<invalid-url>';
	}
}

/** Build an atomic wget/curl command for a normalized download. */
function downloadCommand(url, destination, expectedSha256 = null) {
	const directory = destination.slice(0, destination.lastIndexOf('/')) || '/tmp';
	const quotedDirectory = shellQuote(directory);
	const quotedDestination = shellQuote(destination);
	const quotedUrl = shellQuote(url);
	const lines = [
		`mkdir -p ${quotedDirectory}`,
		`ASC_DOWNLOAD_PART=${quotedDestination}.part.$$`,
		`trap 'rm -f "$ASC_DOWNLOAD_PART"' EXIT`,
		`if command -v wget >/dev/null 2>&1; then wget -q -O "$ASC_DOWNLOAD_PART" ${quotedUrl}; else curl -fL --retry 3 -o "$ASC_DOWNLOAD_PART" ${quotedUrl}; fi`
	];
	if (expectedSha256 !== null) {
		lines.push(
			`ASC_DOWNLOAD_HASH="$(sha256sum "$ASC_DOWNLOAD_PART" | awk '{print $1}')"`,
			`[ "$ASC_DOWNLOAD_HASH" = ${shellQuote(expectedSha256.toLowerCase())} ]`
		);
	}
	lines.push(`mv -f "$ASC_DOWNLOAD_PART" ${quotedDestination}`, 'trap - EXIT');
	return lines.join(' && ');
}

/**
 * Add the board's common tutorial environment without hiding the user's
 * command. `ascend` is the mandatory shared case environment; `base` is an
 * explicit diagnostic fallback and `none` runs in the bare SSH shell.
 */
function prepareTaskCommand(command, environment) {
	if (environment === 'none') return command;
	const condaEnvironment = environment === 'ascend' ? 'ascend' : 'base';
	const lines = [
		'set +u',
		'export PATH=/usr/local/miniconda3/bin:$PATH',
		'if [ -r /usr/local/miniconda3/etc/profile.d/conda.sh ]; then . /usr/local/miniconda3/etc/profile.d/conda.sh >/dev/null 2>&1 || true; fi',
		`if ! conda activate ${condaEnvironment} >/dev/null 2>&1; then echo "Required conda environment ${condaEnvironment} is unavailable" >&2; exit 2; fi`
	];
	if (environment === 'ascend') lines.push('export PYTHONNOUSERSITE=1');
	lines.push(
		'if [ -r /usr/local/Ascend/ascend-toolkit/set_env.sh ]; then . /usr/local/Ascend/ascend-toolkit/set_env.sh >/dev/null 2>&1 || true; fi',
		command
	);
	return lines.join('; ');
}

/**
 * Wrap an unprivileged task in a read-only-root bubblewrap sandbox. Only the
 * documented write roots and device nodes are mounted back into the namespace.
 */
function prepareSandboxedCommand(command, cwd) {
	const roots = [
		REMOTE_WORKSPACE_ROOT,
		REMOTE_DEPLOYMENT_ROOT,
		REMOTE_ASSET_ROOT,
		REMOTE_DEBUG_TMP_ROOT
	];
	const rootSetup = roots.map((root) => `mkdir -p ${shellQuote(root)}`).join('; ');
	const rootBinds = roots.map((root) => `--bind ${shellQuote(root)} ${shellQuote(root)}`).join(' ');
	const devicePatterns =
		'/dev/davinci* /dev/ascend_manager /dev/devmm_svm /dev/hisi_hdc /dev/hisi_bbox* ' +
		'/dev/dvpp_cmdlist /dev/dev_mem_ctrl /dev/gdc /dev/hdmi /dev/isp_dev /dev/logmpp ' +
		'/dev/video* /dev/media* /dev/v4l-subdev* /dev/dri /dev/snd';
	return [
		'set -e',
		'command -v bwrap >/dev/null 2>&1 || { echo "bubblewrap is required for sandboxed task execution" >&2; exit 125; }',
		rootSetup,
		'BWRAP_ARGS=(--die-with-parent --unshare-pid --unshare-ipc --unshare-uts --ro-bind / / --dev /dev --tmpfs /dev/shm ' +
			`${rootBinds} --setenv TMPDIR ${shellQuote(REMOTE_DEBUG_TMP_ROOT)} --chdir ${shellQuote(cwd)})`,
		`for device in ${devicePatterns}; do [ -e "$device" ] && BWRAP_ARGS+=(--dev-bind "$device" "$device"); done`,
		`exec bwrap "\${BWRAP_ARGS[@]}" -- /bin/bash -lc ${shellQuote(command)}`
	].join('; ');
}

/**
 * Run an explicitly approved task command on a configured board.
 *
 * @returns {Promise<object>} normalized task result.
 */
async function runTask({ config, targetSelector, command, cwd, timeoutMs = 120000, allowStateChange, allowPrivileged = false, allowUnsandboxed = false, allowDestructive = false, dryRun = false, environment = 'ascend', requireWorkspace = true, sandbox = true, signal }) {
	if (typeof command !== 'string' || command.trim() === '') {
		return {
			allowed: false,
			executed: false,
			command: '',
			target: '未执行',
			cwd: '',
			exitCode: -1,
			durationMs: 0,
			reason: '任务命令不能为空。',
			stdout: '',
			stderr: ''
		};
	}
	if (allowStateChange !== true) {
		return {
			allowed: false,
			executed: false,
			command: String(command ?? ''),
			target: '未执行',
			cwd: '',
			exitCode: -1,
			durationMs: 0,
			reason: '任务执行需要显式 allowStateChange=true；只读诊断请继续使用 ascend_board_exec。',
			stdout: '',
			stderr: ''
		};
	}
	signal?.throwIfAborted();
	const verdict = validateTaskCommand(command, { allowPrivileged, allowDestructive });
	if (!verdict.ok) {
		return {
			allowed: false,
			executed: false,
			command: String(command ?? ''),
			target: '未执行',
			cwd: '',
			exitCode: -1,
			durationMs: 0,
			reason: verdict.reason,
			stdout: '',
			stderr: ''
		};
	}
	const taskCommand = prepareTaskCommand(command, environment);
	const target = resolveTarget(config, targetSelector);
	if (target.transport === 'local') {
		return {
			allowed: false,
			executed: false,
			command: taskCommand,
			target: target.label,
			cwd: '',
			exitCode: -1,
			durationMs: 0,
			reason: '任务执行只允许配置的 SSH 开发板；local 不属于 310B 板端，也不能作为主机命令执行器。',
			stdout: '',
			stderr: ''
		};
	}
	const workingDir = resolveTaskCwd(target, cwd, { requireWorkspace });
	const sandboxed = sandbox === true && allowPrivileged !== true && allowUnsandboxed !== true;
	const executionCommand = sandboxed ? prepareSandboxedCommand(taskCommand, workingDir) : taskCommand;
	const started = Date.now();
	if (dryRun) {
		return {
			allowed: true,
			executed: false,
			command: taskCommand,
			target: target.label,
			cwd: workingDir,
			exitCode: 0,
			durationMs: 0,
			reason: `预检通过：${verdict.reason}${sandboxed ? ' 执行时将使用bubblewrap只读根沙箱。' : ''} 未执行（dryRun）。`,
			stdout: '',
			stderr: ''
		};
	}
	const result =
		target.transport === 'local'
			? await runLocalShell({ script: executionCommand, cwd: workingDir, timeoutMs, signal })
			: await runRemoteShell({ script: executionCommand, target, cwd: workingDir, timeoutMs, signal });
	const durationMs = Date.now() - started;
	return {
		allowed: true,
		executed: true,
		command: taskCommand,
		target: target.label,
		cwd: workingDir,
		exitCode: Number.isInteger(result.code) ? result.code : result.ok ? 0 : 1,
		durationMs,
		reason: result.reason,
		stdout: excerpt(result.stdout ?? ''),
		stderr: excerpt(result.stderr ?? '')
	};
}

/** Run one fixed peripheral task and normalize its JSON evidence. */
async function runPeripheralAction({ config, action, targetSelector, command, normalized, allowStateChange, dryRun, timeoutMs, signal }) {
	const task = await runTask({
		config,
		targetSelector,
		command,
		cwd: REMOTE_DEBUG_TMP_ROOT,
		timeoutMs,
		allowStateChange,
		dryRun,
		environment: 'ascend',
		requireWorkspace: false,
		sandbox: false,
		signal
	});
	const parsed = task.executed ? parsePeripheralResult(task.stdout) : null;
	const operationOk = task.allowed === true && task.exitCode === 0 && (task.executed === false || parsed?.ok === true);
	const evidence = !task.executed
		? 'untested'
		: parsed?.ok !== true
			? 'observed-fail'
			: action === 'camera-capture'
				? 'frame-capture'
				: action === 'microphone-record'
					? 'waveform-analysis'
					: 'playback-command';
	let text = '';
	if (dryRun && task.allowed) {
		text = [`外设动作预检通过：${action}`, `目标：${task.target}`, `输出：${normalized.output}`, '未执行（dryRun）。'].join('\n');
	} else if (!task.allowed || !task.executed) {
		text = [`外设动作被拒绝或未执行：${action}`, task.reason].join('\n');
	} else if (!parsed) {
		text = [`外设动作未返回可解析证据：${action}`, `退出码：${task.exitCode}`, task.stderr || task.stdout || task.reason].join('\n');
	} else if (!operationOk) {
		text = [`外设动作失败：${action}`, `退出码：${task.exitCode}`, parsed.error ?? task.reason].join('\n');
	} else if (action === 'camera-capture') {
		text = [
			'摄像头采集完成，已取得非空帧。',
			`设备：${parsed.device}`,
			`实际：${parsed.actualWidth}x${parsed.actualHeight} · ${parsed.fourcc || 'FourCC 未采集'} · ` +
				`FPS 协商 ${parsed.negotiatedFps === null || parsed.negotiatedFps === undefined ? '未采集' : `${parsed.negotiatedFps} fps`}` +
				` · 采集耗时 ${parsed.captureElapsedSec === null || parsed.captureElapsedSec === undefined ? '未采集' : `${parsed.captureElapsedSec} s`}`,
			`转换：${parsed.conversionBackend ?? '未采集'}；平均亮度：${parsed.meanLuminance ?? '未采集'}；Laplacian 方差：${parsed.laplacianVariance ?? '未采集'}`,
			`文件：${normalized.output}`,
			`SHA-256：${parsed.sha256}`
		].join('\n');
	} else if (action === 'microphone-record') {
		text = [
			parsed.signalDetected === true ? '麦克风采集完成，检测到非零 PCM。' : '麦克风采集完成，但没有检测到可信 PCM 信号。',
			`设备：${parsed.device}`,
			`WAV：${parsed.sampleRate} Hz / ${parsed.channels} ch / 请求 ${parsed.requestedDurationSec ?? normalized.durationSec} s / 实际 ${parsed.durationSec} s`,
			`采集阶段耗时：${parsed.captureElapsedSec ?? '未采集'} s；操作总耗时：${task.durationMs} ms`,
			`RMS：${parsed.rms}；峰值：${parsed.peak}；全零比例：${parsed.zeroRatio}；削波比例：${parsed.clippingRatio}`,
			`文件：${normalized.output}`,
			'SHA-256：' + parsed.sha256,
			'这是波形证据，不表示语音质量或 ASR 通过。'
		].join('\n');
	} else if (action === 'speaker-test') {
		text = [
			'喇叭测试音播放命令完成。',
			`设备：${parsed.device}`,
			`当前输出路由：${parsed.outputRoute}`,
			`测试音：${parsed.frequency} Hz / ${parsed.durationSec} s`,
			`文件：${normalized.output}`,
			`SHA-256：${parsed.sha256}`,
			'heard=null：命令成功不代表人耳已经听到，需要操作员确认。'
		].join('\n');
	} else {
		text = [
			'录音回放命令完成。',
			`设备：${parsed.device}`,
			`输出路由：${parsed.outputRoute}`,
			`源录音：${parsed.sourceRecording}`,
			`WAV：${parsed.sampleRate} Hz / ${parsed.channels} ch / ${parsed.durationSec} s`,
			`SHA-256：${parsed.sha256}`,
			'heard=null：这只证明播放命令完成，不代表人耳已经听到。'
		].join('\n');
	}
	return {
		text,
		ok: operationOk,
		executed: task.executed === true,
		dryRun: dryRun === true,
		action,
		target: task.target,
		command: task.command,
		output: normalized.output,
		exitCode: Number.isInteger(task.exitCode) ? task.exitCode : -1,
		durationMs: Number.isInteger(task.durationMs) ? task.durationMs : 0,
		evidence,
		data: parsed ?? {},
		stdout: task.stdout ?? '',
		stderr: task.stderr ?? ''
	};
}

/** Lock real device access by resolved target and device; previews/refusals do not acquire hardware. */
async function runLockedPeripheralAction({ config, payload, normalized, ...options }) {
	const operation = (targetSelector = payload.target) => runPeripheralAction({
		config,
		...options,
		targetSelector,
		normalized,
		allowStateChange: payload.allowStateChange === true,
		dryRun: payload.dryRun === true
	});
	if (payload.allowStateChange !== true || payload.dryRun === true) return operation();
	const target = resolveTarget(config, payload.target);
	const physicalIdentity = target.mac ?? target.discoveredId ?? target.id;
	const key = peripheralLockKey(physicalIdentity, normalized);
	return withPeripheralLock(key, () => operation(target.id));
}

/** Execute one fixed peripheral action. */
async function executePeripheralOperation(config, action, payload = {}, { signal } = {}) {
	try {
		if (action === 'camera-capture') {
			const normalized = normalizeCameraOptions(payload);
			return await runLockedPeripheralAction({
				config,
				payload,
				action,
				command: buildCameraCommand(normalized),
				normalized,
				timeoutMs: timeoutOrDefault(payload.timeoutMs, 60000, 180000),
				signal
			});
		}
		if (action === 'microphone-record') {
			const normalized = normalizeMicrophoneOptions(payload);
			return await runLockedPeripheralAction({
				config,
				payload,
				action,
				command: buildMicrophoneCommand(normalized),
				normalized,
				timeoutMs: timeoutOrDefault(payload.timeoutMs, (normalized.durationSec + 15) * 1000, 120000),
				signal
			});
		}
		if (action === 'speaker-test') {
			const normalized = normalizeSpeakerOptions(payload);
			return await runLockedPeripheralAction({
				config,
				payload,
				action,
				command: buildSpeakerCommand(normalized),
				normalized,
				timeoutMs: timeoutOrDefault(payload.timeoutMs, (normalized.durationSec + 15) * 1000, 120000),
				signal
			});
		}
		if (action === 'play-recording') {
			const normalized = normalizeRecordedPlaybackOptions(payload);
			return await runLockedPeripheralAction({
				config,
				payload,
				action,
				command: buildRecordedPlaybackCommand(normalized),
				normalized,
				timeoutMs: 120000,
				signal
			});
		}
		return peripheralFailure(action || 'peripheral', `未知外设动作：${action || '(empty)'}`);
	} catch (error) {
		return peripheralFailure(action || 'peripheral', String(error?.message ?? error), error?.code);
	}
}

/** Build the environment report used by both routes and tools. */
function environmentReport({ environment, target, source }) {
	return assembleReport({
		environment,
		target,
		source,
		pairing: assessVersionPairing(environment.facts ?? {})
	});
}

/**
 * Record a probe result in the local inventory when it came from a real SSH
 * board. Snapshots and the local host are not board identities.
 */
function recordEnvironment(config, result) {
	if (result?.target?.transport !== 'ssh' || typeof result.target.host !== 'string') return null;
	const facts = result.environment?.facts ?? {};
	const mac = facts.macAddress?.value ?? null;
	if (typeof mac !== 'string' || mac === '') return null;
	const observedMacs = [...new Set([
		mac,
		...(Array.isArray(facts.macAddresses?.value) ? facts.macAddresses.value : [])
	].map(normalizeMac).filter(Boolean))];
	const expectedMacs = [...new Set([
		result.target.mac,
		...(Array.isArray(result.target.macs) ? result.target.macs : [])
	].map(normalizeMac).filter(Boolean))];
	const configuredProbe = result.target.isConfigured === true;
	const identityMatches = !configuredProbe || expectedMacs.length === 0 || observedMacs.some((value) => expectedMacs.includes(value));
	const path = inventoryPath(config);
	const system = systemFromFacts(facts);
	system.tier = system.tier ?? (facts.socTier?.value ? String(facts.socTier.value) : null);
	// Keep the address that this controller actually reached, not the board's
	// default-route address, which can belong to its other network interface.
	const ipAddress = parseIPv4(result.target.host) !== null ? result.target.host : facts.ipAddress?.value ?? null;
	const identityMismatch = configuredProbe && expectedMacs.length > 0 && !identityMatches
		? { configuredId: result.target.id, expectedMacs, observedMacs }
		: null;
	let observed;
	try {
		observed = updateInventory(path, (inventory) => observeBoard(inventory, {
			ip: ipAddress,
			user: result.target.user,
			mac,
			macs: observedMacs,
			hostname: facts.hostname?.value ?? null,
			port: result.target.port,
			configuredId: configuredProbe && identityMatches ? result.target.id : null,
			clearConfiguredId: identityMismatch !== null,
			auth: result.authMethod ? {
				method: result.authMethod,
				passwordless: result.authMethod === 'key',
				lastVerifiedAt: new Date().toISOString()
			} : null,
			system,
			systemObservedAt: new Date().toISOString()
		})).result;
	} catch {
		// A read-only probe must still succeed if the local inventory path is
		// not writable; the report indicates the probe result, not the cache.
		return null;
	}
	return { path, status: observed.status, changes: observed.changes, identityMismatch };
}

/** Render the local inventory change summary for a text response. */
function inventoryNote(change) {
	if (change === null) return '';
	const mismatch = change.identityMismatch
		? [
				'',
				'### 配置目标身份不一致',
				`- target：${change.identityMismatch.configuredId}`,
				`- 配置 MAC：${change.identityMismatch.expectedMacs.join(', ')}`,
				`- 实际 MAC：${change.identityMismatch.observedMacs.join(', ') || '未读取'}`,
				'- 未把本次探测自动写为该配置目标的身份关联；请在面板中显式绑定。'
			].join('\n')
		: '';
	if (change.status === 'system-changed' && change.changes.length > 0) {
		const lines = [
			'',
			'### 本地资产表检测到系统变化',
			...change.changes.map((field) => `- ${field.name}: ${field.from ?? '未记录'} -> ${field.to ?? '未记录'}`),
			`- 资产表：${change.path}`
		];
		if (mismatch !== '') lines.push(mismatch);
		return lines.join('\n');
	}
	if (change.status === 'new') {
		const lines = ['', '### 本地资产表', `- 新板已记录：${change.path}`];
		if (mismatch !== '') lines.push(mismatch);
		return lines.join('\n');
	}
	return mismatch;
}

/** Resolve serial settings from profile plus optional per-call overrides. */
/** Resolve serial transport settings; serial identity is fixed to HwHiAiUser. */
function serialSettings(config, args = {}) {
	const serial = config?.serial ?? {};
	return {
		port: typeof args.port === 'string' && args.port !== '' ? args.port : serial.port,
		baudRate: Number.isInteger(args.baudRate) ? args.baudRate : serial.baudRate ?? 115200,
		user: 'HwHiAiUser',
		password: serial.password,
		allowAutoLogin: serial.allowAutoLogin === true,
		timeoutMs: Number.isInteger(args.timeoutMs) && args.timeoutMs > 0 ? args.timeoutMs : serial.timeoutMs ?? 60000
	};
}

function persistSerialSessionSafely(config, log, settings) {
	try {
		persistSerialSessionLog(config, log, { secrets: [settings.password] });
		return null;
	} catch (error) {
		return `串口记录保存失败：${String(error?.message ?? error)}`;
	}
}

async function withSerialSessionLog(config, { operation, settings, commands, signal }, runner) {
	const log = createSerialSessionLog({ operation, settings, commands });
	let streamedTranscript = '';
	const onEvent = (event) => {
		if (event?.phase === 'transcript') {
			if (typeof event.text === 'string') streamedTranscript = event.text;
			return;
		}
		appendSerialSessionPhase(log, event.phase, {
			...event,
			durationMs: event.durationMs ?? null
		});
	};
	try {
		appendSerialSessionPhase(log, 'validation', { status: 'ok', detail: 'serial settings accepted' });
		const result = await runner(onEvent);
		for (const key of ['hostname', 'ipAddress', 'macAddress']) {
			if (typeof result?.[key] === 'string' && result[key] !== '') log[key] = result[key];
		}
		if (typeof result?.port === 'string' && result.port !== '') log.port = result.port;
		const partial = Array.isArray(result?.discovery?.errors) && result.discovery.errors.length > 0 && (result.discovery.found?.length ?? 0) === 0;
		finishSerialSessionLog(log, {
			status: partial ? 'partial' : 'success',
			transcript: result?.rawText ?? result?.transcriptExcerpt ?? streamedTranscript,
			error: partial ? result.discovery.errors.join(' | ') : null
		});
		const serialLogWarning = persistSerialSessionSafely(config, log, settings);
		return serialLogWarning === null ? result : { ...result, serialLogWarning };
	} catch (error) {
		const status = error?.code === 'ABORT_ERR' || signal?.aborted === true ? 'cancelled' : 'failed';
		finishSerialSessionLog(log, {
			status,
			transcript: typeof error?.serialTranscript === 'string' ? error.serialTranscript : streamedTranscript,
			error: String(error?.message ?? error)
		});
		persistSerialSessionSafely(config, log, settings);
		throw error;
	}
}

function logSerialValidationFailure(config, operation, settings, commands, reason) {
	const log = createSerialSessionLog({ operation, settings, commands });
	appendSerialSessionPhase(log, 'validation', { status: 'failed', detail: reason });
	finishSerialSessionLog(log, { status: 'failed', error: reason });
	persistSerialSessionSafely(config, log, settings);
}

function serialSystemEnvironment(sections) {
	const section = (index) => String(sections?.[`command${index}`] ?? '');
	const block = (name, value) => `===ABS_BEGIN:${name}===\n${value}\n===ABS_END:${name}===`;
	return parseProbeOutput([
		block('hostname', section(1)),
		block('uname', section(2)),
		block('arch', section(3)),
		block('kernel', section(4)),
		block('os_release', section(5)),
		block('npu_smi_info', section(6)),
		block('cann_version_cfg', section(7)),
		block('driver_version_info', section(8)),
		block('mac', section(9)),
		block('ip_address', section(10)),
		block('machine_id', section(12)),
		block('storage_devices', section(13)),
		block('storage_usage', section(14)),
		block('storage_mmc', section(15)),
		block('date', section(16))
	].join('\n'));
}

async function runSerialProbeAndDiscovery(config, settings, signal, onEvent) {
	const result = await runSerialProbe(settings, { signal, onEvent });
	onEvent({
		at: new Date().toISOString(),
		phase: 'network-facts',
		status: 'ok',
		detail: `hostname=${result.hostname ?? 'unknown'} ip=${result.ipAddress ?? 'unknown'} mac=${result.macAddress ?? 'unknown'}`,
		data: { hostname: result.hostname ?? null, ipAddress: result.ipAddress ?? null, macAddress: result.macAddress ?? null }
	});
	let serialSystem = null;
	let serialFacts = null;
	let systemError = null;
	try {
		onEvent({ at: new Date().toISOString(), phase: 'system-facts', status: 'running', detail: 'reading system and storage facts over serial' });
		const systemResult = await runSerialSystem(settings, { signal, onEvent });
		const environment = serialSystemEnvironment(systemResult.sections);
		serialFacts = serializeEnvironment(environment).facts;
		serialSystem = systemFromFacts(serialFacts);
		onEvent({
			at: new Date().toISOString(),
			phase: 'system-facts',
			status: 'ok',
			detail: `serial system refresh completed: hostname=${serialFacts.hostname?.value ?? result.hostname ?? 'unknown'}`,
			data: { hostname: serialFacts.hostname?.value ?? result.hostname ?? null }
		});
	} catch (error) {
		systemError = String(error?.message ?? error);
		onEvent({ at: new Date().toISOString(), phase: 'system-facts', status: 'warning', detail: `serial system refresh skipped: ${systemError}` });
	}
	const serialResult = { ...result, system: serialSystem, facts: serialFacts, systemError };
	onEvent({ at: new Date().toISOString(), phase: 'ssh-verify', status: 'running', detail: 'verifying serial-reported addresses over SSH' });
	const discovery = await discoverSerialBoard(serialResult, config, { signal, onEvent });
	const status = discovery.found.length > 0 ? 'ok' : discovery.errors.length > 0 ? 'warning' : 'skipped';
	onEvent({
		at: new Date().toISOString(),
		phase: 'ssh-verify',
		status,
		detail: discovery.found.length > 0
			? `verified ${discovery.found.length} board(s)`
			: discovery.errors.join(' | ') || 'no SSH-verifiable address reported',
		data: { foundCount: discovery.found.length, errors: discovery.errors }
	});
	return { ...serialResult, discovery };
}

/**
 * Build the public probe result. Transport failures are a first-class offline
 * result, not an exception and not an omitted optional field. In particular,
 * `board` must not be present as `undefined`: the Host's lossless-JSON check
 * rejects that even though `JSON.stringify` would silently drop it.
 *
 * @param {object} options - result, report and optional inventory change.
 * @returns {object} tool-safe probe output.
 */
export function buildProbeOutput({ result, report, inventoryChange = null }) {
	const offline = result.transport?.ok === false;
	const targetText = `${result.target.label}（${result.target.transport}${result.target.host ? ` ${result.target.user ? `${result.target.user}@` : ''}${result.target.host}` : ''}）`;
	const text = offline
		? [
				`目标：${targetText}`,
				'连接状态：offline/unreachable',
				`传输结论：${result.transport.reason}`,
				'',
				'### 目标不可达',
				'- 未采集到 SoC、CANN 和驱动。',
				`- 这不表示 ${result.target.id} 不支持 310B；设备可能未开机、未接入当前局域网，或主机名/地址失效。`,
				'- 先确认开发板电源、网线和 SSID，再运行 `ascend_discover` 扫描当前私有网段。',
				'- 不要把离线目标与另一块已在线开发板的结果合并。'
			].join('\n')
		: [
				`目标：${targetText}`,
				`传输结论：${result.transport.reason}`,
				report.scope?.applicable === true ? '' : `适用范围：${report.scope?.message ?? '未识别到 SoC。'}`,
				'',
				report.text,
				inventoryNote(inventoryChange),
				'',
				'原始输出节选：',
				'```text',
				excerpt(result.rawText),
				'```'
			]
				.filter((line, index, all) => !(line === '' && index > 0 && all[index - 1] === ''))
				.join('\n');
	const output = {
		text,
		ok: !offline && report.board !== null,
		target: {
			id: result.target.id,
			label: result.target.label,
			transport: result.target.transport,
			host: result.target.host ?? '',
			user: result.target.user ?? ''
		},
		source: result.source,
		facts: serializeEnvironment(result.environment).facts,
		missingCore: result.environment.missingCore ?? [],
		pairing: {
			verdict: report.pairing.verdict,
			evidence: report.pairing.evidence,
			reasons: report.pairing.reasons
		},
		scope: report.scope ?? {
			applicable: 'unknown',
			message: '未识别到 SoC。',
			supportedSocs: SUPPORTED_SOCS
		},
		rawExcerpt: excerpt(result.rawText)
	};
	if (report.board !== null && report.board !== undefined) {
		const board = {};
		for (const [key, type] of [
			['soc', 'string'],
			['chip', 'string'],
			['tier', 'string'],
			['health', 'string'],
			['temperatureC', 'number'],
			['memoryUsedMb', 'integer'],
			['memoryTotalMb', 'integer']
		]) {
			const value = report.board[key];
			if (value === null || value === undefined) continue;
			if (type === 'number' && typeof value !== 'number') continue;
			if (type === 'integer' && !Number.isInteger(value)) continue;
			if (type === 'string' && typeof value !== 'string') continue;
			board[key] = value;
		}
		if (Array.isArray(report.board.storage) && report.board.storage.length > 0) board.storage = report.board.storage;
		if (Object.keys(board).length > 0) output.board = board;
	}
	return output;
}

/**
 * Run the probe: live (local or SSH) or from a saved snapshot.
 *
 * @param {object} options - probe options.
 * @returns {Promise<object>} report plus raw output.
 */
async function collectEnvironment({ config, targetSelector, rawText, timeoutMs, exec }) {
	if (typeof rawText === 'string' && rawText.trim() !== '') {
		const environment = parseProbeOutput(rawText);
		return {
			target: { id: 'snapshot', label: '已保存的探测输出', transport: 'snapshot', host: null, user: null, port: null },
			source: 'snapshot',
			environment,
			rawText,
			transport: { ok: true, reason: '已解析用户提供的探测输出。', display: 'snapshot' }
		};
	}
	const target = resolveTarget(config, targetSelector);
	const script = buildProbeScript();
	let transport =
		target.transport === 'local'
			? await runLocalScript({ script, cwd: target.workdir ?? undefined, timeoutMs, exec })
			: await runRemoteScript({ script, target, timeoutMs, exec });
	let authMethod = 'key';
	if (transport.ok !== true && target.transport === 'ssh') {
		const password = resolveSshPassword(config, (config.targets ?? []).find((entry) => entry.id === target.id) ?? target);
		if (typeof password === 'string' && password !== '') {
			const fallback = await runPasswordSshCommand(target, script, password, { exec, config, timeoutMs, signal: null });
			if (fallback.ok === true) {
				transport = { ...fallback, display: `${transport.display ?? 'ssh'} (password fallback)`, reason: 'SSH密码登录探测完成；该板尚未配置免密登录。' };
				authMethod = 'password';
			}
		}
	}
	const environment = parseProbeOutput(transport.stdout ?? '');
	return { target, source: target.transport, environment, rawText: transport.stdout ?? '', transport, authMethod };
}

/** Collect one category without running the full environment probe. */
async function collectCategoryEnvironment({ config, targetSelector, script, label, timeoutMs = 30000, exec }) {
	const target = resolveTarget(config, targetSelector);
	if (target.transport === 'local') throw new Error(`${label}刷新只允许已配置的 SSH 开发板。`);
	const transport = await runRemoteScript({
		script,
		target,
		timeoutMs: timeoutOrDefault(timeoutMs, 30000, 60000),
		exec
	});
	const environment = parseProbeOutput(transport.stdout ?? '');
	return {
		target,
		environment,
		facts: serializeEnvironment(environment).facts,
		rawText: transport.stdout ?? '',
		transport
	};
}

async function collectCameraEnvironment(options) {
	return collectCategoryEnvironment({ ...options, script: buildCameraProbeScript(), label: '摄像头' });
}

/** Merge fresh camera facts into the saved panel report without losing board facts. */
function mergeSavedFacts(config, target, facts, category, updatedAt = new Date().toISOString(), metadata = {}) {
	const publicTarget = publicTargets(config).find((candidate) => candidate.id === target.id) ?? {
		id: target.id,
		label: target.label ?? target.id,
		transport: target.transport ?? 'ssh',
		host: target.host ?? '',
		user: target.user ?? ''
	};
	const buildValue = (previous) => {
		const categoryUpdatedAt = previous.categoryUpdatedAt !== null && typeof previous.categoryUpdatedAt === 'object'
			? { ...previous.categoryUpdatedAt, [category]: updatedAt }
			: { [category]: updatedAt };
		const retainedFacts = { ...(previous.facts ?? {}) };
		for (const key of CATEGORY_FACT_KEYS[category] ?? []) delete retainedFacts[key];
		return {
			...previous,
			...metadata,
			ok: true,
			generatedAt: updatedAt,
			...(category === 'camera' ? { cameraUpdatedAt: updatedAt } : {}),
			categoryUpdatedAt,
			source: previous.source ?? target.transport ?? 'ssh',
			target: publicTarget,
			facts: { ...retainedFacts, ...facts }
		};
	};
	let value;
	try {
		updateJsonFile(savedReportsPath(config), (store) => {
			if (store.reports === null || typeof store.reports !== 'object' || Array.isArray(store.reports)) store.reports = {};
			const previous = store.reports[target.id] !== null && typeof store.reports[target.id] === 'object'
				? store.reports[target.id]
				: {};
			value = buildValue(previous);
			const saved = {};
			for (const field of SAVED_REPORT_FIELDS) {
				if (value[field] !== undefined) saved[field] = value[field];
			}
			saved.target = publicTarget;
			store.reports[target.id] = saved;
		});
	} catch {
		const previous = readSavedReports(config)[target.id] ?? {};
		value = buildValue(previous);
	}
	reportCache.delete(target.id);
	return value;
}

function mergeSavedCameraFacts(config, target, facts, updatedAt = new Date().toISOString()) {
	return mergeSavedFacts(config, target, facts, 'camera', updatedAt);
}

/** Clamp a caller-supplied timeout to a positive bounded value. */
function timeoutOrDefault(value, fallback = 60000, max = 600000) {
	return Number.isInteger(value) && value > 0 ? Math.min(value, max) : fallback;
}

/** Clamp an excerpt for tool output. */
function excerpt(text) {
	if (typeof text !== 'string') return '';
	return text.length <= MAX_EXCERPT ? text : `${text.slice(0, MAX_EXCERPT)}\n…（已截断 ${text.length - MAX_EXCERPT} 字符）`;
}

/** Sample lookup for the planner. */
function samplesFor(repoRoot, query, archetype, limit) {
	const index = readSampleIndex(repoRoot);
	return indexQuery(index, { query, archetype, limit });
}

/** JSON schema for one sample entry. */
const SAMPLE_SCHEMA = {
	type: 'object',
	additionalProperties: false,
	properties: {
		id: { type: 'string', required: true },
		title: { type: 'string', required: true },
		readme: { type: 'string', required: true },
		archetype: { type: 'string' },
		archetypeLabel: { type: 'string' },
		entry: { type: 'string' },
		test: { type: 'string' },
		capabilities: { type: 'array', items: { type: 'string' } },
		keywords: { type: 'array', items: { type: 'string' } }
	}
};

/** Remove null/undefined optional sample fields rejected by the tool schema. */
function publicSample(sample) {
	const output = {
		id: sample.id,
		title: sample.title,
		readme: sample.readme
	};
	for (const key of ['archetype', 'archetypeLabel', 'entry', 'test']) {
		if (typeof sample[key] === 'string' && sample[key] !== '') output[key] = sample[key];
	}
	for (const key of ['capabilities', 'keywords']) {
		if (Array.isArray(sample[key])) output[key] = sample[key].filter((value) => typeof value === 'string');
	}
	return output;
}

/** Keep the panel payload small while preserving its search vocabulary. */
function panelSample(sample) {
	return {
		id: sample.id,
		title: sample.title,
		readme: sample.readme,
		archetype: sample.archetype,
		entry: sample.entry,
		capabilities: sample.capabilities,
		keywords: sample.keywords,
		searchTerms: sample.searchTerms
	};
}

/** JSON schema for one matched knowledge entry. */
const MATCH_SCHEMA = {
	type: 'object',
	additionalProperties: false,
	properties: {
		id: { type: 'string', required: true },
		title: { type: 'string', required: true },
		area: { type: 'string', required: true },
		stage: { type: 'string', required: true },
		rootCause: { type: 'string', required: true },
		matchedSymptoms: { type: 'array', items: { type: 'string' } },
		commands: { type: 'array', items: { type: 'string' } },
		references: { type: 'array', items: { type: 'string' } }
	}
};

/** JSON schema for one plan step. */
const STEP_SCHEMA = {
	type: 'object',
	additionalProperties: false,
	properties: {
		entryId: { type: 'string', required: true },
		entryTitle: { type: 'string', required: true },
		probe: { type: 'string', required: true },
		probeState: { type: 'string', required: true },
		do: { type: 'string', required: true },
		stopWhen: { type: 'string', required: true }
	}
};

/** JSON schema shared by explicit task and download execution. */
const TASK_SCHEMA = {
	type: 'object',
	additionalProperties: false,
	properties: {
		text: { type: 'string', required: true },
		allowed: { type: 'boolean', required: true },
		executed: { type: 'boolean', required: true },
		command: { type: 'string', required: true },
		target: { type: 'string', required: true },
		cwd: { type: 'string', required: true },
		exitCode: { type: 'integer', required: true },
		durationMs: { type: 'integer', required: true },
		reason: { type: 'string', required: true },
		stdout: { type: 'string' },
		stderr: { type: 'string' }
	}
};

const SSH_KEY_SCHEMA = {
	type: 'object',
	additionalProperties: false,
	properties: {
		text: { type: 'string', required: true },
		ok: { type: 'boolean', required: true },
		executed: { type: 'boolean', required: true },
		dryRun: { type: 'boolean', required: true },
		target: { type: 'string', required: true },
		identityFile: { type: 'string', required: true },
		publicKey: { type: 'string', required: true },
		keyGenerated: { type: 'boolean', required: true },
		passwordUsed: { type: 'boolean', required: true },
		alreadyVerified: { type: 'boolean', required: true },
		verified: { type: 'boolean', required: true },
		exitCode: { type: 'integer', required: true },
		message: { type: 'string', required: true }
	}
};

const APT_SCHEMA = {
	type: 'object',
	additionalProperties: false,
	properties: {
		text: { type: 'string', required: true },
		allowed: { type: 'boolean', required: true },
		executed: { type: 'boolean', required: true },
		command: { type: 'string', required: true },
		target: { type: 'string', required: true },
		packages: { type: 'array', required: true, items: { type: 'string' } },
		update: { type: 'boolean', required: true },
		exitCode: { type: 'integer', required: true },
		reason: { type: 'string', required: true },
		stdout: { type: 'string', required: true },
		stderr: { type: 'string', required: true }
	}
};

const DOWNLOAD_SCHEMA = {
	...TASK_SCHEMA,
	properties: {
		...TASK_SCHEMA.properties,
		source: { type: 'string', required: true },
		resolvedUrl: { type: 'string', required: true },
		destination: { type: 'string', required: true },
		integrity: { type: 'string', required: true },
		sha256: { type: 'string', required: true }
	}
};

const CAPTURE_SCHEMA = {
	type: 'object',
	additionalProperties: false,
	properties: {
		text: { type: 'string', required: true },
		allowed: { type: 'boolean', required: true },
		executed: { type: 'boolean', required: true },
		url: { type: 'string', required: true },
		path: { type: 'string', required: true },
		width: { type: 'integer', required: true },
		height: { type: 'integer', required: true },
		bytes: { type: 'integer', required: true },
		sha256: { type: 'string', required: true },
		durationMs: { type: 'integer', required: true },
		browser: { type: 'string', required: true },
		stderr: { type: 'string' },
		reason: { type: 'string', required: true }
	}
};

const PERIPHERAL_SCHEMA = {
	type: 'object',
	additionalProperties: false,
	properties: {
		text: { type: 'string', required: true },
		ok: { type: 'boolean', required: true },
		executed: { type: 'boolean', required: true },
		dryRun: { type: 'boolean', required: true },
		action: { type: 'string', required: true },
		target: { type: 'string', required: true },
		command: { type: 'string', required: true },
		output: { type: 'string', required: true },
		exitCode: { type: 'integer', required: true },
		durationMs: { type: 'integer', required: true },
		evidence: { type: 'string', required: true },
		data: { type: 'object', additionalProperties: true, required: true },
		stdout: { type: 'string', required: true },
		stderr: { type: 'string', required: true }
	}
};

function peripheralFailure(action, message, code = null) {
	return {
		text: `外设操作失败：${action}\n${message}`,
		ok: false,
		executed: false,
		dryRun: false,
		action,
		target: '未执行',
		command: '',
		output: '',
		exitCode: -1,
		durationMs: 0,
		evidence: 'untested',
		data: { error: message, ...(code === null || code === undefined ? {} : { errorCode: String(code) }) },
		stdout: '',
		stderr: message
	};
}

/** Register the tools and, when present, the panel routes. */
export function apply(ctx, config) {
	ctx.tools.register(
		defineTool({
			name: 'ascend_probe',
			description:
				'Probe an Ascend 310B board and report the facts the board itself states: SoC/chip line, compute tier, ' +
				'health, temperature, memory, OS and kernel, CANN Toolkit version, NPU driver version, firmware version, ' +
				'Python interpreter with ACL import result, ATC availability, device nodes and kernel modules. ' +
				'It runs a read-only script over SSH or locally, or parses a saved snapshot/transcript passed as rawText. ' +
				'Use it before any debugging or version claim: the plugin never guesses a board version. ' +
				'A missing value stays missing instead of becoming a assumed version.',
			parameters: {
				target: {
					type: 'string',
					description:
						'Configured target id or a configured `user@host`, or `local`. Defaults to config.defaultTarget, then ' +
						'DSH_ASCEND310B_TARGET. With two boards configured and no default, the call fails and lists them.'
				},
				rawText: {
					type: 'string',
					description:
						'Probe output or saved board snapshot to parse instead of running anything. Use this when the ' +
						'board is unreachable or the snapshot was collected earlier.'
				},
				timeoutMs: {
					type: 'integer',
					description: 'Probe timeout in milliseconds. Defaults to 60000.'
				}
			},
			output: {
				schema: {
					type: 'object',
					additionalProperties: false,
					properties: {
						text: { type: 'string', required: true },
						ok: { type: 'boolean', required: true },
						target: {
							type: 'object',
							additionalProperties: true,
							required: true,
							properties: {
								id: { type: 'string', required: true },
								label: { type: 'string', required: true },
								transport: { type: 'string', required: true },
								host: { type: 'string', required: true },
								user: { type: 'string', required: true }
							}
						},
						source: { type: 'string', required: true },
						board: {
							type: 'object',
							additionalProperties: true,
							properties: {
								soc: { type: 'string' },
								chip: { type: 'string' },
								tier: { type: 'string' },
								health: { type: 'string' },
								temperatureC: { type: 'number' },
								memoryUsedMb: { type: 'integer' },
								memoryTotalMb: { type: 'integer' },
								storage: {
									type: 'array',
									items: {
										type: 'object',
										additionalProperties: true,
										properties: {
											kind: { type: 'string' },
											source: { type: 'string' },
											mount: { type: 'string' },
											filesystem: { type: 'string' },
											totalBytes: { type: 'integer' },
											usedBytes: { type: 'integer' },
											availableBytes: { type: 'integer' },
											usePercent: { type: 'number' }
										}
									}
								}
							}
						},
						facts: { type: 'object', additionalProperties: true, required: true },
						missingCore: { type: 'array', items: { type: 'string' } },
						pairing: { type: 'object', additionalProperties: true, required: true },
						scope: { type: 'object', additionalProperties: true, required: true },
						rawExcerpt: { type: 'string' }
					}
				},
				render: (_args, value) => [{ type: 'text', text: value.text }]
			},
			async execute(args) {
				const result = await collectEnvironment({
					config,
					targetSelector: args.target,
					rawText: args.rawText,
					timeoutMs: timeoutOrDefault(args.timeoutMs, 60000, 300000)
				});
				const report = environmentReport(result);
				const inventoryChange = recordEnvironment(config, result);
				return buildProbeOutput({ result, report, inventoryChange });
			},
			presentCall: (args) => ({
				card: 'generic',
				title: '昇腾310B环境探测',
				kind: 'other',
				rawInput: args
			})
		})
	);

	ctx.tools.register(
		defineTool({
			name: 'ascend_ssh_key_setup',
			description:
				'Provision passwordless SSH for one configured Ascend 310B target whose fixed administrator is ' +
				'HwHiAiUser. Generates or reuses a local Ed25519 key, uses the profile password only for the one-time ' +
				'public-key append through a temporary ASKPASS helper, preserves existing authorized keys, fixes SSH ' +
				'permissions, verifies BatchMode login, and persists the private-key path in the local inventory. ' +
				'The password is never accepted as a tool argument, placed in argv, or returned. Set allowStateChange:true ' +
				'to execute; dryRun:true only reports the planned key path and prerequisites.',
			parameters: {
				target: { type: 'string', description: 'Configured SSH target. The resolved account must be HwHiAiUser.' },
				identityFile: { type: 'string', description: 'Optional absolute private-key path. Defaults under DSH_HOME.' },
				allowStateChange: { type: 'boolean', description: 'Required true to generate a key or modify the board authorized_keys file.' },
				dryRun: { type: 'boolean', description: 'Inspect prerequisites without generating or modifying anything.' }
			},
			output: {
				schema: SSH_KEY_SCHEMA,
				render: (_args, value) => [{ type: 'text', text: value.text }]
			},
			async execute(args) {
				const dryRun = args.dryRun === true;
				if (!dryRun && args.allowStateChange !== true) {
					return {
						text: '免密登录配置被拒绝：执行时 require allowStateChange=true；先用 dryRun=true 检查。',
						ok: false,
						executed: false,
						dryRun: false,
						target: args.target ?? '未执行',
						identityFile: '',
						publicKey: '',
						keyGenerated: false,
						passwordUsed: false,
						alreadyVerified: false,
						verified: false,
						exitCode: -1,
						message: 'allowStateChange=true is required'
					};
				}
				try {
					const result = await provisionSshIdentity(config, {
						targetSelector: args.target,
						identityFile: args.identityFile,
						dryRun
					});
					const passwordUsed = result.executed === true && result.alreadyVerified !== true;
					return {
						text: [
							`SSH免密目标：${result.target.id} · ${result.target.user}@${result.target.host}`,
							`私钥：${result.identityFile}`,
							`公钥：${result.publicKey}`,
							`状态：${dryRun ? 'dry-run 未执行' : result.alreadyVerified ? '已有密钥可用' : '已登记并验证'}`,
							`密钥生成：${result.keyGenerated ? '是' : '否'} · 使用profile密码登记：${passwordUsed ? '是' : '否'} · BatchMode验证：${result.verified ? '通过' : '未执行'}`,
							`说明：${result.message}`
						].join('\n'),
						ok: true,
						executed: result.executed === true,
						dryRun,
						target: result.target.id,
						identityFile: result.identityFile,
						publicKey: result.publicKey,
						keyGenerated: result.keyGenerated === true || (dryRun && result.keyExists === false),
						passwordUsed,
						alreadyVerified: result.alreadyVerified === true,
						verified: result.verified === true,
						exitCode: 0,
						message: result.message
					};
				} catch (error) {
					const message = String(error?.message ?? error);
					return {
						text: `SSH免密配置失败：${message}`,
						ok: false,
						executed: false,
						dryRun,
						target: args.target ?? '未执行',
						identityFile: typeof args.identityFile === 'string' ? args.identityFile : '',
						publicKey: '',
						keyGenerated: false,
						passwordUsed: false,
						alreadyVerified: false,
						verified: false,
						exitCode: -1,
						message
					};
				}
			},
			presentCall: (args) => ({
				card: 'generic',
				title: '配置SSH免密登录',
				kind: 'other',
				rawInput: { target: args.target, identityFile: args.identityFile, dryRun: args.dryRun }
			})
		})
	);

	ctx.tools.register(
		defineTool({
			name: 'ascend_camera_capture',
			description:
				'Capture one or more frames from a configured V4L2 camera on an Ascend 310B board using direct v4l2-ctl ' +
				'mmap capture. MJPG frames are validated and saved as JPEG without OpenCV, NumPy, Pillow, or FFmpeg. ' +
				'YUYV uses a standard-library YUV-to-RGB conversion and Pillow only as the JPEG encoder fallback. ' +
				'Writes one JPEG under /tmp/ascend310b-debug/peripherals and returns actual dimensions, FourCC, ' +
				'negotiated/measured FPS, frame count, bytes and SHA-256. allowStateChange:true is required; use dryRun first.',
			parameters: {
				target: { type: 'string', description: 'Configured SSH target id or `user@host`; local is refused.' },
				device: { type: 'string', required: true, description: 'V4L2 device matching /dev/videoN.' },
				width: { type: 'integer', description: 'Requested width, 160-1920. Defaults to 640.' },
				height: { type: 'integer', description: 'Requested height, 120-1080. Defaults to 480.' },
				pixelFormat: { type: 'string', enum: ['MJPG', 'YUYV'], description: 'Requested V4L2 pixel format. Defaults to MJPG.' },
				fps: { type: 'integer', description: 'Requested V4L2 frame rate, 1-120. Defaults to 30.' },
				frameCount: { type: 'integer', description: 'Frames to read, 1-10. Defaults to 1.' },
				timeoutMs: { type: 'integer', description: 'Task timeout in milliseconds. Defaults to 60000.' },
				dryRun: { type: 'boolean', description: 'Validate and show the fixed capture task without executing.' },
				allowStateChange: { type: 'boolean', description: 'Required true to open the camera and write a JPEG.' }
			},
			output: { schema: PERIPHERAL_SCHEMA, render: (_args, value) => [{ type: 'text', text: value.text }] },
			async execute(args) {
				return executePeripheralOperation(config, 'camera-capture', args);
			},
			presentCall: (args) => ({ card: 'generic', title: '310B 摄像头采集', kind: 'other', rawInput: args })
		})
	);

	ctx.tools.register(
		defineTool({
			name: 'ascend_microphone_record',
			description:
				'Record a fixed WAV from an ALSA or PulseAudio/PipeWire source on an Ascend 310B board. backend=auto ' +
				'uses ALSA for default/hw:/plughw: selectors and Pulse otherwise. Pulse .monitor sources are rejected. ' +
				'The fixed Python task returns duration, RMS, peak, zero ratio and clipping ratio as evidence, not a ' +
				'quality verdict. allowStateChange:true is required; use dryRun first.',
			parameters: {
				target: { type: 'string', description: 'Configured SSH target id or `user@host`; local is refused.' },
				backend: { type: 'string', enum: ['auto', 'alsa', 'pulse'], description: 'Capture backend. Defaults to auto.' },
				device: { type: 'string', description: 'ALSA PCM or Pulse source. Auto uses default/@DEFAULT_SOURCE@ when omitted.' },
				sampleRate: { type: 'integer', description: 'Sample rate, 8000-48000 Hz. Defaults to 16000.' },
				channels: { type: 'integer', description: 'Channel count, 1-2. Defaults to 1.' },
				durationSec: { type: 'number', description: 'Recording duration, 1-10 seconds. Defaults to 3.' },
				dryRun: { type: 'boolean', description: 'Validate and show the fixed recording task without executing.' },
				allowStateChange: { type: 'boolean', description: 'Required true to open the microphone and write a WAV.' }
			},
			output: { schema: PERIPHERAL_SCHEMA, render: (_args, value) => [{ type: 'text', text: value.text }] },
			async execute(args) {
				return executePeripheralOperation(config, 'microphone-record', args);
			},
			presentCall: (args) => ({ card: 'generic', title: '310B 麦克风录音', kind: 'other', rawInput: args })
		})
	);

	ctx.tools.register(
		defineTool({
			name: 'ascend_speaker_test',
			description:
				'Generate a fixed sine WAV with Python stdlib and play it through an ALSA or PulseAudio/PipeWire sink ' +
				'on an Ascend 310B board. Does not change system volume. Returns path, hash and current output route with ' +
				'heard=null; operator confirmation is required. allowStateChange:true is required; use dryRun first.',
			parameters: {
				target: { type: 'string', description: 'Configured SSH target id or `user@host`; local is refused.' },
				backend: { type: 'string', enum: ['auto', 'alsa', 'pulse'], description: 'Playback backend. Defaults to auto.' },
				device: { type: 'string', description: 'ALSA PCM or Pulse sink. Auto uses default/@DEFAULT_SINK@ when omitted.' },
				frequency: { type: 'number', description: 'Sine frequency, 200-2000 Hz. Defaults to 440.' },
				durationSec: { type: 'number', description: 'Playback duration, 0.25-5 seconds. Defaults to 1.' },
				sampleRate: { type: 'integer', description: 'Sample rate, 8000-48000 Hz. Defaults to 48000.' },
				channels: { type: 'integer', description: 'Channel count, 1-2. Defaults to 1.' },
				dryRun: { type: 'boolean', description: 'Validate and show the fixed playback task without executing.' },
				allowStateChange: { type: 'boolean', description: 'Required true to generate a WAV and play it.' }
			},
			output: { schema: PERIPHERAL_SCHEMA, render: (_args, value) => [{ type: 'text', text: value.text }] },
			async execute(args) {
				return executePeripheralOperation(config, 'speaker-test', args);
			},
			presentCall: (args) => ({ card: 'generic', title: '310B 喇叭测试', kind: 'other', rawInput: args })
		})
	);

	ctx.tools.register(
		defineTool({
			name: 'ascend_play_recording',
			description:
				'Validate and play a microphone WAV recorded by this plugin through an ALSA or PulseAudio/PipeWire sink ' +
				'on an Ascend 310B board. The recording path is restricted to the plugin fixed peripheral directory. ' +
				'Does not change system volume. Returns WAV metadata/hash and output route with heard=null; ' +
				'allowStateChange:true is required and audible success must be confirmed separately.',
			parameters: {
				target: { type: 'string', description: 'Configured SSH target id or `user@host`; local is refused.' },
				backend: { type: 'string', enum: ['auto', 'alsa', 'pulse'], description: 'Playback backend. Defaults to auto.' },
				device: { type: 'string', description: 'ALSA PCM or Pulse sink. Auto uses default/@DEFAULT_SINK@ when omitted.' },
				recording: { type: 'string', required: true, description: 'Fixed microphone-<timestamp>.wav path under /tmp/ascend310b-debug/peripherals.' },
				dryRun: { type: 'boolean', description: 'Validate the recorded WAV playback task without executing.' },
				allowStateChange: { type: 'boolean', description: 'Required true to open the sink and play the recorded WAV.' }
			},
			output: { schema: PERIPHERAL_SCHEMA, render: (_args, value) => [{ type: 'text', text: value.text }] },
			async execute(args) {
				return executePeripheralOperation(config, 'play-recording', args);
			},
			presentCall: (args) => ({ card: 'generic', title: '310B 录音回放', kind: 'other', rawInput: args })
		})
	);

	ctx.tools.register(
		defineTool({
			name: 'ascend_check',
			description:
				'Judge an Ascend 310B environment against the repository\'s documented version pairing and show which ' +
				'sample programs and documents are relevant. Pass `target` to probe a board first, or `rawText` to ' +
				'parse a saved snapshot. The verdict distinguishes `observed-match` (this repository recorded that ' +
				'exact combination passing), `documented-pairing`, `documented-unpaired`, `undocumented-cann` and ' +
				'`incomplete`; a version outside the recorded set is `untested`, never `unsupported`. ' +
				'Also returns the firmware -> driver -> CANN upgrade order and the five acceptance gates. ' +
				'The scope is Ascend 310B only: when the probed SoC is another chip, the result is marked ' +
				'out of scope and the 310B pairing/upgrade advice is withheld.',
			parameters: {
				target: { type: 'string', description: 'Configured target id, configured `user@host`, or `local`.' },
				rawText: { type: 'string', description: 'Probe output or saved snapshot to parse instead of probing.' },
				case: { type: 'string', description: 'Optional case id for case-specific package checks, e.g. case9.' },
				repoRoot: { type: 'string', description: 'Textbook repository root. Defaults to config.repoRoot.' }
			},
			output: {
				schema: {
					type: 'object',
					additionalProperties: false,
					properties: {
						text: { type: 'string', required: true },
						verdict: { type: 'string', required: true },
						evidence: { type: 'string', required: true },
						reasons: { type: 'array', required: true, items: { type: 'string' } },
						nextActions: { type: 'array', required: true, items: { type: 'string' } },
						upgradeOrder: { type: 'array', required: true, items: { type: 'string' } },
						acceptanceGates: { type: 'array', required: true, items: { type: 'string' } },
						scope: { type: 'object', additionalProperties: true },
						runtimeEnvironment: { type: 'object', additionalProperties: true, required: true },
						releaseLine: {
							type: 'object',
							additionalProperties: true,
							properties: {
								line: { type: 'string' },
								documented: { type: 'string' },
								note: { type: 'string' }
							}
						}
					}
				},
				render: (_args, value) => [{ type: 'text', text: value.text }]
			},
			async execute(args) {
				let repoRoot = null;
				let repoNote = null;
				try {
					repoRoot = resolveRepoRoot(config, args.repoRoot);
				} catch (error) {
					repoNote = `未配置教材仓库根目录：样例来自包内快照，版本文档路径未校验。${String(error?.message ?? error)}`;
				}
				const result = await collectEnvironment({
					config,
					targetSelector: args.target,
					rawText: args.rawText,
					timeoutMs: 60000
				});
				const report = environmentReport(result);
				const inventoryChange = recordEnvironment(config, result);
				const index = readSampleIndex(repoRoot);
				const soc = result.environment.facts?.soc?.value ?? null;
				const relevant = indexQuery(index, { query: [soc, 'atc', 'acl'].filter(Boolean).join(' '), limit: 8 });
				const docs = repoRoot === null
					? []
					: [
							'src/appendix/appendix7.md',
							'samples/chapter5/docs/01-board-validation-record-20261016.md',
							'samples/case8/docs/05-known-issues-and-version-compatibility.md'
						].map((relative) => ({ path: relative, exists: existsSync(join(repoRoot, relative)) }));
				const outOfScope = report.scope?.applicable === false;
				const runtimeEnvironment = assessUnifiedEnvironment(result.environment.facts ?? {}, { caseId: args.case ?? null });
				const runtimeLines = [
					'',
					'### 统一运行环境',
					`- 结论：${runtimeEnvironment.verdict}（证据：${runtimeEnvironment.evidence}）`,
					...runtimeEnvironment.reasons.map((reason) => `- ${reason}`),
					...(runtimeEnvironment.caseId
						? [`- 按需检查案例：${runtimeEnvironment.caseId}`]
						: ['- 当前只检查公共核心；MindSpore、GUI、FAISS、WebRTC、语音等按案例运行时安装。']),
					...((runtimeEnvironment.optionalMissingPackages ?? []).length > 0
						? [`- 未安装的可选包（不影响公共环境）：${runtimeEnvironment.optionalMissingPackages.join('、')}`]
						: []),
					...runtimeEnvironment.nextActions.map((action) => `- 下一步：${action}`)
				];
				const sampleLines = outOfScope
					? ['- 设备不在昇腾 310B 范围内，本插件的样例索引不适用于该设备。']
					: relevant.length === 0
						? ['- 没有匹配到样例；先用 ascend_sample_index 查看索引。']
						: relevant.map((sample) => `- ${sample.id}：${sample.title}（${sample.readme}）`);
				const text = outOfScope
					? [
							report.text,
							inventoryNote(inventoryChange),
							'',
							'### 不适用范围',
							`- ${report.scope.message}`,
							'- 未应用 310B 的版本配套表、升级顺序和样例索引；请使用该芯片自己的工具链与文档。'
						].join('\n')
					: [
							report.text,
							inventoryNote(inventoryChange),
							...(repoNote === null ? [] : ['', `> ${repoNote}`]),
							...runtimeLines,
							'',
							'### 相关 samples 程序',
							...sampleLines,
							...(docs.length === 0
								? []
								: [
										'',
										'### 版本文档',
										...docs.map((doc) => `- ${doc.exists ? '' : '[仓库中未找到] '}${doc.path}`)
									]),
							'',
							'### 升级顺序（覆盖升级）',
							...UPGRADE_ORDER.map((step, position) => `${position + 1}. ${step}`),
							'',
							'### 五道验收门',
							...ACCEPTANCE_GATES.map((gate, position) => `${position + 1}. ${gate}`)
						].join('\n');
				const releaseLine = outOfScope || report.pairing.releaseLine === null || report.pairing.releaseLine === undefined
					? null
					: {
							line: report.pairing.releaseLine.line,
							documented: report.pairing.releaseLine.documented,
							note: report.pairing.releaseLine.note ?? ''
						};
				const output = {
					text,
					verdict: outOfScope ? 'out-of-scope' : report.pairing.verdict,
					evidence: outOfScope ? 'documented' : report.pairing.evidence,
					reasons: outOfScope
						? [report.scope.message, '本插件只覆盖昇腾 310B1/310B4；其他芯片的调试程序不在此范围内。']
						: report.pairing.reasons,
					nextActions: outOfScope
						? ['改用检测到的芯片对应的工具链、驱动文档和样例。', '不要在本插件中套用 310B 的 CANN/驱动版本配套。']
						: report.pairing.nextActions,
					upgradeOrder: outOfScope ? [] : [...UPGRADE_ORDER],
					acceptanceGates: outOfScope ? [] : [...ACCEPTANCE_GATES],
					scope: report.scope ?? { applicable: 'unknown', message: '未识别到 SoC。', supportedSocs: SUPPORTED_SOCS },
					runtimeEnvironment
				};
				if (releaseLine !== null) output.releaseLine = releaseLine;
				return output;
			},
			presentCall: (args) => ({
				card: 'generic',
				title: '昇腾310B版本配套检查',
				kind: 'other',
				rawInput: args
			})
		})
	);

	ctx.tools.register(
		defineTool({
			name: 'ascend_debug_plan',
			description:
				'Build a layer-ordered debugging plan for an Ascend 310B program from the failure text or the area ' +
				'being worked on. Pass `target` or `rawText` so version-scoped notes can be applied to the real ' +
				'environment. Each step names the probe that decides it and a stopping condition, so a failure is ' +
				'reported at the layer where it happened instead of being generalized to the whole board. ' +
				'Matched procedures cover ACL import failures, ATC conversion, OM loading, missing devices, the ' +
				'known Alarm health state, mixed MindSpore/Lite symbols, V4L2 cameras, services whose HTTP works but ' +
				'inference does not, large-model timeouts, CANN sub-package drift, memory growth, quantization ' +
				'accuracy and non-reproducible performance.',
			parameters: {
				symptom: {
					type: 'string',
					description: 'Error text, log line, command that failed, or the goal you are working on.'
				},
				area: {
					type: 'string',
					enum: Object.keys(AREAS),
					description: 'Optional function area filter when there is no error text yet.'
				},
				target: { type: 'string', description: 'Configured target id, configured `user@host`, or `local`.' },
				rawText: { type: 'string', description: 'Probe output or saved snapshot to parse instead of probing.' },
				repoRoot: { type: 'string', description: 'Textbook repository root. Defaults to config.repoRoot.' },
				maxEntries: { type: 'integer', description: 'Maximum matched procedures. Defaults to 3.' }
			},
			output: {
				schema: {
					type: 'object',
					additionalProperties: false,
					properties: {
						text: { type: 'string', required: true },
						applicable: { type: 'string', required: true },
						scope: { type: 'object', additionalProperties: true },
						gate: { type: 'string', required: true },
						matched: { type: 'array', required: true, items: MATCH_SCHEMA },
						steps: { type: 'array', required: true, items: STEP_SCHEMA },
						probes: {
							type: 'array',
							required: true,
							items: {
								type: 'object',
								additionalProperties: false,
								properties: {
									id: { type: 'string', required: true },
									question: { type: 'string', required: true },
									state: { type: 'string', required: true },
									commands: { type: 'array', items: { type: 'string' } },
									passesWhen: { type: 'string', required: true },
									failsWhen: { type: 'string', required: true },
									note: { type: 'string', required: true }
								}
							}
						},
						facts: { type: 'object', additionalProperties: true },
						atcArtifact: { type: 'object', additionalProperties: true },
						samples: { type: 'array', required: true, items: SAMPLE_SCHEMA }
					}
				},
				render: (_args, value) => [{ type: 'text', text: value.text }]
			},
			async execute(args) {
				// The plan is still useful without the textbook checkout: the sample
				// hits are a convenience, not a prerequisite for the diagnostic order.
				let index = null;
				let samplesNote = null;
				try {
					const repoRoot = resolveRepoRoot(config, args.repoRoot);
					index = readSampleIndex(repoRoot);
				} catch (error) {
					index = readSampleIndex(null);
					samplesNote = `未配置教材仓库根目录：样例来自包内快照。${error?.message ?? error}`;
				}
				const needsProbe = typeof args.target === 'string' || typeof args.rawText === 'string';
				let facts = {};
				let scope = {};
				if (needsProbe) {
					const result = await collectEnvironment({
						config,
						targetSelector: args.target,
						rawText: args.rawText,
						timeoutMs: 60000
					});
					facts = serializeEnvironment(result.environment).facts;
					scope = result.environment.scope ?? {};
				}
				const queryText = [args.symptom, args.area].filter(Boolean).join(' ');
				const samples = index === null ? [] : indexQuery(index, { query: queryText, limit: 6 });
				const plan = buildPlan({
					symptom: args.symptom,
					area: args.area,
					facts,
					samples,
					maxEntries: args.maxEntries
				});
				const outOfScope = scope?.applicable === false;
				const applicable =
					scope?.applicable === true ? 'yes' : scope?.applicable === false ? 'no' : 'unknown';
				const scopeNote = outOfScope
					? `## 不适用范围\n\n${scope.message}\n\n下面的分层计划属于教材的昇腾 310B 调试程序，在 ${scope.soc} 上不应照做；请改用该芯片自己的工具链与文档。\n`
					: '';
				const body = outOfScope ? scopeNote.trimEnd() : renderPlan(plan);
				const text = samplesNote === null ? body : `${body}\n\n${samplesNote}`;
				return {
					text,
					applicable,
					scope,
					gate: plan.gate,
					matched: outOfScope ? [] : plan.matched.map((entry) => ({
						id: entry.id,
						title: entry.title,
						area: entry.area,
						stage: entry.stage,
						rootCause: entry.rootCause,
						matchedSymptoms: entry.matchedSymptoms,
						commands: entry.commands,
						references: entry.references
					})),
					steps: outOfScope ? [] : plan.steps,
					probes: outOfScope ? [] : plan.probes,
					facts,
					atcArtifact: plan.atcArtifact,
					samples: outOfScope ? [] : samples.map(publicSample)
				};
			},
			presentCall: (args) => ({
				card: 'generic',
				title: `${PLUGIN_DISPLAY_NAME}计划`,
				kind: 'other',
				rawInput: args
			})
		})
	);

	ctx.tools.register(
		defineTool({
			name: 'ascend_sample_index',
			description:
				'Search the repository\'s samples for the program that matches what you are debugging. Each hit ' +
				'carries the sample id, its README, the primary run command, the test command, the debugging ' +
				'archetype (ATC conversion, PyACL inference, NPU service, camera/V4L2, custom operator, ' +
				'quantization, performance, framework migration), and the capabilities it needs (ascend, om, ' +
				'camera, network, conda). Use it to point a debugging session at the same code path the book runs ' +
				'instead of inventing an example.',
			parameters: {
				query: { type: 'string', description: 'Free-text query: symptom, model, case name, or command.' },
				archetype: {
					type: 'string',
					description: 'Exact archetype filter, e.g. `atc-conversion`, `pyacl-inference`, `npu-service`.'
				},
				limit: { type: 'integer', description: 'Maximum entries. Defaults to 12.' },
				repoRoot: { type: 'string', description: 'Textbook repository root. Defaults to config.repoRoot.' }
			},
			output: {
				schema: {
					type: 'object',
					additionalProperties: false,
					properties: {
						text: { type: 'string', required: true },
						matched: { type: 'array', required: true, items: SAMPLE_SCHEMA },
						total: { type: 'integer', required: true },
						archetypes: { type: 'array', required: true, items: { type: 'string' } }
					}
				},
				render: (_args, value) => [{ type: 'text', text: value.text }]
			},
			execute(args) {
				// A copied installation ships the generated sample snapshot, so the
				// tool can still search it without a checkout. When a checkout is
				// configured, readSampleIndex uses that tree instead of the snapshot.
				let repoRoot = null;
				let note = null;
				try {
					repoRoot = resolveRepoRoot(config, args.repoRoot);
				} catch (error) {
					note = `未配置教材仓库根目录：样例来自包内快照。${String(error?.message ?? error)}`;
				}
				const index = readSampleIndex(repoRoot);
				const matched = indexQuery(index, {
					query: args.query,
					archetype: args.archetype,
					limit: Number.isInteger(args.limit) && args.limit > 0 ? args.limit : 12
				});
				const text = [
					...(note === null ? [] : [note, '']),
					`共 ${index.entries.length} 个样例，匹配 ${matched.length} 个。`,
					...(matched.length === 0
						? ['没有匹配到样例：换个关键词，或省略 query 查看全部。']
						: matched.map((sample) =>
								[
									`- ${sample.id}：${sample.title}`,
									`  - README：${sample.readme}`,
									sample.entry ? `  - 运行：${sample.entry}` : null,
									sample.test ? `  - 测试：${sample.test}` : null,
									sample.archetype ? `  - 原型：${sample.archetype}` : null,
									(sample.capabilities ?? []).length > 0 ? `  - 依赖：${sample.capabilities.join('、')}` : null
								]
									.filter(Boolean)
									.join('\n')
							))
				].join('\n');
				return Promise.resolve({
					text,
					matched: matched.map(publicSample),
					total: index.entries.length,
					archetypes: index.archetypes ?? []
				});
			},
			presentCall: (args) => ({
				card: 'generic',
				title: 'samples 程序索引',
				kind: 'other',
				rawInput: args
			})
		})
	);

	ctx.tools.register(
		defineTool({
			name: 'ascend_board_exec',
			description:
				'Run one read-only diagnostic command on the board over SSH (default) or locally. This is for ' +
				'inspection the probe does not cover, for example `npu-smi info -t proc-mem -i 0 -c 0`, ' +
				'`v4l2-ctl --list-devices`, `dmesg -T`, or `cat /usr/local/Ascend/ascend-toolkit/latest/version.cfg`. ' +
				'The command must match a read-only allowlist: pipes, chained commands, redirection, command substitution, ' +
				'package installs, service restarts, device writes and repository mutations are rejected with a ' +
				'reason. Pass `run: false` to get the exact SSH invocation without executing it. This tool never ' +
				'changes board state; for a state change, show the user the command and ask them to run it. ' +
				'It is intended for the configured Ascend 310B targets; a device whose probe reports another ' +
				'chip is outside this plugin\'s scope.',
			parameters: {
				command: { type: 'string', description: 'Single read-only command line to execute.' },
				target: { type: 'string', description: 'Configured SSH target id or `user@host`; `local` is refused.' },
				run: { type: 'boolean', description: 'Set false to validate and preview without executing. Defaults to true.' },
				timeoutMs: { type: 'integer', description: 'Execution timeout in milliseconds. Defaults to 30000.' }
			},
			output: {
				schema: {
					type: 'object',
					additionalProperties: false,
					properties: {
						text: { type: 'string', required: true },
						allowed: { type: 'boolean', required: true },
						executed: { type: 'boolean', required: true },
						command: { type: 'string', required: true },
						target: { type: 'string', required: true },
						invocation: { type: 'string', required: true },
						reason: { type: 'string', required: true },
						exitCode: { type: 'integer', required: true },
						stdout: { type: 'string' },
						stderr: { type: 'string' }
					}
				},
				render: (_args, value) => [{ type: 'text', text: value.text }]
			},
			async execute(args) {
				const verdict = validateReadOnlyCommand(args.command);
				const target = resolveTarget(config, args.target);
				if (target.transport === 'local') {
					const reason = '只读板端诊断不允许 local target；local 会读取控制器主机上的用户文件和凭据。';
					return {
						text: `命令被拒绝：${reason}`,
						allowed: false,
						executed: false,
						command: String(args.command ?? ''),
						target: target.label,
						invocation: '',
						reason,
						exitCode: -1
					};
				}
				const invocation =
					target.transport === 'local'
						? `bash -lc ${JSON.stringify(args.command ?? '')}`
						: `ssh ${target.user ? `${target.user}@` : ''}${target.host} ${JSON.stringify(args.command ?? '')}`;
				if (!verdict.ok) {
					return {
						text: [`命令被拒绝：${verdict.reason}`, `目标：${target.label}`, `命令：${args.command ?? ''}`].join('\n'),
						allowed: false,
						executed: false,
						command: String(args.command ?? ''),
						target: target.label,
						invocation,
						reason: verdict.reason,
						exitCode: -1
					};
				}
				if (args.run === false) {
					return {
						text: [
							`校验通过：${verdict.reason}`,
							`目标：${target.label}`,
							`将要执行的命令：${args.command}`,
							`等价调用：${invocation}`,
							'未执行（run: false）。'
						].join('\n'),
						allowed: true,
						executed: false,
						command: args.command,
						target: target.label,
						invocation,
						reason: verdict.reason,
						exitCode: 0
					};
				}
				const script = args.command;
				const timeoutMs = timeoutOrDefault(args.timeoutMs, 30000, 300000);
				const result =
					target.transport === 'local'
						? await runLocalScript({ script, cwd: target.workdir ?? undefined, timeoutMs })
						: await runRemoteScript({ script, target, timeoutMs });
				const stdoutText = excerpt(result.stdout ?? '');
				const stderrText = excerpt(result.stderr ?? '');
				return {
					text: [
						`目标：${target.label}（${result.display}）`,
						`命令：${args.command}`,
						`退出码：${result.code}${result.timedOut === true ? '（超时）' : ''}`,
						result.reason,
						'',
						'stdout:',
						'```text',
						stdoutText,
						'```',
						stderrText === '' ? '' : 'stderr:\n```text\n' + stderrText + '\n```'
					].join('\n'),
					allowed: true,
					executed: true,
					command: args.command,
					target: target.label,
					invocation,
					reason: result.reason,
					exitCode: Number.isInteger(result.code) ? result.code : 1,
					stdout: stdoutText,
					stderr: stderrText
				};
			},
			presentCall: (args) => ({
				card: 'generic',
				title: '板端只读命令',
				kind: 'other',
				rawInput: args
			})
		})
	);

	ctx.tools.register(
		defineTool({
			name: 'ascend_board_run',
			description:
				'Run an explicitly approved task command on an Ascend 310B board: downloading models, creating a workspace, ' +
				'converting ONNX with ATC, running Python/pytest/msame, or executing a tutorial shell script. Unlike ' +
				'`ascend_board_exec`, this tool changes files and may execute build/test code. It requires ' +
				'`allowStateChange:true`; `sudo`, recursive deletion and board reset/upgrade commands require separate ' +
				'explicit switches. Use `dryRun:true` first. Unprivileged commands run in a bubblewrap sandbox with a ' +
				'read-only root and only controlled workspace/deployment/asset/debug roots writable. allowPrivileged=true ' +
				'or allowUnsandboxed=true explicitly leaves the sandbox for system administration or NPU tasks incompatible ' +
				'with user namespaces. The tool returns exit code, duration, stdout and stderr.',
			parameters: {
				target: { type: 'string', description: 'Configured SSH target id or `user@host`; `local` is refused.' },
				command: { type: 'string', required: true, description: 'Shell command to run, for example `python sample.py` or `bash run.sh`.' },
				cwd: { type: 'string', description: 'Absolute board working directory. Defaults to configured workdir; only its workspace subtree, controlled deployments, and /tmp/ascend310b-debug are accepted.' },
				timeoutMs: { type: 'integer', description: 'Execution timeout in milliseconds. Defaults to 120000.' },
				allowStateChange: {
					type: 'boolean',
					description: 'Required true to acknowledge that this task writes files or executes sample code.'
				},
				allowPrivileged: { type: 'boolean', description: 'Allow sudo and explicitly leave the bubblewrap sandbox. Defaults to false.' },
				allowUnsandboxed: { type: 'boolean', description: 'Explicitly leave the bubblewrap sandbox for NPU/DVPP tasks incompatible with user namespaces. Requires allowStateChange=true.' },
				allowDestructive: { type: 'boolean', description: 'Allow rm -r/-f. Defaults to false.' },
				environment: {
					type: 'string',
					enum: ['ascend', 'base', 'none'],
					description: 'Use the mandatory shared conda environment `ascend` (recommended), the board base environment for explicit diagnostics, or a bare shell. Defaults to ascend.'
				},
				dryRun: { type: 'boolean', description: 'Validate and show the task without executing it.' }
			},
			output: { schema: TASK_SCHEMA, render: (_args, value) => [{ type: 'text', text: value.text }] },
			async execute(args) {
				const task = await runTask({
					config,
					targetSelector: args.target,
					command: args.command,
					cwd: args.cwd,
					timeoutMs: timeoutOrDefault(args.timeoutMs, 120000, 600000),
					allowStateChange: args.allowStateChange === true,
					allowPrivileged: args.allowPrivileged === true,
					allowUnsandboxed: args.allowUnsandboxed === true,
					allowDestructive: args.allowDestructive === true,
					environment: args.environment === 'none' ? 'none' : args.environment === 'base' ? 'base' : 'ascend',
					dryRun: args.dryRun === true
				});
				const text = [
					`目标：${task.target}${task.cwd === '' ? '' : `（${task.cwd}）`}`,
					`状态：${task.allowed ? (task.executed ? (task.exitCode === 0 ? '已执行' : '已执行（失败）') : '未执行') : '已拒绝'}`,
					`命令：${task.command}`,
					`说明：${task.reason}`,
					...(task.executed
						? [
								`退出码：${task.exitCode}`,
								`耗时：${task.durationMs} ms`,
								'',
								'stdout:',
								'```text',
								task.stdout ?? '',
								'```',
								...(task.stderr ? ['stderr:', '```text', task.stderr, '```'] : [])
							]
						: [])
				].join('\n');
				return { ...task, text };
			},
			presentCall: (args) => ({ card: 'generic', title: '板端任务执行', kind: 'other', rawInput: args })
		})
	);

	ctx.tools.register(
		defineTool({
			name: 'ascend_apt_install',
			description:
				'Explicitly install apt packages on an Ascend 310B board as HwHiAiUser using sudo. The default sudo ' +
				'password is read from profile config.sudoPassword (falling back to serial.password); it is sent only ' +
				'through SSH stdin. Package names are validated, update/install are fixed apt-get operations, and the ' +
				'tool requires allowStateChange:true. Use dryRun:true first and record the returned command/log.',
			parameters: {
				target: { type: 'string', description: 'Configured target id or configured `user@host`.' },
				packages: {
					type: 'array',
					required: true,
					items: { type: 'string' },
					description: 'apt package names, for example ["v4l-utils", "alsa-utils"]; maximum 24.'
				},
				update: { type: 'boolean', description: 'Run apt-get update before install. Defaults to true.' },
				timeoutMs: { type: 'integer', description: 'Installation timeout in milliseconds. Defaults to 300000.' },
				allowStateChange: { type: 'boolean', description: 'Required true to run apt-get.' },
				dryRun: { type: 'boolean', description: 'Validate and show the command without executing it.' }
			},
			output: { schema: APT_SCHEMA, render: (_args, value) => [{ type: 'text', text: value.text }] },
			async execute(args) {
				const packages = Array.isArray(args.packages) ? args.packages : [];
				const validation = validateAptPackages(packages);
				const target = resolveTarget(config, args.target);
				const update = args.update !== false;
				if (!validation.ok) {
					return {
						text: `apt 安装被拒绝：${validation.reason}`,
						allowed: false,
						executed: false,
						command: '',
						target: target.label,
						packages: [],
						update,
						exitCode: -1,
						reason: validation.reason,
						stdout: '',
						stderr: ''
					};
				}
				if (args.allowStateChange !== true) {
					const reason = 'apt 安装会修改板端系统，必须显式 allowStateChange=true。';
					return {
						text: `apt 安装被拒绝：${reason}`,
						allowed: false,
						executed: false,
						command: '',
						target: target.label,
						packages: validation.packages,
						update,
						exitCode: -1,
						reason,
						stdout: '',
						stderr: ''
					};
				}
				const password = config?.sudoPassword ?? config?.serial?.password;
				try {
					const result = await installAptPackages({
						target,
						password,
						packages: validation.packages,
						update,
						timeoutMs: timeoutOrDefault(args.timeoutMs, 300000, 600000),
						dryRun: args.dryRun === true
					});
					const text = [
						`目标：${target.label}`,
						`状态：${result.allowed ? (result.executed ? (result.ok ? '安装完成' : '安装失败') : 'dry-run 未执行') : '已拒绝'}`,
						`软件包：${(result.packages ?? validation.packages).join(' ')}`,
						`更新索引：${update ? '是' : '否'}`,
						`说明：${result.reason}`,
						`命令：${result.command ?? ''}`,
						...(result.executed
							? ['', 'stdout:', '```text', result.stdout ?? '', '```', ...(result.stderr ? ['stderr:', '```text', result.stderr, '```'] : [])]
							: [])
					].join('\n');
					return {
						text,
						allowed: result.allowed === true,
						executed: result.executed === true,
						command: result.command ?? '',
						target: target.label,
						packages: result.packages ?? validation.packages,
						update,
						exitCode: Number.isInteger(result.code) ? result.code : -1,
						reason: result.reason ?? 'apt 安装结束。',
						stdout: result.stdout ?? '',
						stderr: result.stderr ?? ''
					};
				} catch (error) {
					const reason = String(error?.message ?? error);
					return {
						text: `apt 安装失败：${reason}`,
						allowed: true,
						executed: false,
						command: '',
						target: target.label,
						packages: validation.packages,
						update,
						exitCode: -1,
						reason,
						stdout: '',
						stderr: ''
					};
				}
			},
			presentCall: (args) => ({ card: 'generic', title: 'apt 系统安装', kind: 'other', rawInput: args })
		})
	);

	ctx.tools.register(
		defineTool({
			name: 'ascend_model_download',
			description:
				'Download a tutorial asset to a configured Ascend 310B board. Huawei OBS URLs download directly. ' +
				'Hugging Face downloads use `https://hf-mirror.com` instead of huggingface.co. GitHub URLs are rewritten ' +
				'through a web proxy (default `https://gh-proxy.com/`). Set `allowStateChange:true`; use `dryRun:true` to ' +
				'inspect the resolved URL and command without writing. The destination must be a file path under the configured ' +
				'workspace, controlled assets directory, or /tmp/ascend310b-debug.',
			parameters: {
				target: { type: 'string', description: 'Configured SSH target id or `user@host`; `local` is refused.' },
				source: {
					type: 'string',
					enum: ['huawei', 'hf', 'github', 'direct'],
					description: 'Download source policy.'
				},
				url: { type: 'string', description: 'Huawei cloud, GitHub, or direct HTTP(S) URL.' },
				repoId: { type: 'string', description: 'Hugging Face repository id, for example `org/model`.' },
				filename: { type: 'string', description: 'Hugging Face file path to download.' },
				revision: { type: 'string', description: 'Hugging Face revision. Defaults to main.' },
				destination: { type: 'string', description: 'Destination file path on the board.' },
				sha256: { type: 'string', description: 'Optional expected SHA-256 (64 hex characters); verified before the final rename.' },
				cwd: { type: 'string', description: 'Board workspace used to resolve a relative destination; requires the configured workdir.' },
				githubProxy: { type: 'string', description: 'GitHub web proxy prefix. Defaults to https://gh-proxy.com/.' },
				timeoutMs: { type: 'integer', description: 'Download timeout in milliseconds. Defaults to 300000.' },
				allowStateChange: { type: 'boolean', description: 'Required true to write the destination file.' },
				dryRun: { type: 'boolean', description: 'Validate and show the resolved URL without downloading.' }
			},
			output: { schema: DOWNLOAD_SCHEMA, render: (_args, value) => [{ type: 'text', text: value.text }] },
			async execute(args) {
				try {
					const target = resolveTarget(config, args.target);
					const workingDir = resolveTaskCwd(target, args.cwd);
					const destination = resolveDownloadDestination(target, workingDir, args.destination);
					const resolved = normalizeDownload({
						source: args.source,
						url: args.url,
						repoId: args.repoId,
						filename: args.filename,
						revision: args.revision ?? 'main',
						githubProxy: args.githubProxy ?? config?.githubProxy
					});
					const expectedSha256 = typeof args.sha256 === 'string' && args.sha256.trim() !== ''
						? args.sha256.trim().toLowerCase()
						: null;
					if (expectedSha256 !== null && !/^[0-9a-f]{64}$/u.test(expectedSha256)) {
						throw new Error('sha256 必须是 64 位十六进制字符串。');
					}
					const command = downloadCommand(resolved.url, destination, expectedSha256);
					const task = await runTask({
						config,
						targetSelector: args.target,
						command,
						cwd: workingDir,
						timeoutMs: timeoutOrDefault(args.timeoutMs, 300000, 600000),
						allowStateChange: args.allowStateChange === true,
						allowDestructive: true,
						environment: 'none',
						dryRun: args.dryRun === true
					});
					const displayUrl = redactDownloadUrl(resolved.url);
					const displayCommand = downloadCommand(displayUrl, destination, expectedSha256);
					const output = {
						...task,
						command: displayCommand,
						source: args.source,
						resolvedUrl: displayUrl,
						destination,
						integrity: downloadIntegrity(task, expectedSha256),
						sha256: expectedSha256 ?? '',
						text: [
							`下载源：${args.source}`,
							`解析 URL：${displayUrl}`,
							`目标文件：${destination}`,
							`完整性：${expectedSha256 === null ? '未提供预期 SHA-256' : `SHA-256 ${expectedSha256}`}`,
							`状态：${task.allowed ? (task.executed ? (task.exitCode === 0 ? '已下载' : '下载失败') : '未执行') : '已拒绝'}`,
							`命令：${displayCommand}`,
							`说明：${task.reason}`,
							...(task.executed
								? [`退出码：${task.exitCode}`, `耗时：${task.durationMs} ms`, 'stdout:', '```text', task.stdout ?? '', '```', ...(task.stderr ? ['stderr:', '```text', task.stderr, '```'] : [])]
								: [])
						].join('\n')
					};
					return output;
				} catch (error) {
					const reason = String(error?.message ?? error);
					return {
						text: `下载请求被拒绝：${reason}`,
						allowed: false,
						executed: false,
						command: '',
						target: '未执行',
						cwd: '',
						exitCode: -1,
						durationMs: 0,
						reason,
						source: String(args.source ?? ''),
						resolvedUrl: '',
						destination: String(args.destination ?? ''),
						integrity: 'not-provided',
						sha256: ''
					};
				}
			},
			presentCall: (args) => ({ card: 'generic', title: '模型下载', kind: 'other', rawInput: args })
		})
	);

	ctx.tools.register(
		defineTool({
			name: 'ascend_ui_capture',
			description:
				'Capture an Ascend tutorial frontend URL to a PNG using the host machine\'s Edge/Chrome headless browser. ' +
				'This is host-side output: start the board service first with `ascend_board_run`, then capture its HTTP URL. ' +
				'Requires `allowStateChange:true` to write the PNG. The output must be under artifactRoot (default: current ' +
				'workspace) and must end in .png. Returns path, dimensions, bytes and elapsed time.',
			parameters: {
				url: { type: 'string', description: 'HTTP(S) frontend URL, for example http://192.0.2.10:7860/.' },
				output: { type: 'string', description: 'PNG path under artifactRoot.' },
				width: { type: 'integer', description: 'Viewport width. Defaults to 1440.' },
				height: { type: 'integer', description: 'Viewport height. Defaults to 900.' },
				waitMs: { type: 'integer', description: 'Virtual time budget before screenshot. Defaults to 1000.' },
				timeoutMs: { type: 'integer', description: 'Browser timeout in milliseconds. Defaults to 30000.' },
				browserPath: { type: 'string', description: 'Optional Edge/Chrome executable path.' },
				allowStateChange: { type: 'boolean', description: 'Required true to write the screenshot file.' }
			},
			output: { schema: CAPTURE_SCHEMA, render: (_args, value) => [{ type: 'text', text: value.text }] },
			async execute(args) {
				const width = Number.isInteger(args.width) ? args.width : 1440;
				const height = Number.isInteger(args.height) ? args.height : 900;
				const path = String(args.output ?? '');
				if (args.allowStateChange !== true) {
					return {
						text: '截图需要显式 allowStateChange=true。',
						allowed: false,
						executed: false,
						url: String(args.url ?? ''),
						path,
						width,
						height,
						bytes: 0,
						sha256: '',
						durationMs: 0,
						browser: '',
						reason: '截图会写入宿主机文件，需要显式确认。'
					};
				}
				try {
					const output = resolveCapturePath(config, args.output);
					const result = await captureScreenshot({
						url: args.url,
						output,
						width,
						height,
						waitMs: Number.isInteger(args.waitMs) ? args.waitMs : 1000,
						timeoutMs: timeoutOrDefault(args.timeoutMs, 30000, 300000),
						browserPath: args.browserPath ?? config?.browserPath
					});
					return {
						text: [
							`页面：${result.url}`,
							`截图：${result.path}`,
							`尺寸：${result.width}x${result.height}`,
							`大小：${result.bytes} bytes`,
							`SHA-256：${result.sha256}`,
							`浏览器：${result.browser}`,
							`耗时：${result.durationMs} ms`
						].join('\n'),
						allowed: true,
						executed: true,
						...result,
						reason: '截图完成。'
					};
				} catch (error) {
					const reason = String(error?.message ?? error);
					return {
						text: `截图失败：${reason}`,
						allowed: false,
						executed: false,
						url: String(args.url ?? ''),
						path,
						width,
						height,
						bytes: 0,
						sha256: '',
						durationMs: 0,
						browser: findBrowser({ browserPath: args.browserPath ?? config?.browserPath }) ?? '',
						reason
					};
				}
			},
			presentCall: (args) => ({ card: 'generic', title: '前端截图', kind: 'other', rawInput: args })
		})
	);

	ctx.tools.register(
		defineTool({
			name: 'ascend_serial_probe',
			description:
				'Open the board serial console (for example COM23 or /dev/ttyUSB0), log in only as HwHiAiUser with profile ' +
				'serial credentials, and run a fixed read-only network probe. Returns hostname, IPv4 addresses, interfaces ' +
				'and default route. Use this when the board has no known LAN address and SSH discovery cannot find it.',
			parameters: {
				port: { type: 'string', description: 'Serial port. Defaults to config.serial.port or auto.' },
				baudRate: { type: 'integer', description: 'Baud rate. Defaults to config.serial.baudRate.' },
				timeoutMs: { type: 'integer', description: 'Serial prompt/command timeout in milliseconds.' }
			},
			output: {
				schema: {
					type: 'object',
					additionalProperties: false,
					properties: {
						ok: { type: 'boolean', required: true },
						text: { type: 'string', required: true },
						port: { type: 'string', required: true },
						user: { type: 'string', required: true },
						hostname: { type: 'string', required: true },
						ipAddress: { type: 'string', required: true },
						hostnameIps: { type: 'array', required: true, items: { type: 'string' } },
						interfaces: {
							type: 'array',
							required: true,
							items: {
								type: 'object',
								additionalProperties: false,
								properties: {
									name: { type: 'string', required: true },
									ipv4: { type: 'string', required: true }
								}
							}
						},
						macAddress: { type: 'string', required: true },
						foundCount: { type: 'integer', required: true },
						defaultRoute: { type: 'string', required: true },
						routes: { type: 'array', required: true, items: { type: 'string' } },
						error: { type: 'string' }
					}
				},
				render: (_args, value) => [{ type: 'text', text: value.text }]
			},
			async execute(args) {
				const settings = serialSettings(config, args);
				const validation = validateSerialSettings(settings);
				if (!validation.ok) {
					logSerialValidationFailure(config, 'probe', settings, SERIAL_PROBE_COMMANDS, validation.reason);
					return {
						ok: false,
						text: `串口配置失败：${validation.reason}`,
						port: String(settings.port ?? ''),
						user: String(settings.user ?? ''),
						hostname: '',
						ipAddress: '',
						hostnameIps: [],
						interfaces: [],
						macAddress: '',
						foundCount: 0,
						defaultRoute: '',
						routes: [],
						error: validation.reason
					};
				}
				try {
					const result = await withSerialSessionLog(
						config,
						{ operation: 'probe', settings, commands: SERIAL_PROBE_COMMANDS },
						(onEvent) => runSerialProbeAndDiscovery(config, settings, null, onEvent)
					);
					const discovery = result.discovery;
					const lines = [
						`串口：${result.port}（${settings.baudRate} 8N1）`,
						`用户：${result.user}`,
						`主机名：${result.hostname ?? '未采集'}`,
						`当前 IPv4：${result.ipAddress ?? '未配置网络（仅串口）'}`,
						`MAC：${result.macAddress ?? '未采集'}`,
						`系统：${result.facts?.os?.value ?? '未采集'} · ${result.facts?.soc?.value ?? 'SoC未采集'} · ${result.facts?.cannVersion?.value ?? 'CANN未采集'}`,
						`存储：${(result.facts?.storage?.value ?? []).map((item) => `${item.kind} ${item.mount} ${item.availableBytes} bytes可用`).join('；') || '未采集'}`,
						...((result.systemError ?? '') === '' ? [] : [`系统刷新提示：${result.systemError}`]),
						`默认路由：${result.defaultRoute ?? '未采集'}`,
						'',
						'接口：',
						...(result.interfaces.length === 0 ? ['- 未采集'] : result.interfaces.map((entry) => `- ${entry.name}: ${entry.ipv4}`)),
						'',
						`已写入设备列表：${discovery.found.length} 块`,
						...(discovery.errors.length === 0 ? [] : ['网络探测提示：', ...discovery.errors.map((item) => `- ${item}`)]),
						'后续可用：ascend_probe target=HwHiAiUser@<当前 IPv4>'
					];
					return {
						ok: true,
						text: lines.join('\n'),
						port: result.port,
						user: result.user,
						hostname: result.hostname ?? '',
						ipAddress: result.ipAddress ?? '',
						hostnameIps: result.hostnameIps,
						interfaces: result.interfaces,
						macAddress: result.macAddress ?? '',
						foundCount: discovery.found.length,
						defaultRoute: result.defaultRoute ?? '',
						routes: result.routes
					};
				} catch (error) {
					const message = String(error?.message ?? error);
					return {
						ok: false,
						text: `串口探测失败：${message}`,
						port: String(settings.port ?? ''),
						user: String(settings.user ?? ''),
						hostname: '',
						ipAddress: '',
						hostnameIps: [],
						interfaces: [],
						macAddress: '',
						foundCount: 0,
						defaultRoute: '',
						routes: [],
						error: message
					};
				}
			},
			presentCall: (args) => ({ card: 'generic', title: '串口网络探测', kind: 'other', rawInput: args })
		})
	);

	ctx.tools.register(
		defineTool({
			name: 'ascend_serial_exec',
			description:
				'Run one read-only diagnostic command over the logged-in serial console as HwHiAiUser. This is the recovery ' +
				'path when SSH is unavailable. Commands are checked by the same allowlist as ascend_board_exec; serial ' +
				'credentials must come from profile serial configuration.',
			parameters: {
				command: { type: 'string', required: true, description: 'Single read-only command, e.g. hostname -I.' },
				port: { type: 'string', description: 'Serial port. Defaults to config.serial.port or auto.' },
				baudRate: { type: 'integer', description: 'Baud rate. Defaults to config.serial.baudRate.' },
				timeoutMs: { type: 'integer', description: 'Serial prompt/command timeout in milliseconds.' }
			},
			output: {
				schema: {
					type: 'object',
					additionalProperties: false,
					properties: {
						ok: { type: 'boolean', required: true },
						allowed: { type: 'boolean', required: true },
						executed: { type: 'boolean', required: true },
						text: { type: 'string', required: true },
						port: { type: 'string', required: true },
						command: { type: 'string', required: true },
						stdout: { type: 'string', required: true },
						exitCode: { type: 'integer', required: true },
						reason: { type: 'string', required: true }
					}
				},
				render: (_args, value) => [{ type: 'text', text: value.text }]
			},
			async execute(args) {
				const command = String(args.command ?? '');
				const verdict = validateReadOnlyCommand(command);
				const settings = serialSettings(config, args);
				if (!verdict.ok) {
					return {
						ok: false,
						allowed: false,
						executed: false,
						text: `串口命令被拒绝：${verdict.reason}`,
						port: String(settings.port ?? ''),
						command,
						stdout: '',
						exitCode: -1,
						reason: verdict.reason
					};
				}
				const validation = validateSerialSettings(settings);
				if (!validation.ok) {
					logSerialValidationFailure(config, 'exec', settings, [command], validation.reason);
					return {
						ok: false,
						allowed: true,
						executed: false,
						text: `串口配置失败：${validation.reason}`,
						port: String(settings.port ?? ''),
						command,
						stdout: '',
						exitCode: -1,
						reason: validation.reason
					};
				}
				try {
					const result = await withSerialSessionLog(
						config,
						{ operation: 'exec', settings, commands: [command] },
						(onEvent) => runSerialCommand(settings, command, { onEvent })
					);
					const ok = result.exitCode === 0;
					return {
						ok,
						allowed: true,
						executed: true,
						text: [
							`串口命令：${command}`,
							`端口：${result.port}`,
							`退出码：${result.exitCode}`,
							'',
							result.stdout || '（无输出）'
						].join('\n'),
						port: result.port,
						command,
						stdout: result.stdout,
						exitCode: result.exitCode,
						reason: ok ? '串口只读命令完成。' : `串口只读命令返回非零退出码 ${result.exitCode}。`
					};
				} catch (error) {
					const reason = String(error?.message ?? error);
					return {
						ok: false,
						allowed: true,
						executed: false,
						text: `串口命令失败：${reason}`,
						port: String(settings.port ?? ''),
						command,
						stdout: '',
						exitCode: -1,
						reason
					};
				}
			},
			presentCall: (args) => ({ card: 'generic', title: '串口诊断', kind: 'other', rawInput: args })
		})
	);

	registerDiscoveryTool(ctx, config, defineTool);

	// The browser panel reads the same report over HTTP. A headless composition
	// keeps the tools and simply skips these two routes.
	ctx.inject(['webServer'], (scope) => {		const json = (response, status, value) => {
			const body = JSON.stringify(value);
			response.writeHead(status, {
				'content-type': 'application/json; charset=utf-8',
				'cache-control': 'no-store',
				'content-length': Buffer.byteLength(body)
			});
			response.end(body);
		};

		const reportHandler = async (request, response) => {
			try {
				const requestError = httpRequestError(request, ['GET', 'HEAD']);
				if (requestError !== null) {
					json(response, requestError.status, { ok: false, error: requestError.error });
					return;
				}
				const url = new URL(request.url ?? REPORT_PATH, 'http://localhost');
				const requestedTargetId = url.searchParams.get('target');
				const rememberedTargetId = readInventory(inventoryPath(config)).preferences?.lastTarget;
				const targetId = requestedTargetId ?? (typeof rememberedTargetId === 'string' ? rememberedTargetId : undefined);
				const fresh = url.searchParams.get('fresh') === '1';
				const samples = sampleIndexFor(config);
				const repoRoot = samples.repoRoot;
				let target;
				try {
					target = resolveTarget(config, targetId);
				} catch (error) {
					// A deleted/renamed remembered target must not make the panel blank.
					if (requestedTargetId !== null) throw error;
					target = resolveTarget(config);
				}
				if (requestedTargetId !== null) rememberLastTarget(config, target.id);
				const key = target.id;
				const targets = publicTargets(config);
				const publicTarget = targets.find((candidate) => candidate.id === key) ?? {
					id: target.id,
					label: target.label,
					transport: target.transport,
					host: target.host ?? '',
					user: target.user ?? '',
					port: target.port ?? null,
					isConfigured: target.isConfigured === true
				};
				const cached = reportCache.get(key);
				if (!fresh && cached !== undefined && Date.now() - cached.at < 120000) {
					json(response, 200, cached.value);
					return;
				}
				const index = samples.index;
				const value = {
					ok: true,
					repoRoot,
					repoRootNote: samples.note,
					generatedAt: new Date().toISOString(),
					probedAt: null,
					source: 'not-probed',
					target: publicTarget,
					targets,
					boards: publicInventory(config),
					board: null,
					facts: {},
					scope: {
						applicable: 'unknown',
						family: null,
						soc: null,
						supportedSocs: [...SUPPORTED_SOCS],
						message: '尚未探测，无法确认是否为昇腾 310B。'
					},
					pairing: {
						verdict: 'incomplete',
						evidence: 'untested',
						reasons: ['尚无设备信息。设备插拔或配置变化后点击「更新设备信息」。'],
						nextActions: []
					},
					missingCore: ['soc', 'cannVersion', 'driverVersion'],
					knowledge: ENTRIES.map((entry) => ({
						id: entry.id,
						title: entry.title,
						area: entry.area,
						stage: entry.stage,
						symptoms: entry.symptoms
					})),
					areas: Object.values(AREAS),
					caseDependencies: CASE_DEPENDENCIES,
					samples: index.entries.map(panelSample),
					versionLines: CANN_RELEASE_LINES.map((line) => ({ line: line.line, note: line.note ?? '' })),
					observedStacks: OBSERVED_STACKS.map((stack) => ({
						id: stack.id,
						board: stack.board,
						soc: stack.soc,
						tier: stack.tier,
						driver: stack.driver,
						firmware: stack.firmware,
						cann: stack.cann,
						status: stack.status
					}))
				};
				const retained = cached?.value ?? readSavedReport(config, key);
				if (retained !== null && retained !== undefined) {
					// Keep the last successful probe visible until a new one runs.
					Object.assign(value, {
						probedAt: retained.probedAt,
						cameraUpdatedAt: retained.cameraUpdatedAt,
						categoryUpdatedAt: retained.categoryUpdatedAt,
						source: retained.source,
						board: retained.board,
						facts: retained.facts,
						scope: retained.scope,
						pairing: retained.pairing,
						missingCore: retained.missingCore,
						inventoryChange: retained.inventoryChange ?? null,
						transport: retained.transport,
						rawExcerpt: retained.rawExcerpt
					});
				}
				reportCache.set(key, { at: Date.now(), value });
				json(response, 200, value);
			} catch (error) {
				json(response, 500, { ok: false, error: String(error?.message ?? error) });
			}
		};

		const probeHandler = async (request, response) => {
			try {
				const requestError = httpRequestError(request, ['POST']);
				if (requestError !== null) {
					json(response, requestError.status, { ok: false, error: requestError.error });
					return;
				}
				let body = '';
				for await (const chunk of request) {
					body += chunk;
					if (body.length > 1_000_000) {
						json(response, 413, { ok: false, error: '探测请求体超过 1 MB。' });
						return;
					}
				}
				const payload = body.trim() === '' ? {} : JSON.parse(body);
				const targetId = typeof payload.target === 'string' ? payload.target : undefined;
				const rawText = typeof payload.rawText === 'string' ? payload.rawText : undefined;
				const result = await collectEnvironment({ config, targetSelector: targetId, rawText, timeoutMs: 60000 });
				const report = environmentReport(result);
				const inventoryChange = recordEnvironment(config, result);
				rememberLastTarget(config, result.target.id);
				const samples = sampleIndexFor(config);
				const repoRoot = samples.repoRoot;
				const index = samples.index;
				const value = {
					ok: result.transport.ok !== false && report.board !== null,
					repoRoot,
					repoRootNote: samples.note,
					generatedAt: new Date().toISOString(),
					probedAt: new Date().toISOString(),
					source: result.source,
					target: result.target,
					targets: publicTargets(config),
					boards: publicInventory(config),
					board: report.board,
					facts: serializeEnvironment(result.environment).facts,
					scope: report.scope,
					pairing: report.pairing,
					missingCore: result.environment.missingCore ?? [],
					inventoryChange: inventoryChange ?? null,
					transport: { ok: result.transport.ok, reason: result.transport.reason, display: result.transport.display },
					rawExcerpt: excerpt(result.rawText),
					knowledge: ENTRIES.map((entry) => ({
						id: entry.id,
						title: entry.title,
						area: entry.area,
						stage: entry.stage,
						symptoms: entry.symptoms
					})),
					areas: Object.values(AREAS),
					caseDependencies: CASE_DEPENDENCIES,
					samples: index.entries.map(panelSample),
					versionLines: CANN_RELEASE_LINES.map((line) => ({ line: line.line, note: line.note ?? '' })),
					observedStacks: OBSERVED_STACKS.map((stack) => ({
						id: stack.id,
						board: stack.board,
						soc: stack.soc,
						tier: stack.tier,
						driver: stack.driver,
						firmware: stack.firmware,
						cann: stack.cann,
						status: stack.status
					}))
				};
				if (value.ok === true) {
					reportCache.set(result.target.id, { at: Date.now(), value });
					rememberSavedReport(config, value);
				} else {
					reportCache.delete(result.target.id);
				}
				json(response, 200, value);
			} catch (error) {
				json(response, 500, { ok: false, error: String(error?.message ?? error) });
			}
		};

		const discoverHandler = async (request, response) => {
			const controller = new AbortController();
			const abort = () => controller.abort();
			const responseClosed = () => {
				if (response.writableEnded !== true) abort();
			};
			request.once?.('aborted', abort);
			response.once?.('close', responseClosed);
			try {
				const requestError = httpRequestError(request, ['POST']);
				if (requestError !== null) {
					json(response, requestError.status, { ok: false, error: requestError.error });
					return;
				}
				let body = '';
				for await (const chunk of request) {
					body += chunk;
					if (body.length > 1_000_000) {
						json(response, 413, { ok: false, error: '发现请求体超过 1 MB。' });
						return;
					}
				}
				const payload = body.trim() === '' ? {} : JSON.parse(body);
				const discovery = config?.discovery ?? {};
				const cidrs = await resolveDiscoveryCidrsForScan(payload.cidrs, discovery.cidrs);
				const result = await discoverNetwork({
					...discoveryOptions(config, payload),
					cidrs,
					signal: controller.signal
				});
				if (controller.signal.aborted) return;
				// Discovery changes the inventory and target list. Do not let a
				// report generated before the scan hide a newly found board for the
				// full cache TTL.
				reportCache.clear();
				json(response, 200, { ok: true, ...result, targets: publicTargets(config), boards: publicInventory(config) });
			} catch (error) {
				if (!controller.signal.aborted) {
					json(response, 500, { ok: false, error: String(error?.message ?? error) });
				}
			} finally {
				request.removeListener?.('aborted', abort);
				response.removeListener?.('close', responseClosed);
			}
		};

		const livenessHandler = async (request, response) => {
			try {
				const requestError = httpRequestError(request, ['POST']);
				if (requestError !== null) {
					json(response, requestError.status, { ok: false, error: requestError.error });
					return;
				}
				let body = '';
				for await (const chunk of request) {
					body += chunk;
					if (body.length > 256 * 1024) {
						json(response, 413, { ok: false, error: '在线检测请求体超过 256 KB。' });
						return;
					}
				}
				const payload = body.trim() === '' ? {} : JSON.parse(body);
				const targetIds = Array.isArray(payload.targets)
					? [...new Set(payload.targets.filter((value) => typeof value === 'string' && value.trim() !== '').map((value) => value.trim()))].slice(0, 200)
					: null;
				const result = await checkTargetLiveness(config, {
					targetIds,
					timeoutMs: payload.timeoutMs
				});
				json(response, 200, { ok: true, ...result });
			} catch (error) {
				json(response, 400, { ok: false, error: String(error?.message ?? error) });
			}
		};

		const categoryRefreshSpecs = {
			camera: { label: '摄像头', script: buildCameraProbeScript },
			audio: { label: '音频接口', script: buildAudioProbeScript },
			system: { label: '系统信息', script: buildSystemProbeScript }
		};
		const categoryRefreshHandler = (category) => async (request, response) => {
			const startedAt = Date.now();
			const spec = categoryRefreshSpecs[category];
			try {
				const requestError = httpRequestError(request, ['POST']);
				if (requestError !== null) {
					json(response, requestError.status, { ok: false, error: requestError.error });
					return;
				}
				let body = '';
				for await (const chunk of request) {
					body += chunk;
					if (body.length > 64 * 1024) {
						json(response, 413, { ok: false, error: `${spec.label}刷新请求体超过 64 KB。` });
						return;
					}
				}
				const payload = body.trim() === '' ? {} : JSON.parse(body);
				const result = await collectCategoryEnvironment({
					config,
					targetSelector: typeof payload.target === 'string' ? payload.target : undefined,
					script: spec.script(),
					label: spec.label,
					timeoutMs: timeoutOrDefault(payload.timeoutMs, category === 'system' ? 45000 : 30000, 60000)
				});
				if (result.transport.ok === false) {
					json(response, 502, { ok: false, error: result.transport.reason });
					return;
				}
				const updatedAt = new Date().toISOString();
				let metadata = {};
				if (category === 'system') {
					const report = environmentReport({
						environment: result.environment,
						target: result.target,
						source: result.target.transport
					});
					metadata = {
						probedAt: updatedAt,
						source: result.target.transport,
						board: report.board,
						pairing: report.pairing,
						scope: report.scope,
						missingCore: result.environment.missingCore ?? [],
						transport: {
							ok: result.transport.ok,
							reason: result.transport.reason,
							display: result.transport.display
						}
					};
				}
				mergeSavedFacts(config, result.target, result.facts, category, updatedAt, metadata);
				json(response, 200, {
					ok: true,
					category,
					target: publicTargets(config).find((target) => target.id === result.target.id) ?? null,
					facts: result.facts,
					...metadata,
					updatedAt,
					durationMs: Date.now() - startedAt
				});
			} catch (error) {
				json(response, 400, { ok: false, error: String(error?.message ?? error), durationMs: Date.now() - startedAt });
			}
		};
		const cameraRefreshHandler = categoryRefreshHandler('camera');
		const audioRefreshHandler = categoryRefreshHandler('audio');
		const systemRefreshHandler = categoryRefreshHandler('system');

		const cameraPreviewHandler = async (request, response) => {
			try {
				const requestError = httpRequestError(request, ['GET']);
				if (requestError !== null) {
					json(response, requestError.status, { ok: false, error: requestError.error });
					return;
				}
				const url = new URL(request.url ?? '', 'http://127.0.0.1');
				const file = url.searchParams.get('file') ?? '';
				if (!CAMERA_IMAGE_PATH.test(file)) {
					json(response, 422, { ok: false, error: '只允许读取插件固定目录中的 camera-*.jpg。' });
					return;
				}
				const target = resolveTarget(config, url.searchParams.get('target') ?? undefined);
				if (target.transport === 'local') {
					json(response, 422, { ok: false, error: '摄像头预览只允许已配置的 SSH 开发板。' });
					return;
				}
				const transport = await runRemoteScript({
					target,
					timeoutMs: 15000,
					script: `size=$(wc -c < '${file}') || exit 1; [ "$size" -le 5242880 ] || exit 13; base64 < '${file}'`
				});
				if (transport.ok === false) {
					json(response, 502, { ok: false, error: transport.reason });
					return;
				}
				const image = Buffer.from(String(transport.stdout ?? '').replace(/\s+/gu, ''), 'base64');
				if (image.length < 4 || image.length > 5 * 1024 * 1024 || image[0] !== 0xff || image[1] !== 0xd8 || image[2] !== 0xff) {
					json(response, 422, { ok: false, error: '板端文件不是有效的受限大小 JPEG。' });
					return;
				}
				response.writeHead(200, {
					'content-type': 'image/jpeg',
					'content-length': image.length,
					'cache-control': 'no-store',
					'x-content-type-options': 'nosniff'
				});
				response.end(image);
			} catch (error) {
				json(response, 400, { ok: false, error: String(error?.message ?? error) });
			}
		};

		const peripheralHandler = (action) => async (request, response) => {
			const controller = new AbortController();
			const abort = () => controller.abort();
			const responseClosed = () => {
				if (response.writableEnded !== true) abort();
			};
			request.once?.('aborted', abort);
			response.once?.('close', responseClosed);
			try {
				const requestError = httpRequestError(request, ['POST']);
				if (requestError !== null) {
					json(response, requestError.status, { ok: false, error: requestError.error });
					return;
				}
				let body = '';
				for await (const chunk of request) {
					body += chunk;
					if (body.length > 64 * 1024) {
						json(response, 413, { ok: false, error: '外设请求体超过 64 KB。' });
						return;
					}
				}
				const payload = body.trim() === '' ? {} : JSON.parse(body);
				const result = await executePeripheralOperation(config, action, payload, { signal: controller.signal });
				if (controller.signal.aborted) return;
				const status = result.ok === true ? 200 : result.data?.errorCode === 'PERIPHERAL_BUSY' ? 409 : 422;
				json(response, status, {
					ok: result.ok === true,
					result,
					...(result.ok === true ? {} : { error: result.text })
				});
			} catch (error) {
				if (!controller.signal.aborted) {
					json(response, 400, { ok: false, error: String(error?.message ?? error) });
				}
			} finally {
				request.removeListener?.('aborted', abort);
				response.removeListener?.('close', responseClosed);
			}
		};
		const cameraCaptureHandler = peripheralHandler('camera-capture');
		const microphoneRecordHandler = peripheralHandler('microphone-record');
		const speakerTestHandler = peripheralHandler('speaker-test');
		const playRecordingHandler = peripheralHandler('play-recording');

		const bindHandler = async (request, response) => {
			try {
				const requestError = httpRequestError(request, ['POST']);
				if (requestError !== null) {
					json(response, requestError.status, { ok: false, error: requestError.error });
					return;
				}
				let body = '';
				for await (const chunk of request) {
					body += chunk;
					if (body.length > 1_000_000) {
						json(response, 413, { ok: false, error: '绑定请求体超过 1 MB。' });
						return;
					}
				}
				const payload = body.trim() === '' ? {} : JSON.parse(body);
				const configuredId = typeof payload.configuredTarget === 'string' ? payload.configuredTarget : '';
				const discoveredId = typeof payload.discoveredTarget === 'string' ? payload.discoveredTarget : '';
				if (configuredId === '' || discoveredId === '') {
					json(response, 400, { ok: false, error: '必须同时指定 configuredTarget 和 discoveredTarget。' });
					return;
				}
				rememberBinding(config, configuredId, discoveredId);
				reportCache.clear();
				json(response, 200, {
					ok: true,
					configuredTarget: configuredId,
					discoveredTarget: discoveredId,
					targets: publicTargets(config),
					boards: publicInventory(config)
				});
			} catch (error) {
				json(response, 400, { ok: false, error: String(error?.message ?? error) });
			}
		};

		const serialSessionsHandler = async (request, response) => {
			const requestError = httpRequestError(request, ['GET', 'HEAD']);
			if (requestError !== null) {
				json(response, requestError.status, { ok: false, error: requestError.error });
				return;
			}
			const id = new URL(request.url ?? SERIAL_SESSIONS_PATH, 'http://localhost').searchParams.get('id');
			if (id === null || id === '') {
				json(response, 200, { ok: true, sessions: listSerialSessionLogs(config) });
				return;
			}
			const log = readSerialSessionLog(config, id);
			if (log === null) {
				json(response, 404, { ok: false, error: '未找到串口会话日志。' });
				return;
			}
			json(response, 200, { ok: true, session: log });
		};
		const serialLogClearHandler = async (request, response) => {
			try {
				const requestError = httpRequestError(request, ['POST']);
				if (requestError !== null) {
					json(response, requestError.status, { ok: false, error: requestError.error });
					return;
				}
				let body = '';
				for await (const chunk of request) {
					body += chunk;
					if (body.length > 64 * 1024) {
						json(response, 413, { ok: false, error: '清理请求体超过 64 KB。' });
						return;
					}
				}
				const payload = body.trim() === '' ? {} : JSON.parse(body);
				if (payload.confirm !== true) {
					json(response, 400, { ok: false, error: '清理串口日志必须显式传入 confirm=true。' });
					return;
				}
				json(response, 200, { ok: true, ...clearSerialSessionLogs(config, { confirm: true }) });
			} catch (error) {
				json(response, 400, { ok: false, error: String(error?.message ?? error) });
			}
		};

		const serialHandler = async (request, response) => {
			const controller = new AbortController();
			const abort = () => controller.abort();
			const responseClosed = () => {
				if (response.writableEnded !== true) abort();
			};
			request.once?.('aborted', abort);
			response.once?.('close', responseClosed);
			try {
				const requestError = httpRequestError(request, ['POST']);
				if (requestError !== null) {
					json(response, requestError.status, { ok: false, error: requestError.error });
					return;
				}
				let body = '';
				for await (const chunk of request) {
					body += chunk;
					if (body.length > 1_000_000) {
						json(response, 413, { ok: false, error: '串口请求体超过 1 MB。' });
						return;
					}
				}
				const payload = body.trim() === '' ? {} : JSON.parse(body);
				const settings = serialSettings(config, payload);
				const validation = validateSerialSettings(settings);
				if (!validation.ok) {
					logSerialValidationFailure(config, 'panel-probe', settings, SERIAL_PROBE_COMMANDS, validation.reason);
					json(response, 400, { ok: false, error: validation.reason });
					return;
				}
				const result = await withSerialSessionLog(
					config,
					{ operation: 'panel-probe', settings, commands: SERIAL_PROBE_COMMANDS, signal: controller.signal },
					(onEvent) => runSerialProbeAndDiscovery(config, settings, controller.signal, onEvent)
				);
				if (controller.signal.aborted) return;
				const { rawText: _rawText, discovery, ...publicResult } = result;
				// Serial discovery can add a board or update its serial status even
				// when the previous report cache was populated from another view.
				reportCache.clear();
				json(response, 200, {
					ok: true,
					...publicResult,
					found: discovery.found,
					errors: discovery.errors,
					inventoryPath: discovery.inventoryPath,
					targets: publicTargets(config),
					boards: publicInventory(config)
				});
			} catch (error) {
				if (!controller.signal.aborted) {
					json(response, 500, { ok: false, error: String(error?.message ?? error) });
				}
			} finally {
				request.removeListener?.('aborted', abort);
				response.removeListener?.('close', responseClosed);
			}
		};

		scope.effect(
			() => scope.webServer.register({ kind: 'exact', path: REPORT_PATH, handler: reportHandler }),
			'ascend310b-debug: report route'
		);
		scope.effect(
			() => scope.webServer.register({ kind: 'exact', path: PROBE_PATH, handler: probeHandler }),
			'ascend310b-debug: probe route'
		);
		scope.effect(
			() => scope.webServer.register({ kind: 'exact', path: DISCOVER_PATH, handler: discoverHandler }),
			'ascend310b-debug: discover route'
		);
		scope.effect(
			() => scope.webServer.register({ kind: 'exact', path: LIVENESS_PATH, handler: livenessHandler }),
			'ascend310b-debug: liveness route'
		);
		scope.effect(
			() => scope.webServer.register({ kind: 'exact', path: CAMERA_REFRESH_PATH, handler: cameraRefreshHandler }),
			'ascend310b-debug: camera-refresh route'
		);
		scope.effect(
			() => scope.webServer.register({ kind: 'exact', path: AUDIO_REFRESH_PATH, handler: audioRefreshHandler }),
			'ascend310b-debug: audio-refresh route'
		);
		scope.effect(
			() => scope.webServer.register({ kind: 'exact', path: SYSTEM_REFRESH_PATH, handler: systemRefreshHandler }),
			'ascend310b-debug: system-refresh route'
		);
		scope.effect(
			() => scope.webServer.register({ kind: 'exact', path: CAMERA_PREVIEW_PATH, handler: cameraPreviewHandler }),
			'ascend310b-debug: camera-preview route'
		);
		scope.effect(
			() => scope.webServer.register({ kind: 'exact', path: CAMERA_CAPTURE_PATH, handler: cameraCaptureHandler }),
			'ascend310b-debug: camera-capture route'
		);
		scope.effect(
			() => scope.webServer.register({ kind: 'exact', path: MICROPHONE_RECORD_PATH, handler: microphoneRecordHandler }),
			'ascend310b-debug: microphone-record route'
		);
		scope.effect(
			() => scope.webServer.register({ kind: 'exact', path: SPEAKER_TEST_PATH, handler: speakerTestHandler }),
			'ascend310b-debug: speaker-test route'
		);
		scope.effect(
			() => scope.webServer.register({ kind: 'exact', path: PLAY_RECORDING_PATH, handler: playRecordingHandler }),
			'ascend310b-debug: play-recording route'
		);
		scope.effect(
			() => scope.webServer.register({ kind: 'exact', path: BIND_PATH, handler: bindHandler }),
			'ascend310b-debug: bind route'
		);
		scope.effect(
			() => scope.webServer.register({ kind: 'exact', path: SERIAL_PATH, handler: serialHandler }),
			'ascend310b-debug: serial-probe route'
		);
		scope.effect(
			() => scope.webServer.register({ kind: 'exact', path: SERIAL_SESSIONS_PATH, handler: serialSessionsHandler }),
			'ascend310b-debug: serial-sessions route'
		);
		scope.effect(
			() => scope.webServer.register({ kind: 'exact', path: SERIAL_SESSION_CLEAR_PATH, handler: serialLogClearHandler }),
			'ascend310b-debug: serial-sessions-clear route'
		);
	});
}

/** Exported for tests and for the panel's own contract checks. */
export const internals = {
	resolveRepoRoot,
	resolveTarget,
	targetTable,
	publicInventory,
	pruneInventory,
	readSampleIndex,
	resolveInside,
	isSafeHost,
	prepareTaskCommand,
	prepareSandboxedCommand,
	runTask,
	downloadIntegrity,
	annotateLivenessEndpoints,
	checkTargetLiveness,
	recordEnvironment,
	rememberBinding,
	readSavedReport,
	rememberSavedReport,
	forgetSavedReport,
	mergeSavedFacts,
	mergeSavedCameraFacts,
	resolveTaskCwd,
	resolveDownloadDestination,
	REMOTE_WORKSPACE_ROOT,
	REMOTE_DEPLOYMENT_ROOT,
	REMOTE_ASSET_ROOT,
	REMOTE_DEBUG_TMP_ROOT,
	require
};
import { defineTool } from '@deepseek-ai/dsh-tools';
