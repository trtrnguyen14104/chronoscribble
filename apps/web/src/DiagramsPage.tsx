import { useEffect, useState } from 'react';
import { all, api, type Concept, type Source, type Topic, type Job } from './api';
import { EvidenceView } from './ConceptKnowledge';
import { Modal } from './Modal';
import { CoverArt } from './Library';
import { Icon } from './Icon';
import { conceptName } from './i18n';

export function DiagramsPage({
  npath,
  root,
  lang,
  diagramId,
  sources,
  topics,
  concepts,
}: {
  npath: string;
  root: string;
  lang: string;
  diagramId?: string;
  sources: Source[];
  topics: Topic[];
  concepts: Concept[];
}) {
  const c = (vi: string, en: string) => (lang === 'vi' ? vi : en);
  const [dialog, setDialog] = useState<'create' | 'export'>();
  const [items, setItems] = useState<any[]>([]),
    [diagram, setDiagram] = useState<any>(),
    [versions, setVersions] = useState<any[]>([]),
    [version, setVersion] = useState<any>(),
    [scene, setScene] = useState<any>(),
    [image, setImage] = useState(''),
    [preview, setPreview] = useState<any>(),
    [previewJob, setPreviewJob] = useState(''),
    [selected, setSelected] = useState(''),
    [error, setError] = useState(''),
    [busy, setBusy] = useState(false),
    [loading, setLoading] = useState(true),
    [name, setName] = useState(''),
    [scopeKind, setScopeKind] = useState('sources'),
    [ids, setIds] = useState<string[]>([]),
    [topicId, setTopicId] = useState(''),
    [descendants, setDescendants] = useState(false),
    [template, setTemplate] = useState('concept_map'),
    [displayLang, setDisplayLang] = useState(lang),
    [tick, setTick] = useState(0);
  const path = `${npath}/diagrams`;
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
  const showVersion = async (value: any, signal?: AbortSignal) => {
    setVersion(value);
    setScene(structuredClone(value.scene));
    setSelected(value.scene.nodes[0]?.id ?? '');
    setImage('');
    const job = await api<Job>(`${path}/${diagramId}/exports`, {
      method: 'POST',
      signal,
      body: { diagramVersionId: value.id, format: 'svg', scale: 1, background: 'white' },
    });
    const result = await api<any>(`/jobs/${job.id}/result`, { signal });
    setImage(`/api/v1/artifacts/${result.artifact.id}/content`);
  };
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError('');
    (async () => {
      if (diagramId) {
        const metadata = await api<any>(`${path}/${diagramId}`, { signal: controller.signal });
        setDiagram(metadata);
        const versions = await all<any>(`${path}/${diagramId}/versions`, controller.signal);
        setVersions(versions);
        const current =
          versions.find((version) => version.id === metadata.currentVersionId) ?? versions[0];
        if (current) await showVersion(current, controller.signal);
      } else setItems(await all(path, controller.signal));
    })()
      .catch((error) => {
        if (!controller.signal.aborted) setError(error.message);
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [path, diagramId, tick]);
  const title = (concept: Concept) => conceptName(concept, lang);
  const node = scene?.nodes.find((item: any) => item.id === selected),
    edge = scene?.edges.find((item: any) => item.id === selected);
  const editable = version?.id === diagram?.currentVersionId;
  const changeNode = (key: string, value: unknown) =>
    setScene({
      ...scene,
      nodes: scene.nodes.map((item: any) =>
        item.id === selected ? { ...item, [key]: value } : item,
      ),
    });
  return (
    <>
      <div className="page-heading">
        <div>
          <h1>{diagram?.name ?? c('Sơ đồ', 'Diagrams')}</h1>
          {!diagramId && (
            <p>
              {c(
                'Tạo sơ đồ từ đồ thị và lưu từng phiên bản riêng.',
                'Create a view of your graph and save each revision separately.',
              )}
            </p>
          )}
        </div>
        {diagramId ? (
          <button className="primary" disabled={!version} onClick={() => setDialog('export')}>
            <Icon name="download" size={18} />
            {c('Xuất', 'Export')}
          </button>
        ) : (
          <button className="ink-button" onClick={() => setDialog('create')}>
            <Icon name="add" size={18} />
            {c('Tạo sơ đồ', 'Create diagram')}
          </button>
        )}
      </div>
      {error && !dialog && (
        <p className="notice error" role="alert">
          {error}
        </p>
      )}
      {loading && <p role="status">{c('Đang tải…', 'Loading…')}</p>}
      {!diagramId && (
        <>
          {dialog === 'create' && (
            <Modal
              wide
              title={c('Tạo sơ đồ', 'Create diagram')}
              onClose={() => {
                if (!busy) setDialog(undefined);
              }}
            >
              <form
                className="diagram-form split-form"
                onSubmit={(event) => {
                  event.preventDefault();
                  void run(async () => {
                    let scope: any;
                    if (scopeKind === 'topic')
                      scope = { kind: 'topic', topicId, includeDescendants: descendants };
                    else if (scopeKind === 'selection') {
                      const relations = await all<any>(npath + '/relations');
                      scope = {
                        kind: 'selection',
                        conceptIds: ids,
                        relationIds: relations
                          .filter(
                            (relation) =>
                              ids.includes(relation.fromConceptId) &&
                              ids.includes(relation.toConceptId),
                          )
                          .map((relation) => relation.id),
                      };
                    } else
                      scope =
                        ids.length === 1
                          ? { kind: 'source', sourceId: ids[0] }
                          : { kind: 'sources', sourceIds: ids };
                    const notebook = await api<{ graphRevision: number }>(npath);
                    const result = await api<any>(path, {
                      method: 'POST',
                      body: {
                        name: name.trim(),
                        scope,
                        template,
                        displayLang,
                        inputGraphRevision: notebook.graphRevision,
                      },
                    });
                    location.hash = `${root}/diagrams/${result.diagram.id}`;
                  });
                }}
              >
                <label>
                  {c('Tên sơ đồ', 'Diagram name')}
                  <input
                    required
                    maxLength={200}
                    value={name}
                    onChange={(event) => setName(event.target.value)}
                  />
                </label>
                <label>
                  {c('Phạm vi', 'Scope')}
                  <select
                    value={scopeKind}
                    onChange={(event) => {
                      setScopeKind(event.target.value);
                      setIds([]);
                    }}
                  >
                    <option value="sources">
                      {c('Một hoặc nhiều tài liệu', 'One or more sources')}
                    </option>
                    <option value="topic">{c('Chủ đề', 'Topic')}</option>
                    <option value="selection">
                      {c(
                        'Chọn khái niệm và quan hệ giữa chúng',
                        'Select concepts and their relations',
                      )}
                    </option>
                  </select>
                </label>
                {scopeKind === 'topic' ? (
                  <>
                    <label>
                      {c('Chủ đề nguồn', 'Source topic')}
                      <select
                        required
                        value={topicId}
                        onChange={(event) => setTopicId(event.target.value)}
                      >
                        <option value="">{c('Chọn chủ đề', 'Choose topic')}</option>
                        {topics.map((topic) => (
                          <option key={topic.id} value={topic.id}>
                            {topic.name}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label className="checkbox-line">
                      <input
                        type="checkbox"
                        checked={descendants}
                        onChange={(event) => setDescendants(event.target.checked)}
                      />
                      {c('Bao gồm chủ đề con', 'Include descendant topics')}
                    </label>
                  </>
                ) : (
                  <fieldset>
                    <legend>{c('Chọn đầu vào', 'Choose inputs')}</legend>
                    {(scopeKind === 'selection' ? concepts : sources).map((item) => (
                      <label className="checkbox-line" key={item.id}>
                        <input
                          type="checkbox"
                          checked={ids.includes(item.id)}
                          onChange={(event) =>
                            setIds(
                              event.target.checked
                                ? [...ids, item.id]
                                : ids.filter((id) => id !== item.id),
                            )
                          }
                        />
                        {'title' in item ? item.title : title(item)}
                      </label>
                    ))}
                  </fieldset>
                )}
                <label>
                  {c('Kiểu trình bày', 'Template')}
                  <select value={template} onChange={(event) => setTemplate(event.target.value)}>
                    <option value="concept_map">{c('Bản đồ khái niệm', 'Concept map')}</option>
                    <option value="process">
                      {c('Luồng có quan hệ nguồn', 'Source-supported flow')}
                    </option>
                    <option value="comparison">
                      {c('Đối chiếu giải thích trong nguồn', 'Compare source explanations')}
                    </option>
                  </select>
                </label>
                <p>
                  {c(
                    'Mẫu luồng giữ chiều quan hệ, không suy diễn thứ tự thời gian. Mẫu đối chiếu chỉ đặt giải thích sẵn có cạnh nhau; không tự thêm thuộc tính. Nguồn chưa phân tích sẽ chặn tạo thay vì bị bỏ qua.',
                    'Flow preserves relation direction without inferring chronology. Comparison places existing explanations side by side without inventing attributes. Unanalyzed sources block creation rather than being omitted.',
                  )}
                </p>
                <label>
                  {c('Ngôn ngữ hiển thị', 'Display language')}
                  <select
                    value={displayLang}
                    onChange={(event) => setDisplayLang(event.target.value)}
                  >
                    <option value="vi">Tiếng Việt</option>
                    <option value="en">English</option>
                  </select>
                </label>
                <button
                  className="primary"
                  disabled={
                    busy || !name.trim() || (scopeKind === 'topic' ? !topicId : !ids.length)
                  }
                >
                  {c('Tạo sơ đồ', 'Create diagram')}
                </button>
                {error && (
                  <p role="alert" className="notice error">
                    {error}
                  </p>
                )}
              </form>
            </Modal>
          )}
          <div className="book-grid">
            {items.map((item, i) => (
              <a
                className="book-card diagram-card"
                key={item.id}
                href={`#${root}/diagrams/${item.id}`}
              >
                <div
                  className="book-cover"
                  style={{ background: ['#d5f6fa', '#ffebb9', '#f4dffa'][i % 3] }}
                >
                  <CoverArt index={i % 3} />
                </div>
                <div className="book-info">
                  <div>
                    <h2>{item.name}</h2>
                    <p>{item.status}</p>
                  </div>
                  <Icon name="arrow-up-right" size={19} />
                </div>
              </a>
            ))}
            {!loading && !items.length && (
              <p>
                {c(
                  'Chưa có sơ đồ. Tạo khi bạn cần một góc nhìn trực quan.',
                  'No diagrams yet. Create one when you need a visual view.',
                )}
              </p>
            )}
          </div>
        </>
      )}
      {diagram && (
        <>
          <a href={`#${root}/diagrams`} className="text-button">
            <Icon name="arrow-left" size={16} />
            {c('Danh sách sơ đồ', 'All diagrams')}
          </a>
          <h2>
            {diagram.name} · {diagram.status}
          </h2>
          {diagram.status === 'redacted' && (
            <p className="notice" role="status">
              {c(
                'Một phiên bản sơ đồ đã bị xóa cùng tài liệu nguồn.',
                'A diagram version was removed when its source was deleted.',
              )}
            </p>
          )}
        </>
      )}
      {diagram && version && scene && (
        <>
          <div className="diagram-toolbar">
            <button
              className="secondary"
              disabled={busy}
              onClick={() => {
                const url = URL.createObjectURL(
                  new Blob([JSON.stringify(version, null, 2)], { type: 'application/json' }),
                );
                const link = document.createElement('a');
                link.href = url;
                link.download = `${diagram.name}-v${version.version}.json`;
                link.click();
                setTimeout(() => URL.revokeObjectURL(url), 0);
              }}
            >
              {c('Xuất scene JSON', 'Export scene JSON')}
            </button>
            <label>
              {c('Phiên bản đã lưu', 'Saved version')}
              <select
                disabled={busy}
                value={version.id}
                onChange={(event) =>
                  void run(() =>
                    showVersion(versions.find((version) => version.id === event.target.value)),
                  )
                }
              >
                {versions.map((version) => (
                  <option key={version.id} value={version.id}>
                    v{version.version}
                  </option>
                ))}
              </select>
            </label>
            {dialog === 'export' && (
              <Modal
                wide
                title={c('Xuất sơ đồ', 'Export diagram')}
                onClose={() => {
                  if (!busy) setDialog(undefined);
                }}
              >
                <p>
                  {diagram.name} · v{version.version}
                </p>
                {image && <img className="diagram-preview" src={image} alt={diagram.name} />}
                {error && (
                  <p role="alert" className="notice error">
                    {error}
                  </p>
                )}
                <div className="dialog-actions">
                  {(['svg', 'png'] as const).map((format) => (
                    <button
                      className="secondary"
                      key={format}
                      disabled={busy}
                      onClick={() =>
                        void run(async () => {
                          const job = await api<Job>(`${path}/${diagramId}/exports`, {
                            method: 'POST',
                            body: {
                              diagramVersionId: version.id,
                              format,
                              scale: format === 'png' ? 2 : 1,
                              background: 'white',
                            },
                          });
                          const result = await api<any>(`/jobs/${job.id}/result`);
                          const link = document.createElement('a');
                          link.href = `/api/v1/artifacts/${result.artifact.id}/content`;
                          link.download = `${diagram.name}.${format}`;
                          link.click();
                          setDialog(undefined);
                        })
                      }
                    >
                      {c('Xuất', 'Export')} {format.toUpperCase()}
                    </button>
                  ))}
                </div>
              </Modal>
            )}
            <button
              className="secondary"
              disabled={busy || !editable}
              onClick={() =>
                void run(async () => {
                  const notebook = await api<{ graphRevision: number }>(npath);
                  const job = await api<Job>(`${path}/${diagramId}/update-preview`, {
                    method: 'POST',
                    revision: diagram.revision,
                    body: { inputGraphRevision: notebook.graphRevision, preservePinned: true },
                  });
                  setPreview((await api<any>(`/jobs/${job.id}/result`)).version);
                  setPreviewJob(job.id);
                })
              }
            >
              {c('Xem trước cập nhật tri thức', 'Preview knowledge update')}
            </button>
          </div>
          {preview && (
            <section className="notice">
              <h3>{c('So sánh trước khi cập nhật', 'Compare before updating')}</h3>
              <p>
                {version.scene.nodes.length} → {preview.scene.nodes.length}{' '}
                {c('khái niệm', 'concepts')}; {version.scene.edges.length} →{' '}
                {preview.scene.edges.length} {c('quan hệ', 'relations')}
              </p>
              <ul>
                {preview.scene.nodes.map((node: any) => (
                  <li key={node.id}>
                    {node.label} — {node.summary}
                  </li>
                ))}
              </ul>
              <p>
                {c(
                  'Pin được giữ. Nhãn chỉnh tay sẽ được thay bằng tri thức mới trong phiên bản mới.',
                  'Pins are preserved. Hand-edited labels will be replaced by current knowledge in the new version.',
                )}
              </p>
              <button
                className="primary"
                disabled={busy}
                onClick={() =>
                  void run(async () => {
                    await api(`${path}/${diagramId}/promote`, {
                      method: 'POST',
                      revision: diagram.revision,
                      body: { jobId: previewJob },
                    });
                    setPreview(undefined);
                    setTick(tick + 1);
                  })
                }
              >
                {c('Xác nhận cập nhật sơ đồ', 'Confirm diagram update')}
              </button>
              <button className="text-button" onClick={() => setPreview(undefined)}>
                {c('Bỏ preview', 'Discard preview')}
              </button>
            </section>
          )}
          <div className="diagram-layout">
            <div className="panel diagram-canvas">
              {image && (
                <img
                  src={image}
                  alt={c(
                    'Sơ đồ của phiên bản đã lưu; dùng dàn ý để mở khái niệm và bằng chứng',
                    'Diagram of the saved version; use the outline to open concepts and evidence',
                  )}
                />
              )}
              <p>
                {c(
                  'Hình hiển thị phiên bản đã lưu. Lưu thay đổi để dựng lại hình.',
                  'The image shows the saved version. Save edits to render the image again.',
                )}
              </p>
            </div>
            <section className="panel extraction-card split-form">
              <h3>{c('Dàn ý và chỉnh trình bày', 'Outline and presentation')}</h3>
              <label>
                {c('Chọn phần tử', 'Select element')}
                <select value={selected} onChange={(event) => setSelected(event.target.value)}>
                  {scene.nodes.map((node: any) => (
                    <option key={node.id} value={node.id}>
                      {node.label}
                    </option>
                  ))}
                  {scene.edges.map((edge: any) => (
                    <option key={edge.id} value={edge.id}>
                      → {edge.label}
                    </option>
                  ))}
                </select>
              </label>
              {node && (
                <>
                  <a href={`#${root}/c/${node.conceptId}`} className="text-button">
                    {c('Mở khái niệm canonical', 'Open canonical concept')}
                    <Icon name="arrow-up-right" size={14} />
                  </a>
                  <label>
                    {c('Nhãn trình bày', 'Display label')}
                    <input
                      value={node.label}
                      maxLength={1000}
                      disabled={!editable || busy}
                      onChange={(event) => changeNode('label', event.target.value)}
                    />
                  </label>
                  {(['x', 'y', 'width', 'height'] as const).map((key) => (
                    <label key={key}>
                      {key}
                      <input
                        type="number"
                        value={node[key]}
                        disabled={!editable || busy}
                        onChange={(event) => changeNode(key, Number(event.target.value))}
                      />
                    </label>
                  ))}
                  <label className="checkbox-line">
                    <input
                      type="checkbox"
                      checked={node.pinned}
                      disabled={!editable || busy}
                      onChange={(event) => changeNode('pinned', event.target.checked)}
                    />
                    {c('Ghim vị trí', 'Pin position')}
                  </label>
                </>
              )}
              {(node ?? edge)?.evidenceIds.map((evidenceId: string) => (
                <EvidenceView
                  key={evidenceId}
                  evidenceId={evidenceId}
                  npath={npath}
                  root={root}
                  lang={lang}
                  onChanged={() => {}}
                  readOnly
                />
              ))}
              <button
                className="secondary"
                disabled={busy || !editable}
                onClick={() =>
                  void run(async () =>
                    setScene(
                      await api(`${path}/${diagramId}/layout`, {
                        method: 'POST',
                        body: { scene },
                      }),
                    ),
                  )
                }
              >
                {c('Tự bố trí, giữ pin', 'Auto-layout, keep pins')}
              </button>
              <button
                className="primary"
                disabled={busy || !editable}
                onClick={() =>
                  void run(async () => {
                    await api(`${path}/${diagramId}/versions`, {
                      method: 'POST',
                      revision: diagram.revision,
                      body: {
                        scene,
                        inputGraphRevision: version.inputGraphRevision,
                        sourceRevisionIds: version.sourceRevisionIds,
                      },
                    });
                    setTick(tick + 1);
                  })
                }
              >
                {c('Lưu phiên bản mới', 'Save new version')}
              </button>
            </section>
          </div>
        </>
      )}
    </>
  );
}
