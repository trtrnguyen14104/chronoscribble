import { useState } from 'react';
import { api, type Preferences } from './api';
import { BackupControls } from './BackupControls';
import { translate } from './i18n';
import { ModelSettings } from './ModelSettings';
import { Icon } from './Icon';
import './settings.css';

export function SettingsPage({
  section,
  returnTo,
  prefs,
  setPrefs,
  onSaved,
}: {
  section: string | null;
  returnTo: string | null;
  prefs: Preferences;
  setPrefs: (prefs: Preferences) => void;
  onSaved: (lang: Preferences['uiLang']) => void;
}) {
  const c = (vi: string, en: string) => (prefs.uiLang === 'vi' ? vi : en);
  const t = translate(prefs.uiLang);
  const selected = section === 'preferences' || section === 'data' ? section : 'models';
  const sourceReturnPath =
    section === 'access' && returnTo && /^\/n\/[\da-f-]{36}\/s\/[\da-f-]{36}$/i.test(returnTo)
      ? returnTo
      : undefined;
  const destinations = [
    { id: 'models', label: c('Model AI', 'AI models') },
    { id: 'preferences', label: c('Tùy chọn', 'Preferences') },
    { id: 'data', label: c('Dữ liệu', 'Workspace data') },
  ] as const;
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  async function updatePrefs(body: Partial<Preferences>) {
    setBusy(true);
    setError('');
    try {
      const updated = await api<Preferences>('/settings/preferences', {
        method: 'PATCH',
        revision: prefs.revision,
        body,
      });
      setPrefs(updated);
      onSaved(updated.uiLang);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="settings-page">
      <header className="settings-hero">
        <div>
          <h1>{t('settings')}</h1>
          <p>
            {c(
              'Quản lý kết nối AI, ngôn ngữ và dữ liệu trên máy này.',
              'Manage AI connections, language and data on this device.',
            )}
          </p>
        </div>
        <div className="settings-illustration" aria-hidden="true">
          <span>
            <Icon name="book-open" />
          </span>
          <span>
            <Icon name="preferences" />
          </span>
          <span>
            <Icon name="code" />
          </span>
        </div>
      </header>
      <nav className="settings-nav" aria-label={c('Các mục cài đặt', 'Settings sections')}>
        {destinations.map(({ id, label }) => (
          <a
            key={id}
            href={id === 'models' ? '#/settings' : `#/settings?section=${id}`}
            aria-current={selected === id ? 'page' : undefined}
          >
            <Icon name={id} size={17} />
            {label}
          </a>
        ))}
      </nav>
      {selected === 'models' && (
        <ModelSettings
          lang={prefs.uiLang}
          focusAccess={section === 'access'}
          sourceReturnPath={sourceReturnPath}
        />
      )}
      {selected === 'preferences' && (
        <div className="settings-preferences">
          <section className="settings-surface">
            <div className="settings-card-heading">
              <span className="settings-icon">
                <Icon name="languages" size={20} />
              </span>
              <h2>{c('Ngôn ngữ', 'Language')}</h2>
            </div>
            <label className="settings-row">
              <span>{t('uiLanguage')}</span>
              <select
                value={prefs.uiLang}
                disabled={busy}
                onChange={(event) =>
                  void updatePrefs({ uiLang: event.target.value as Preferences['uiLang'] })
                }
              >
                <option value="vi">Tiếng Việt</option>
                <option value="en">English</option>
              </select>
            </label>
            <label className="settings-row">
              <span>{t('outputLanguage')}</span>
              <select
                value={prefs.outputLang}
                disabled={busy}
                onChange={(event) =>
                  void updatePrefs({ outputLang: event.target.value as Preferences['outputLang'] })
                }
              >
                <option value="auto">{t('auto')}</option>
                <option value="vi">Tiếng Việt</option>
                <option value="en">English</option>
              </select>
            </label>
          </section>
          <section className="settings-surface">
            <div className="settings-card-heading">
              <span className="settings-icon settings-icon-mint">
                <Icon name="graph" size={20} />
              </span>
              <h2>{c('Đồ thị tri thức', 'Knowledge graph')}</h2>
            </div>
            <label className="settings-row">
              <span>
                {c('Cho phép quan hệ suy luận có nhãn', 'Allow labeled inferred relationships')}
              </span>
              <input
                className="settings-switch"
                type="checkbox"
                role="switch"
                checked={prefs.allowInferred}
                disabled={busy}
                onChange={(event) => void updatePrefs({ allowInferred: event.target.checked })}
              />
            </label>
          </section>
          {error && (
            <p className="notice error" role="alert">
              {error}
            </p>
          )}
        </div>
      )}
      {selected === 'data' && <BackupControls lang={prefs.uiLang} />}
    </div>
  );
}
