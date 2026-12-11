import { useEffect, useId, useRef, useState } from 'react';
import { Icon } from './Icon';
import {
  modelIdPattern,
  nativeModelIdLimit,
  outputTokenLimits,
} from '../../../packages/contracts/types.generated.ts';
import {
  classifierEndpoint,
  classifierPresets,
  defaultClassifier,
  systemOnePath,
  type ClassifierConnection,
  type ClassifierPreset,
} from '../../../packages/contracts/classifier-connection.ts';
import {
  compatibleEndpoint,
  compatibleModelIdLimit,
  compatibleModelIdPattern,
  compatiblePresets,
  modelProfiles,
  modelSettingsPath,
  timeoutSeconds,
  type CompatiblePreset,
  type ModelProvider,
  type ModelMetadata,
  type SchemaSupport,
} from '../../../packages/contracts/compatible-model.ts';
import { ApiError, api } from './api';
import { ModelIdInput } from './ModelIdInput';
import anthropicLogo from './assets/providers/anthropic-icon.svg';
import deepseekLogo from './assets/providers/deepseek-icon.svg';
import geminiLogo from './assets/providers/google-gemini-icon.svg';
import lmStudioLogo from './assets/providers/lm-studio-icon.svg';
import ollamaLogo from './assets/providers/ollama-icon.svg';
import openaiLogo from './assets/providers/openai-icon.svg';
import openRouterLogo from './assets/providers/openrouter-icon.svg';
import qwenLogo from './assets/providers/qwen-icon.svg';

type Connection = {
  provider: ModelProvider;
  model: string;
  configured: boolean;
  jevConfigured: boolean;
  useJev: boolean;
  classifierConnection?: ClassifierConnection;
  autoAnalyze: boolean;
  revision: number;
  verified: boolean;
  outputTokens: number;
  preset?: CompatiblePreset;
  baseUrl?: string;
  allowInsecure?: boolean;
  schemaSupport?: SchemaSupport;
  timeoutSeconds?: number;
  coldStartTimeoutSeconds?: number;
  apiKeyConfigured?: boolean;
  loopback?: boolean;
};
type Usage = {
  model: string;
  inputTokens: number;
  outputTokens: number;
  requests: number;
  unreported: number;
  baseUrl?: string;
} & (
  | { provider: Connection['provider']; preset?: CompatiblePreset }
  | { provider: 'jev'; preset?: ClassifierPreset }
);
const providers = { openai: 'OpenAI', anthropic: 'Anthropic', gemini: 'Gemini' };
type ProviderChoice = keyof typeof providers | CompatiblePreset;
const providerLogos = {
  openai: openaiLogo,
  anthropic: anthropicLogo,
  gemini: geminiLogo,
  qwen: qwenLogo,
  deepseek: deepseekLogo,
  openrouter: openRouterLogo,
  ollama: ollamaLogo,
  lmstudio: lmStudioLogo,
  custom: undefined,
} satisfies Record<ProviderChoice, string | undefined>;
const providerChoices = Object.keys(providerLogos) as ProviderChoice[];

function ProviderLogo({ provider }: { provider: ProviderChoice }) {
  const logo = providerLogos[provider];
  return (
    <span className={logo ? 'settings-icon provider-logo' : 'settings-icon'} aria-hidden="true">
      {logo ? <img src={logo} alt="" width={22} height={22} /> : <Icon name="code" size={19} />}
    </span>
  );
}

function providerLabel(id: ProviderChoice) {
  return id in providers
    ? providers[id as keyof typeof providers]
    : compatiblePresets[id as CompatiblePreset].label;
}
function providerChoice(connection: Connection): ProviderChoice {
  return connection.provider === 'openai_compatible'
    ? (connection.preset ?? 'custom')
    : connection.provider;
}
const geminiFlashId = 'gemini-3.8-flash';
type ModelCatalog = { models: string[]; source: 'live' | 'cached' | 'fallback' };
const diagnostics: Record<string, string> = {
  MODEL_PROVIDER_BUSY:
    'Nhà cung cấp đang quá tải hoặc tạm gián đoạn. Thử lại sau hoặc chọn model khác.',
  MODEL_UNAVAILABLE: 'Máy chủ nhà cung cấp gặp lỗi. Thử lại sau.',
  MODEL_NETWORK_ERROR:
    'Chronoscribble không truy cập được nhà cung cấp. Hãy kiểm tra Internet, DNS, proxy hoặc tường lửa.',
  MODEL_TIMEOUT: 'Kết nối đến nhà cung cấp đã hết thời gian chờ.',
  MODEL_KEY_REJECTED: 'Nhà cung cấp từ chối quyền truy cập. Kiểm tra API key và quyền của dự án.',
  MODEL_NOT_FOUND: 'Model không tồn tại hoặc dự án API của bạn chưa có quyền truy cập model này.',
  MODEL_RATE_LIMIT:
    'Đã chạm giới hạn tốc độ hoặc hạn mức. Kiểm tra quota trên trang quản lý của nhà cung cấp.',
  MODEL_REQUEST_REJECTED:
    'Nhà cung cấp từ chối yêu cầu. Kiểm tra mã model, API key và khả năng trả JSON theo schema.',
  MODEL_OUTPUT_INVALID:
    'Dịch vụ không trả dữ liệu có cấu trúc hợp lệ. Thử lại hoặc chọn model khác.',
  MODEL_LOCAL_OFFLINE: 'Máy chủ local chưa nhận kết nối. Hãy khởi động server và kiểm tra cổng.',
  MODEL_ENDPOINT_INVALID:
    'Base URL không hợp lệ hoặc không tìm thấy đường dẫn API. Kiểm tra giao thức, máy chủ và đường dẫn phiên bản.',
  MODEL_ENDPOINT_OR_MODEL_NOT_FOUND: 'Server trả về HTTP 404. Kiểm tra cả Base URL và mã model.',
  MODEL_INSECURE_CONFIRMATION_REQUIRED:
    'Hãy xác nhận kết nối HTTP ngoài máy này trước khi gửi yêu cầu.',
  MODEL_QUOTA: 'Tài khoản hoặc API key đã hết hạn mức hoặc số dư.',
  MODEL_OUTPUT_TRUNCATED: 'Phản hồi bị cắt trước khi hoàn tất. Kiểm tra giới hạn token và kết nối.',
  MODEL_KEY_REQUIRED: 'Hãy nhập API key cho kết nối này.',
};

export function ModelSettings({
  lang,
  focusAccess,
  sourceReturnPath,
}: {
  lang: string;
  focusAccess: boolean;
  sourceReturnPath?: string;
}) {
  const c = (vi: string, en: string) => (lang === 'vi' ? vi : en);
  const [saved, setSaved] = useState<Connection>();
  const [editing, setEditing] = useState(false);
  const [provider, setProvider] = useState<Connection['provider']>('openai');
  const [preset, setPreset] = useState<CompatiblePreset>('custom');
  const [baseUrl, setBaseUrl] = useState('');
  const [allowInsecure, setAllowInsecure] = useState(false);
  const [requestTimeout, setRequestTimeout] = useState(timeoutSeconds.standard);
  const [coldStartTimeout, setColdStartTimeout] = useState(timeoutSeconds.coldStart);
  const [catalog, setCatalog] = useState<ModelCatalog>();
  const [discovering, setDiscovering] = useState(false);
  const [discoveryRequested, setDiscoveryRequested] = useState(0);
  const [model, setModel] = useState('');
  const [outputTokens, setOutputTokens] = useState<number>(outputTokenLimits.default);
  const [usage, setUsage] = useState<Usage[]>();
  const [usageError, setUsageError] = useState(false);
  const [usageTick, setUsageTick] = useState(0);
  const [checkedModel, setCheckedModel] = useState(false);
  const modelInput = useRef<HTMLInputElement>(null);
  const editorHeading = useRef<HTMLHeadingElement>(null);
  const providerHeading = useRef<HTMLHeadingElement>(null);
  const permissionHeading = useRef<HTMLHeadingElement>(null);
  const modelHintId = useId();
  const [key, setKey] = useState('');
  const [jevKey, setJevKey] = useState('');
  const [useJev, setJev] = useState(false);
  const [classifier, setClassifier] = useState<ClassifierConnection>(defaultClassifier);
  const [autoImportDefault, setAutoImportDefault] = useState(true);
  const [busy, setBusy] = useState(false);
  const [importAutomation, setImportAutomation] = useState<{
    enabled: boolean;
    revision: number;
  }>();
  const [feedbackTarget, setFeedbackTarget] = useState<'editor' | 'connection' | 'permission'>(
    'connection',
  );
  const [status, setStatus] = useState('');
  const [error, setError] = useState('');
  const automationRevision = saved?.autoAnalyze ? saved.revision : undefined;
  useEffect(() => {
    if (automationRevision === undefined) return;
    const controller = new AbortController();
    api<{ enabled: boolean; revision: number }>(`${modelSettingsPath}/import-automation`, {
      signal: controller.signal,
    })
      .then((state) => {
        if (!controller.signal.aborted) setImportAutomation(state);
      })
      .catch((error: Error) => {
        if (!controller.signal.aborted) {
          setFeedbackTarget('permission');
          setError(error.message);
        }
      });
    return () => controller.abort();
  }, [automationRevision]);
  const hasSavedConnection = !!saved;
  useEffect(() => {
    if (focusAccess && hasSavedConnection) permissionHeading.current?.focus();
  }, [focusAccess, hasSavedConnection]);
  useEffect(() => {
    const controller = new AbortController();
    api<Connection>(modelSettingsPath, { signal: controller.signal })
      .then((state) => {
        setSaved(state);
        setProvider(state.provider);
        setPreset(state.preset ?? 'custom');
        setBaseUrl(state.baseUrl ?? '');
        setAllowInsecure(!!state.allowInsecure);
        setRequestTimeout(state.timeoutSeconds ?? timeoutSeconds.standard);
        setColdStartTimeout(state.coldStartTimeoutSeconds ?? timeoutSeconds.coldStart);
        setModel(state.model);
        setOutputTokens(state.outputTokens);
        setJev(state.useJev);
        setClassifier(state.classifierConnection ?? defaultClassifier);
      })
      .catch((e) => {
        if (!controller.signal.aborted) setError(e.message);
      });
    return () => controller.abort();
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    const refresh = () =>
      api<Usage[]>(`${modelSettingsPath}/usage`, { signal: controller.signal })
        .then((rows) => {
          setUsage(rows);
          setUsageError(false);
        })
        .catch(() => {
          if (!controller.signal.aborted) setUsageError(true);
        });
    void refresh();
    const timer = window.setInterval(() => {
      if (!document.hidden) void refresh();
    }, 10_000);
    return () => {
      window.clearInterval(timer);
      controller.abort();
    };
  }, [usageTick]);
  const number = new Intl.NumberFormat(lang);
  function displayError(e: unknown) {
    if (!(e instanceof Error)) return String(e);
    const localized = lang === 'vi' && e instanceof ApiError ? diagnostics[e.code] : undefined;
    const httpStatus = e.message.match(/\(HTTP \d+\)/)?.[0];
    return localized ? [localized, httpStatus].filter(Boolean).join(' ') : e.message;
  }
  const trimmedModel = model.trim();
  const compatible = provider === 'openai_compatible';
  const choice = compatible ? preset : provider;
  const profile = modelProfiles[choice];
  const endpoint = compatible ? compatibleEndpoint(baseUrl) : undefined;
  const sameSavedEndpoint =
    saved?.provider === provider && (!compatible || saved.baseUrl === endpoint?.baseUrl);
  const savedKey = sameSavedEndpoint && (compatible ? saved?.apiKeyConfigured : saved?.configured);
  const keyRequired = profile.keyRequired;
  const discoverEndpoint = endpoint?.baseUrl;
  const publicCatalog =
    preset === 'openrouter' && compatible && discoverEndpoint === profile.baseUrl;
  const discoveryKey = discoveryRequested ? key.trim() : '';
  const canDiscover =
    editing &&
    !!profile.modelsPath &&
    (!compatible || (!!endpoint && (!endpoint.insecure || allowInsecure)));
  const discoverAutomatically =
    publicCatalog ||
    savedKey ||
    (!keyRequired && (sameSavedEndpoint || discoverEndpoint === profile.baseUrl));
  useEffect(() => {
    setCatalog(undefined);
    setDiscovering(false);
    if (
      !canDiscover ||
      !(discoverAutomatically || (discoveryRequested && (!keyRequired || discoveryKey || savedKey)))
    )
      return;
    const controller = new AbortController();
    setDiscovering(true);
    api<ModelCatalog>(`${modelSettingsPath}/models`, {
      method: 'POST',
      signal: controller.signal,
      body: {
        ...(provider === 'openai_compatible'
          ? { preset, baseUrl: discoverEndpoint, allowInsecure }
          : { provider }),
        ...(discoveryRequested ? { refresh: true } : {}),
        ...(discoveryKey ? { apiKey: discoveryKey } : {}),
      },
    })
      .then((result) => {
        if (!controller.signal.aborted) setCatalog(result);
      })
      .catch(() => {
        if (!controller.signal.aborted)
          setCatalog({
            models: Object.keys(modelProfiles[choice].fallbackModels),
            source: 'fallback',
          });
      })
      .finally(() => {
        if (!controller.signal.aborted) setDiscovering(false);
      });
    return () => controller.abort();
  }, [
    canDiscover,
    discoverAutomatically,
    discoveryRequested,
    discoveryKey,
    keyRequired,
    savedKey,
    provider,
    preset,
    choice,
    discoverEndpoint,
    allowInsecure,
  ]);
  const modelId =
    provider === 'gemini' && trimmedModel.toLowerCase() === 'gemini 3.8 flash'
      ? geminiFlashId
      : trimmedModel;
  const invalidModel =
    !modelId || !(compatible ? compatibleModelIdPattern : modelIdPattern).test(modelId);
  const modelMetadata: Record<string, ModelMetadata> = profile.fallbackModels;
  const fallbackModels = Object.keys(modelMetadata);
  const suggestions = catalog?.models ?? fallbackModels;
  const savedClassifier = saved?.classifierConnection ?? defaultClassifier;
  const classifierUrl = classifierEndpoint(classifier);
  const sameClassifierEndpoint =
    classifier.preset === savedClassifier.preset &&
    classifierUrl === classifierEndpoint(savedClassifier);
  const savedClassifierKey = sameClassifierEndpoint && saved?.jevConfigured;
  const classifierInvalid = useJev && (!classifierUrl || !classifier.model.trim());
  function selectProvider(id: ProviderChoice, openEditor = true) {
    if (!saved) return;
    if (!editing || id !== choice || !openEditor) {
      const nextPreset = Object.hasOwn(compatiblePresets, id)
        ? (id as CompatiblePreset)
        : undefined;
      const next = nextPreset ? 'openai_compatible' : (id as keyof typeof providers);
      const same = id === providerChoice(saved);
      setProvider(next);
      setPreset(nextPreset ?? 'custom');
      setBaseUrl(
        same ? (saved.baseUrl ?? '') : nextPreset ? compatiblePresets[nextPreset].baseUrl : '',
      );
      setAllowInsecure(same && !!saved.allowInsecure);
      const initialModel =
        openEditor && id !== 'ollama' && id !== 'lmstudio' && id !== 'openrouter'
          ? (Object.keys(modelProfiles[id].fallbackModels)[0] ?? '')
          : '';
      setModel(same && saved.model ? saved.model : initialModel);
      setRequestTimeout(
        same ? (saved.timeoutSeconds ?? timeoutSeconds.standard) : timeoutSeconds.standard,
      );
      setColdStartTimeout(
        same
          ? (saved.coldStartTimeoutSeconds ?? timeoutSeconds.coldStart)
          : timeoutSeconds.coldStart,
      );
      setOutputTokens(saved.outputTokens);
      setJev(saved.useJev);
      setClassifier(saved.classifierConnection ?? defaultClassifier);
      setKey('');
      setJevKey('');
      setCheckedModel(false);
      setCatalog(undefined);
      setDiscoveryRequested(0);
      setStatus('');
      setError('');
    }
    setEditing(openEditor);
    requestAnimationFrame(() => (openEditor ? editorHeading : providerHeading).current?.focus());
  }
  const edited =
    !!saved &&
    (saved.provider !== provider ||
      saved.model !== modelId ||
      saved.outputTokens !== outputTokens ||
      saved.useJev !== useJev ||
      (compatible &&
        (saved.preset !== preset ||
          saved.baseUrl !== endpoint?.baseUrl ||
          !!saved.allowInsecure !== allowInsecure ||
          saved.timeoutSeconds !== requestTimeout ||
          saved.coldStartTimeoutSeconds !== coldStartTimeout)) ||
      !!key ||
      (useJev &&
        (!sameClassifierEndpoint || savedClassifier.model !== classifier.model || !!jevKey)));
  async function save(
    autoAnalyze: boolean,
    credentials: { apiKey?: string; jevKey?: string } = {},
    target: typeof feedbackTarget = 'editor',
  ) {
    setBusy(true);
    setFeedbackTarget(target);
    setStatus('');
    setError('');
    try {
      const state = await api<Connection>(modelSettingsPath, {
        method: 'PATCH',
        revision: saved?.revision,
        body: {
          provider,
          model: modelId,
          useJev,
          ...(useJev ? { classifierConnection: classifier } : {}),
          autoAnalyze,
          outputTokens,
          ...credentials,
          ...(compatible
            ? {
                preset,
                baseUrl: baseUrl.trim(),
                allowInsecure,
                timeoutSeconds: requestTimeout,
                coldStartTimeoutSeconds: coldStartTimeout,
              }
            : {}),
        },
      });
      setSaved(state);
      setClassifier(state.classifierConnection ?? defaultClassifier);
      setModel(state.model);
      setOutputTokens(state.outputTokens);
      setBaseUrl(state.baseUrl ?? '');
      setAllowInsecure(!!state.allowInsecure);
      setDiscoveryRequested(0);
      setCheckedModel(false);
      if (!state.autoAnalyze) setAutoImportDefault(true);
      setKey('');
      setJevKey('');
      setStatus(c('Đã lưu cài đặt.', 'Settings saved.'));
    } catch (e) {
      setError(displayError(e));
    } finally {
      setBusy(false);
    }
  }
  async function test() {
    if (!saved) return;
    const activateAnalysis = saved.provider === 'openai_compatible' && !saved.autoAnalyze;
    const automaticImports = activateAnalysis
      ? `?automaticImports=${autoImportDefault ? 'on' : 'off'}`
      : '';
    setBusy(true);
    setFeedbackTarget(activateAnalysis ? 'permission' : editing ? 'editor' : 'connection');
    setStatus(c('Đang kiểm tra bằng văn bản mẫu…', 'Testing using sample text…'));
    setError('');
    try {
      const { revision, schemaSupport, classifierError } = await api<{
        revision: number;
        schemaSupport?: SchemaSupport;
        classifierError?: string;
      }>(`${modelSettingsPath}/test${automaticImports}`, {
        method: 'POST',
        ...(activateAnalysis ? { revision: saved.revision } : {}),
      });
      setSaved((current) =>
        current?.revision === saved.revision
          ? {
              ...current,
              revision,
              verified: true,
              schemaSupport,
              autoAnalyze: current.autoAnalyze || activateAnalysis,
            }
          : current,
      );
      if (activateAnalysis) setImportAutomation({ enabled: autoImportDefault, revision });
      setStatus(
        classifierError
          ? c(
              `Model chính đã xác minh. Kiểm tra Jev thất bại (${classifierError}).`,
              `Primary model verified. The Jev test failed (${classifierError}).`,
            )
          : activateAnalysis
            ? c(
                'Đã kiểm tra kết nối và bật phân tích.',
                'Connection verified and analysis enabled.',
              )
            : c('Kết nối thành công với văn bản mẫu.', 'Connection passed using sample text.'),
      );
    } catch (e) {
      setStatus('');
      setError(displayError(e));
    } finally {
      setUsageTick((tick) => tick + 1);
      setBusy(false);
    }
  }
  async function setAutomaticImport(enabled: boolean) {
    setBusy(true);
    setFeedbackTarget('permission');
    setError('');
    setStatus('');
    try {
      const state = await api<{ enabled: boolean; revision: number }>(
        `${modelSettingsPath}/import-automation`,
        { method: 'PATCH', revision: automationRevision, body: { enabled } },
      );
      setImportAutomation(state);
    } catch (error) {
      setError(displayError(error));
    } finally {
      setBusy(false);
    }
  }
  const feedback = (
    <>
      {error && (
        <p role="alert" className="notice error">
          {error}
        </p>
      )}
      {status && (
        <p role="status" className="notice">
          {status}
        </p>
      )}
    </>
  );
  if (!saved)
    return (
      <div className="settings-surface settings-loading">
        {error ? feedback : <p role="status">{c('Đang tải kết nối…', 'Loading connection…')}</p>}
      </div>
    );

  const canEnableAnalysis =
    saved.provider === 'openai_compatible' && !saved.autoAnalyze && saved.configured;
  const showAnalysisNotice = canEnableAnalysis && (!saved.loopback || saved.useJev);
  const testButton = (
    <button
      className="secondary"
      type="button"
      disabled={busy || edited || !saved.configured}
      aria-describedby={showAnalysisNotice ? 'model-analysis-notice' : undefined}
      onClick={test}
    >
      <Icon name="activity" size={16} />
      {canEnableAnalysis
        ? c('Kiểm tra và bật phân tích', 'Test and enable analysis')
        : c('Kiểm tra kết nối', 'Test connection')}
    </button>
  );
  const savedChoice = providerChoice(saved);
  const connectedName = saved.configured
    ? providerLabel(savedChoice)
    : c('Chưa kết nối', 'Disconnected');
  const usageGroups = [
    {
      label: c('Token LLM', 'LLM token usage'),
      rows: usage?.filter((row) => row.provider !== 'jev'),
    },
    {
      label: c('Token Jev', 'Jev token usage'),
      rows: usage?.filter((row) => row.provider === 'jev'),
    },
  ];

  return (
    <div className="settings-model-layout">
      <div className="settings-model-main">
        <section className="settings-surface">
          <div className="settings-card-heading">
            <span className="settings-icon">
              <Icon name="plug" size={21} />
            </span>
            <div>
              <h2 ref={providerHeading} tabIndex={-1}>
                {c('Kết nối model', 'Model connection')}
              </h2>
              <p>
                {c(
                  'Chọn một nhà cung cấp để thiết lập kết nối.',
                  'Choose a provider to set up a connection.',
                )}
              </p>
            </div>
          </div>
          {([false, true] as const).map((isCompatible) => (
            <div className="provider-group" key={String(isCompatible)}>
              <h3>
                {isCompatible
                  ? c('Tương thích OpenAI', 'OpenAI-compatible')
                  : c('Kết nối trực tiếp', 'Native providers')}
              </h3>
              <div className="provider-grid">
                {providerChoices
                  .filter((id) => Object.hasOwn(compatiblePresets, id) === isCompatible)
                  .map((id) => (
                    <button
                      key={id}
                      type="button"
                      className="provider-tile"
                      aria-pressed={
                        editing ? choice === id : saved.configured && savedChoice === id
                      }
                      disabled={busy}
                      onClick={() => selectProvider(id)}
                    >
                      <ProviderLogo provider={id} />
                      <span>{providerLabel(id)}</span>
                      <Icon name="arrow-up-right" size={14} className="provider-arrow" />
                    </button>
                  ))}
              </div>
            </div>
          ))}
        </section>
        {editing && (
          <section
            className="settings-surface connection-editor"
            aria-labelledby="connection-editor-title"
          >
            <div className="settings-card-heading">
              <ProviderLogo provider={choice} />
              <div>
                <h2 id="connection-editor-title" ref={editorHeading} tabIndex={-1}>
                  {providerLabel(choice)}
                </h2>
                <p>{c('Thông tin kết nối', 'Connection details')}</p>
              </div>
              <button
                type="button"
                className="text-button"
                disabled={busy}
                onClick={() => selectProvider(savedChoice, false)}
              >
                {c('Đóng', 'Close')}
              </button>
            </div>
            <form
              onSubmit={(event) => {
                event.preventDefault();
                if (
                  busy ||
                  !edited ||
                  classifierInvalid ||
                  (compatible && (!endpoint || (endpoint.insecure && !allowInsecure)))
                )
                  return;
                if (invalidModel) {
                  setCheckedModel(true);
                  setError('');
                  setStatus('');
                  modelInput.current?.focus();
                  return;
                }
                void save(false, {
                  ...(key.trim() ? { apiKey: key.trim() } : {}),
                  ...(useJev && jevKey.trim() ? { jevKey: jevKey.trim() } : {}),
                });
              }}
              onInvalidCapture={(event) => {
                const details = (event.target as HTMLElement).closest('details');
                if (details) details.open = true;
              }}
            >
              <fieldset disabled={busy} className="connection-fields">
                {compatible && (
                  <label className="settings-field">
                    Base URL
                    <input
                      value={baseUrl}
                      maxLength={2048}
                      required
                      inputMode="url"
                      aria-invalid={!!baseUrl && !endpoint}
                      onChange={(event) => {
                        setBaseUrl(event.target.value);
                        setAllowInsecure(false);
                        setDiscoveryRequested(0);
                      }}
                      placeholder="https://example.com/v1"
                    />
                    {preset === 'qwen' && (
                      <small>
                        {c(
                          'Mặc định Singapore. Dùng endpoint đúng vùng hoặc workspace của API key.',
                          'Defaults to Singapore. Use the region or workspace endpoint for your key.',
                        )}
                      </small>
                    )}
                  </label>
                )}
                {compatible && endpoint?.insecure && (
                  <label className="checkbox-line connection-http">
                    <input
                      type="checkbox"
                      checked={allowInsecure}
                      onChange={(event) => setAllowInsecure(event.target.checked)}
                    />
                    {c(
                      'Tôi xác nhận dùng HTTP ngoài máy này. Khóa và dữ liệu có thể truyền không mã hóa.',
                      'I confirm using HTTP outside this device. Keys and data may travel unencrypted.',
                    )}
                  </label>
                )}
                <div className="connection-pair">
                  <div>
                    <ModelIdInput
                      key={choice}
                      lang={lang}
                      value={model}
                      onChange={setModel}
                      suggestions={suggestions}
                      metadata={modelMetadata}
                      inputRef={modelInput}
                      hintId={modelHintId}
                      invalid={checkedModel && invalidModel}
                      maxLength={compatible ? compatibleModelIdLimit : nativeModelIdLimit}
                    />
                    <small
                      id={modelHintId}
                      className={checkedModel && invalidModel ? 'error-text' : 'model-hint'}
                      aria-live="polite"
                    >
                      {checkedModel && invalidModel
                        ? compatible
                          ? c(
                              'Nhập mã model không chứa khoảng trắng hoặc ký tự điều khiển.',
                              'Enter a model ID without spaces or control characters.',
                            )
                          : c(
                              'Mã model chỉ gồm chữ cái A–Z, số và các dấu - _ . :',
                              'Use only letters A–Z, digits and the characters - _ . : in the model ID.',
                            )
                        : c(
                            'Tìm model trong danh sách hoặc nhập mã model của bạn.',
                            'Search the list or enter your own model ID.',
                          )}
                    </small>
                  </div>
                  <label className="settings-field">
                    {c('API key của model', 'Model API key')}
                    {!keyRequired && c(' (tùy chọn)', ' (optional)')}
                    <input
                      type="password"
                      autoComplete="off"
                      value={key}
                      pattern={String.raw`.*\S.*`}
                      maxLength={1024}
                      required={keyRequired && !savedKey}
                      placeholder={savedKey ? c('Đã lưu key', 'Key saved') : ''}
                      onChange={(event) => {
                        setKey(event.target.value);
                        setDiscoveryRequested(0);
                      }}
                    />
                  </label>
                </div>
                {profile.modelsPath && (
                  <div className="model-discovery">
                    <small className="model-hint" role="status">
                      {!discovering &&
                        (catalog?.source === 'cached'
                          ? c(
                              'Đang dùng danh sách đã tải gần nhất.',
                              'Showing the last downloaded list.',
                            )
                          : catalog?.source !== 'live'
                            ? suggestions.length
                              ? c('Đang dùng danh sách có sẵn.', 'Showing bundled suggestions.')
                              : catalog &&
                                c(
                                  'Không tải được danh sách model.',
                                  'Could not load model suggestions.',
                                )
                            : !suggestions.length
                              ? c('Máy chủ chưa có model nào.', 'The server returned no models.')
                              : null)}
                    </small>
                    <button
                      className="secondary"
                      type="button"
                      disabled={
                        discovering ||
                        !canDiscover ||
                        (keyRequired && !publicCatalog && !savedKey && !key.trim())
                      }
                      onClick={() => setDiscoveryRequested((attempt) => attempt + 1)}
                    >
                      {discovering
                        ? c('Đang tải…', 'Loading…')
                        : c('Tải gợi ý model', 'Load model suggestions')}
                    </button>
                  </div>
                )}
                <label className="settings-row">
                  <span>
                    {c('Dùng TypeSafe/Jev để phân loại', 'Use TypeSafe/Jev for classification')}
                  </span>
                  <input
                    className="settings-switch"
                    type="checkbox"
                    role="switch"
                    checked={useJev}
                    onChange={(event) => setJev(event.target.checked)}
                  />
                </label>
                {useJev && (
                  <div className="classifier-fields">
                    <div className="connection-pair">
                      <label className="settings-field">
                        {c('Nhà cung cấp classifier', 'Classifier provider')}
                        <select
                          value={classifier.preset}
                          onChange={(event) => {
                            const preset = event.target.value as ClassifierPreset;
                            const model = classifierPresets[preset].models[0] ?? '';
                            setClassifier(
                              preset === 'custom'
                                ? { preset, model, baseUrl: '' }
                                : preset === 'cloudflare'
                                  ? { preset, model, accountId: '' }
                                  : { preset, model },
                            );
                            setJevKey('');
                          }}
                        >
                          {Object.entries(classifierPresets).map(([id, item]) => (
                            <option value={id} key={id}>
                              {id === 'custom' ? c('Tùy chỉnh', 'Custom') : item.label}
                            </option>
                          ))}
                        </select>
                      </label>
                      <label className="settings-field">
                        {c('Model classifier', 'Classifier model')}
                        {classifier.preset === 'custom' ? (
                          <input
                            required
                            maxLength={compatibleModelIdLimit}
                            value={classifier.model}
                            onChange={(event) =>
                              setClassifier({ ...classifier, model: event.target.value.trim() })
                            }
                          />
                        ) : (
                          <select
                            value={classifier.model}
                            onChange={(event) =>
                              setClassifier({ ...classifier, model: event.target.value })
                            }
                          >
                            {classifierPresets[classifier.preset].models.map((id) => (
                              <option key={id} value={id}>
                                {id}
                              </option>
                            ))}
                          </select>
                        )}
                      </label>
                    </div>
                    {classifier.preset === 'cloudflare' && (
                      <label className="settings-field">
                        Cloudflare Account ID
                        <input
                          required
                          maxLength={32}
                          value={classifier.accountId}
                          pattern="[A-Fa-f0-9]{32}"
                          onChange={(event) => {
                            setClassifier({ ...classifier, accountId: event.target.value.trim() });
                            setJevKey('');
                          }}
                        />
                      </label>
                    )}
                    {classifier.preset === 'custom' && (
                      <div className="connection-pair">
                        <label className="settings-field">
                          {c('Base URL của classifier', 'Classifier base URL')}
                          <input
                            required
                            inputMode="url"
                            maxLength={2048}
                            value={classifier.baseUrl}
                            placeholder="https://example.com"
                            onChange={(event) => {
                              setClassifier({ ...classifier, baseUrl: event.target.value.trim() });
                              setJevKey('');
                            }}
                          />
                        </label>
                        <label className="settings-field">
                          {c('Đường dẫn API classifier', 'Classifier API path')}
                          <input
                            value={classifier.path ?? ''}
                            placeholder={systemOnePath}
                            maxLength={256}
                            onChange={(event) => {
                              setClassifier({
                                ...classifier,
                                path: event.target.value.trim() || undefined,
                              });
                              setJevKey('');
                            }}
                          />
                        </label>
                        {!classifierUrl && classifier.baseUrl && (
                          <small className="error-text">
                            {c(
                              'Dùng HTTPS hoặc HTTP trên máy này và đường dẫn API hợp lệ.',
                              'Use HTTPS or local HTTP and a valid API path.',
                            )}
                          </small>
                        )}
                      </div>
                    )}
                    <label className="settings-field">
                      {classifier.preset === 'typesafe'
                        ? c('API key TypeSafe', 'TypeSafe API key')
                        : c('API key classifier', 'Classifier API key')}
                      <input
                        type="password"
                        autoComplete="off"
                        value={jevKey}
                        pattern={String.raw`.*\S.*`}
                        maxLength={1024}
                        required={!savedClassifierKey}
                        placeholder={savedClassifierKey ? c('Đã lưu key', 'Key saved') : ''}
                        onChange={(event) => setJevKey(event.target.value)}
                      />
                    </label>
                  </div>
                )}
                <details className="settings-disclosure">
                  <summary>
                    {c('Thông số nâng cao', 'Advanced settings')}
                    <Icon name="chevron-down" size={16} />
                  </summary>
                  <label className="settings-row">
                    <span>
                      {c('Token đầu ra tối đa mỗi yêu cầu', 'Maximum output tokens per request')}
                    </span>
                    <input
                      type="number"
                      min={outputTokenLimits.minimum}
                      max={outputTokenLimits.maximum}
                      required
                      value={Number.isNaN(outputTokens) ? '' : outputTokens}
                      onChange={(event) => setOutputTokens(event.target.valueAsNumber)}
                    />
                  </label>
                  {compatible && (
                    <label className="settings-row">
                      <span>
                        {c('Thời gian chờ mỗi yêu cầu (giây)', 'Request timeout (seconds)')}
                      </span>
                      <input
                        type="number"
                        min={timeoutSeconds.minimum}
                        max={timeoutSeconds.maximum}
                        required
                        value={Number.isNaN(requestTimeout) ? '' : requestTimeout}
                        onChange={(event) => setRequestTimeout(event.target.valueAsNumber)}
                      />
                    </label>
                  )}
                  {compatible && endpoint?.loopback && (
                    <label className="settings-row">
                      <span>
                        {c(
                          'Thời gian chờ lần đầu nạp model (giây)',
                          'First local model call timeout (seconds)',
                        )}
                      </span>
                      <input
                        type="number"
                        min={timeoutSeconds.minimum}
                        max={timeoutSeconds.maximum}
                        required
                        value={Number.isNaN(coldStartTimeout) ? '' : coldStartTimeout}
                        onChange={(event) => setColdStartTimeout(event.target.valueAsNumber)}
                      />
                    </label>
                  )}
                </details>
              </fieldset>
              <div className="settings-actions">
                <button
                  className="primary"
                  disabled={
                    busy ||
                    !edited ||
                    classifierInvalid ||
                    (compatible && (!endpoint || (endpoint.insecure && !allowInsecure)))
                  }
                >
                  {c('Lưu kết nối', 'Save connection')}
                </button>
                {!canEnableAnalysis && testButton}
              </div>
            </form>
          </section>
        )}
        {editing && feedbackTarget === 'editor' && feedback}
      </div>
      <div className="settings-model-side">
        <section className="settings-surface connection-summary">
          <div className="settings-card-heading">
            <span className="settings-icon">
              <Icon name="activity" size={19} />
            </span>
            <h2>{c('Trạng thái kết nối', 'Connection status')}</h2>
          </div>
          <div className="connection-current">
            {saved.configured ? (
              <ProviderLogo provider={savedChoice} />
            ) : (
              <span className="settings-icon settings-icon-peach">
                <Icon name="plug" size={23} />
              </span>
            )}
            <div>
              <strong>{connectedName}</strong>
              <p>
                {saved.configured
                  ? saved.model
                  : c(
                      'Đọc và quản lý sổ ở chế độ cục bộ.',
                      'Read and manage notebooks in local mode.',
                    )}
              </p>
            </div>
          </div>
          {saved.configured && (
            <div className="connection-facts">
              <span>
                {saved.verified ? c('Đã xác minh', 'Verified') : c('Chưa xác minh', 'Unverified')}
              </span>
              {saved.provider === 'openai_compatible' && (
                <span>
                  JSON Schema ·{' '}
                  {saved.schemaSupport === 'supported'
                    ? c('Hỗ trợ', 'Supported')
                    : saved.schemaSupport === 'unsupported'
                      ? c(
                          'Không hỗ trợ. Sẽ dùng prompt JSON và kiểm tra schema.',
                          'Unsupported. JSON prompting and schema validation will be used.',
                        )
                      : c('Không rõ', 'Unknown')}
                </span>
              )}
            </div>
          )}
          {saved.configured && !editing && !canEnableAnalysis && (
            <div className="settings-actions">{testButton}</div>
          )}
          {(saved.provider === 'openai_compatible' ? saved.apiKeyConfigured : saved.configured) && (
            <button
              className="text-button connection-disconnect"
              type="button"
              disabled={busy || edited}
              onClick={() => void save(false, { apiKey: '' }, 'connection')}
            >
              {saved.provider === 'openai_compatible'
                ? c('Xóa API key đã lưu', 'Clear saved API key')
                : c('Ngắt kết nối', 'Disconnect')}
            </button>
          )}
          {feedbackTarget === 'connection' && feedback}
        </section>
        <section className="settings-surface connection-permission">
          <div className="settings-card-heading">
            <span className="settings-icon settings-icon-blue">
              <Icon name="shield-check" size={19} />
            </span>
            <div>
              <h2 ref={permissionHeading} tabIndex={-1}>
                {c('Phân tích tài liệu', 'Document analysis')}
              </h2>
              <p>
                {saved.autoAnalyze
                  ? c('Đã bật phân tích tài liệu.', 'Document analysis is enabled.')
                  : saved.provider !== 'openai_compatible'
                    ? c(
                        'Phân tích tài liệu cần kết nối OpenAI-compatible.',
                        'Document analysis requires an OpenAI-compatible connection.',
                      )
                    : c(
                        'Lưu kết nối rồi kiểm tra để bật phân tích.',
                        'Save the connection, then test it to enable analysis.',
                      )}
              </p>
            </div>
          </div>
          {(canEnableAnalysis || automationRevision !== undefined) && (
            <div>
              <label className="checkbox-line">
                <input
                  type="checkbox"
                  checked={
                    canEnableAnalysis
                      ? autoImportDefault
                      : importAutomation?.revision === automationRevision &&
                        importAutomation?.enabled === true
                  }
                  disabled={
                    busy ||
                    edited ||
                    (!canEnableAnalysis && importAutomation?.revision !== automationRevision)
                  }
                  aria-describedby={showAnalysisNotice ? 'model-analysis-notice' : undefined}
                  onChange={(event) => {
                    if (canEnableAnalysis) setAutoImportDefault(event.target.checked);
                    else void setAutomaticImport(event.target.checked);
                  }}
                />
                {c('Tự động phân tích tài liệu mới', 'Automatically analyze new documents')}
              </label>
              {showAnalysisNotice && (
                <p id="model-analysis-notice" className="connection-permission-notice">
                  {!saved.loopback &&
                    c(
                      `LLM (${saved.baseUrl}) nhận văn bản.`,
                      `The LLM (${saved.baseUrl}) receives document text.`,
                    )}
                  {saved.useJev &&
                    c(
                      ` Jev (${classifierEndpoint(savedClassifier)}) có thể nhận tiêu đề, đoạn trích và tên chủ đề.`,
                      ` Jev (${classifierEndpoint(savedClassifier)}) may receive titles, excerpts and topic names.`,
                    )}{' '}
                  {c('Nhà cung cấp có thể tính phí.', 'Provider charges may apply.')}
                </p>
              )}
            </div>
          )}
          <div className="settings-actions">
            {canEnableAnalysis && testButton}
            {saved.autoAnalyze && (
              <button
                className="secondary"
                disabled={busy || edited}
                onClick={() => void save(false, {}, 'permission')}
              >
                {c('Tắt phân tích', 'Disable analysis')}
              </button>
            )}
            {sourceReturnPath && (
              <a className="secondary" href={`#${sourceReturnPath}`}>
                {c('Quay lại tài liệu', 'Return to document')}
              </a>
            )}
          </div>
          {feedbackTarget === 'permission' && feedback}
        </section>
        {usageError && (
          <p role="status" className="error-text">
            {c('Chưa tải được số liệu sử dụng.', 'Usage could not be loaded.')}
          </p>
        )}
        {usageGroups.map(({ label, rows }) => {
          const total = rows?.reduce((sum, row) => sum + row.inputTokens + row.outputTokens, 0);
          const unavailable =
            !!rows?.length && rows.every((row) => row.unreported === row.requests);
          return (
            <details key={label} className="settings-surface settings-disclosure connection-usage">
              <summary>
                <span className="settings-icon settings-icon-mint">
                  <Icon name="globe" size={19} />
                </span>
                <span>
                  {label}
                  {total !== undefined &&
                    ` · ${unavailable ? c('không có số liệu', 'usage unavailable') : number.format(total)}`}
                </span>
                <Icon name="chevron-down" size={16} />
              </summary>
              {rows?.length === 0 && (
                <p>{c('Chưa có lần gọi nào được ghi nhận.', 'No calls have been recorded yet.')}</p>
              )}
              {!!rows?.length && (
                <dl>
                  {rows.map((row) => (
                    <div key={JSON.stringify([row.provider, row.preset, row.baseUrl, row.model])}>
                      <dt>
                        {row.provider === 'jev'
                          ? classifierPresets[row.preset ?? 'custom'].label
                          : providerLabel(
                              row.provider === 'openai_compatible'
                                ? (row.preset ?? 'custom')
                                : row.provider,
                            )}{' '}
                        · {row.model}
                      </dt>
                      <dd>
                        {row.unreported === row.requests
                          ? c('Không có số liệu', 'Usage unavailable')
                          : `${number.format(row.inputTokens)} ${c('đầu vào', 'input')} · ${number.format(row.outputTokens)} ${c('đầu ra', 'output')}`}{' '}
                        · {number.format(row.requests)} {c('phản hồi', 'responses')}
                      </dd>
                      {row.unreported > 0 && (
                        <dd>
                          {number.format(row.unreported)}{' '}
                          {c('phản hồi thiếu số token', 'responses omitted token counts')}
                        </dd>
                      )}
                    </div>
                  ))}
                </dl>
              )}
            </details>
          );
        })}
      </div>
    </div>
  );
}
