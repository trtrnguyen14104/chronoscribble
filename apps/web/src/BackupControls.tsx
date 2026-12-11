import { useState } from 'react';
import { Icon } from './Icon';
import { api, type Job } from './api';

export function BackupControls({ lang }: { lang: string }) {
  const c = (vi: string, en: string) => (lang === 'vi' ? vi : en);
  const [busy, setBusy] = useState(false),
    [error, setError] = useState(''),
    [download, setDownload] = useState(''),
    [validation, setValidation] = useState<any>(),
    [consent, setConsent] = useState(false);
  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    setError('');
    try {
      await fn();
    } catch (error) {
      setError((error as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <section className="settings-surface settings-backup">
      <div className="settings-card-heading">
        <span className="settings-icon settings-icon-peach">
          <Icon name="data" size={20} />
        </span>
        <div>
          <h2>{c('Sao lưu và phục hồi', 'Backup and restore')}</h2>
          <p>
            {c(
              'Lưu bản sao workspace hoặc phục hồi từ tệp ZIP.',
              'Save a copy of this workspace or restore it from a ZIP file.',
            )}
          </p>
        </div>
      </div>
      <div className="settings-backup-row">
        <div>
          <h3>{c('Sao lưu workspace', 'Back up workspace')}</h3>
          <p>
            {c(
              'Bản sao chứa ID, văn bản, bản gốc và sơ đồ. Giới hạn 256 MiB. Tệp ZIP chưa mã hóa.',
              'Includes IDs, text, originals and diagrams. Limit of 256 MiB. The ZIP is unencrypted.',
            )}
          </p>
          <p>
            {c(
              'Sau khi phục hồi, hãy kết nối lại model và nhập lại các tệp đang tải dở.',
              'After restoring, reconnect the model and reimport any unfinished uploads.',
            )}
          </p>
        </div>
        <div className="settings-actions">
          <button
            className="secondary"
            disabled={busy}
            onClick={() =>
              void run(async () => {
                const job = await api<Job>('/backups', {
                  method: 'POST',
                  body: { includeRawSources: true },
                });
                const result = await api<any>(`/jobs/${job.id}/result`);
                setDownload(`/api/v1/artifacts/${result.artifact.id}/content`);
              })
            }
          >
            <Icon name="data" size={16} />
            {c('Tạo sao lưu đầy đủ', 'Create full backup')}
          </button>
          {download && (
            <a className="primary" href={download} download>
              <Icon name="download" size={16} />
              {c('Tải bản sao lưu', 'Download backup')}
            </a>
          )}
        </div>
      </div>
      <div className="settings-backup-row">
        <div>
          <h3>{c('Phục hồi từ bản sao', 'Restore from backup')}</h3>
          <p>
            {c(
              'Kiểm tra nội dung bản sao trước khi phục hồi.',
              'Validate the backup before restoring it.',
            )}
          </p>
        </div>
        <label className="settings-file secondary">
          <Icon name="upload" size={16} />
          {c('Chọn tệp ZIP', 'Choose ZIP file')}
          <input
            type="file"
            accept=".zip"
            aria-label={c('Chọn bản sao lưu để kiểm tra', 'Choose backup to validate')}
            disabled={busy}
            onChange={(event) => {
              const file = event.target.files?.[0];
              if (!file) return;
              event.target.value = '';
              setValidation(undefined);
              setConsent(false);
              void run(async () => {
                const artifact = await api<{ id: string }>('/restores/upload', {
                  method: 'POST',
                  binary: true,
                  body: file,
                });
                const job = await api<Job>('/restores/validate', {
                  method: 'POST',
                  body: { uploadArtifactId: artifact.id },
                });
                setValidation({
                  ...(await api<any>(`/jobs/${job.id}/result`)),
                  validationJobId: job.id,
                });
              });
            }}
          />
        </label>
      </div>
      {validation && (
        <div className="notice">
          <h3>{c('Kết quả kiểm tra phục hồi', 'Restore validation summary')}</h3>
          <p>
            {validation.notebookCount} {c('sổ', 'notebooks')} · {validation.sourceCount}{' '}
            {c('tài liệu', 'sources')}
          </p>
          <p>
            {c(
              'Phục hồi thay thế workspace đang mở. Bản hiện tại được giữ ở thư mục rollback bên cạnh; file đó có thể chứa dữ liệu riêng tư.',
              'Restoring replaces the open workspace. The current one is retained in a sibling rollback folder, which may contain private data.',
            )}
          </p>
          <label className="checkbox-line">
            <input
              type="checkbox"
              checked={consent}
              disabled={busy}
              onChange={(event) => setConsent(event.target.checked)}
            />
            {c(
              'Tôi xác nhận thay thế workspace bằng bản đã kiểm tra',
              'I confirm replacing the workspace with this validated backup',
            )}
          </label>
          <button
            className="primary"
            disabled={busy || !consent}
            onClick={() =>
              void run(async () => {
                await api('/restores/apply', {
                  method: 'POST',
                  body: {
                    validationJobId: validation.validationJobId,
                    confirmationToken: validation.confirmationToken,
                    manifestHash: validation.manifestHash,
                  },
                });
                for (let index = sessionStorage.length - 1; index >= 0; index--) {
                  const key = sessionStorage.key(index);
                  if (key?.startsWith('chronoscribble-return:')) sessionStorage.removeItem(key);
                }
                location.hash = '/notebooks';
                location.reload();
              })
            }
          >
            {c('Xác nhận phục hồi', 'Confirm restore')}
          </button>
        </div>
      )}
      {busy && <p role="status">{c('Đang xử lý…', 'Working…')}</p>}
      {error && (
        <p className="notice error" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}
