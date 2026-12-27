import type { GraphEdge } from '../../../packages/contracts/knowledge-graph.ts';
import type { Concept } from './api';

// Compose accents in display labels only. Source text and citation offsets stay intact.
export function conceptName({ names }: Concept, lang: string) {
  return (names[lang === 'vi' ? 'vi' : 'en'] ?? names.vi ?? names.en ?? '').normalize('NFC');
}

const copy = {
  review: ['Duyệt tri thức', 'Knowledge review'],
  explained: ['Đã có giải thích được duyệt', 'Accepted source explanation'],
  tree: ['Đồ thị tri thức', 'Knowledge graph'],
  home: ['Tổng quan', 'Overview'],
  documents: ['Tài liệu', 'Documents'],
  topics: ['Chủ đề', 'Topics'],
  concepts: ['Khái niệm', 'Concepts'],
  diagrams: ['Sơ đồ', 'Diagrams'],
  study: ['Sơ đồ học tập', 'Study map'],
  settings: ['Cài đặt', 'Settings'],
  notebooks: ['Sổ kiến thức', 'Notebooks'],
  newNotebook: ['Tạo sổ mới', 'New notebook'],
  local: ['Lưu trên máy của bạn', 'Stored on your device'],
  search: ['Tìm trong sổ kiến thức…', 'Search this notebook…'],
  add: ['Thêm tài liệu', 'Add documents'],
  welcome: ['Một nơi cho mọi điều bạn học.', 'A little space for big ideas.'],
  subtitle: [
    'Gom tài liệu, kết nối ý tưởng và giữ lại điều quan trọng.',
    'Gather your documents, connect ideas, keep what matters.',
  ],
  create: ['Tạo mới', 'Create'],
  cancel: ['Hủy', 'Cancel'],
  close: ['Đóng', 'Close'],
  save: ['Lưu thay đổi', 'Save changes'],
  saving: ['Đang lưu…', 'Saving…'],
  name: ['Tên', 'Name'],
  recent: ['Tài liệu gần đây', 'Recent documents'],
  all: ['Xem tất cả', 'View all'],
  activity: ['Hoạt động gần đây', 'Recent activity'],
  noActivity: ['Hoạt động của bạn sẽ xuất hiện ở đây.', 'Your activity will appear here.'],
  start: ['Bắt đầu từ một tài liệu', 'Start with a document'],
  emptyDocs: [
    'Thả một tài liệu vào đây. Kiến thức của bạn bắt đầu từ những điều đã đọc.',
    'Drop a document here. Your knowledge starts with what you read.',
  ],
  browse: ['Chọn tệp', 'Browse files'],
  paste: ['Dán văn bản', 'Paste text'],
  files: ['Tải tệp', 'Upload files'],
  supported: [
    'PDF có văn bản, Markdown, TXT · tối đa 50 MiB/tệp',
    'Text PDFs, Markdown, TXT · up to 50 MiB/file',
  ],
  text: ['Nội dung', 'Content'],
  title: ['Tiêu đề tài liệu', 'Document title'],
  import: ['Nhập tài liệu', 'Import document'],
  importing: ['Đang nhập…', 'Importing…'],
  ready: ['Sẵn sàng', 'Ready'],
  needs_ocr: ['Cần OCR', 'Needs OCR'],
  failed: ['Thất bại', 'Failed'],
  processing: ['Đang xử lý', 'Processing'],
  newTopic: ['Tạo chủ đề', 'New topic'],
  noTopics: ['Một chút ngăn nắp cho ý tưởng', 'Make room for your ideas'],
  topicDescription: [
    'Nhóm tài liệu theo chủ đề. Một tài liệu có thể thuộc nhiều chủ đề.',
    'Group related documents. A document can belong to multiple topics.',
  ],
  parent: ['Chủ đề cha', 'Parent topic'],
  none: ['Không có', 'None'],
  edit: ['Chỉnh sửa', 'Edit'],
  delete: ['Xóa', 'Delete'],
  deleteNotebook: ['Xóa sổ', 'Delete notebook'],
  deleteSource: ['Xóa tài liệu', 'Delete document'],
  deleteNotebookImpact: [
    'Toàn bộ tài liệu, ghi chú và sơ đồ trong sổ này sẽ bị xóa khỏi workspace.',
    'All documents, notes, and diagrams in this notebook will be removed from the workspace.',
  ],
  deleteSourceImpact: [
    'Tài liệu, trích dẫn, nội dung phân tích phụ thuộc và các phiên bản sơ đồ liên quan sẽ bị xóa khỏi workspace.',
    'This document, its citations, dependent analysis, and related diagram versions will be removed from the workspace.',
  ],
  deletePermanent: [
    'Thao tác này là vĩnh viễn. Các bản sao lưu đã tạo vẫn có thể chứa dữ liệu này.',
    'Deletion is permanent. Existing backups may still contain this data.',
  ],
  deleteBusy: [
    'Hãy đợi tác vụ liên quan hoàn tất hoặc hủy tác vụ trước khi xóa.',
    'Wait for related work to finish or cancel it before deleting.',
  ],
  deleteStale: [
    'Mục này đã thay đổi. Đóng hộp thoại rồi mở lại để xác nhận.',
    'This item changed. Close and reopen this dialog to confirm the latest version.',
  ],
  deleted: ['Đã xóa', 'Deleted'],
  removeTopic: [
    'Xóa chủ đề này? Tài liệu và khái niệm vẫn được giữ lại.',
    'Delete this topic? Documents and concepts will be kept.',
  ],
  noConcepts: ['Giữ lại một ý tưởng', 'Keep an idea close'],
  conceptDescription: [
    'Chọn một thuật ngữ trong tài liệu hoặc tạo khái niệm để thêm ghi chú của bạn.',
    'Select a term in a document, or create a concept to add your notes.',
  ],
  newConcept: ['Tạo khái niệm', 'New concept'],
  note: ['Ghi chú của bạn', 'Your notes'],
  noteHint: ['Viết theo cách bạn hiểu…', 'Put it in your own words…'],
  mentioned: ['Chưa có giải thích từ nguồn', 'No source explanation yet'],
  back: ['Quay lại', 'Back'],
  original: ['Tải bản gốc', 'Download original'],
  reading: ['Đang đọc', 'Reading'],
  explore: ['Tìm hiểu khái niệm', 'Explore concept'],
  sources: ['Nguồn liên quan', 'Related sources'],
  loading: ['Đang tải…', 'Loading…'],
  retry: ['Thử lại', 'Try again'],
  noResults: ['Không tìm thấy kết quả', 'No results found'],
  searchResults: ['Kết quả tìm kiếm', 'Search results'],
  preferences: ['Ngôn ngữ', 'Language'],
  uiLanguage: ['Ngôn ngữ giao diện', 'Interface language'],
  outputLanguage: ['Ngôn ngữ kết quả AI', 'AI output language'],
  auto: ['Theo nguồn', 'Match source'],
  privacy: ['Riêng tư, theo cách tự nhiên.', 'Private, by nature.'],
  privacyHint: [
    'Tài liệu và ghi chú được lưu trên máy. Khi bạn bật tự phân tích, văn bản được gửi tới dịch vụ đã chọn. API key được Windows bảo vệ. Cơ sở dữ liệu tài liệu chưa mã hóa.',
    'Documents and notes are stored on this device. When you enable automatic analysis, text is sent to the selected service. Windows protects API keys. The document database is unencrypted.',
  ],
  libraryTitle: ['Không gian cho sự tò mò.', 'A home for your curiosity.'],
  libraryHint: [
    'Mỗi sổ là một không gian kiến thức riêng. Tạo sổ đầu tiên để bắt đầu.',
    'Each notebook is its own knowledge space. Create your first notebook to begin.',
  ],
  notebookName: ['Ví dụ: Mạng máy tính', 'For example: Computer networks'],
  saved: ['Đã lưu', 'Saved'],
  open: ['Mở sổ', 'Open notebook'],
  status: ['Trạng thái', 'Status'],
  selected: ['Đã chọn', 'Selected'],
  draft: ['Chưa lưu', 'Unsaved'],
  session: ['Mở lại phiên local', 'Open a local session'],
  sessionHint: [
    'Mở file launch.html trong thư mục dữ liệu trong vòng 2 phút sau khi chạy ứng dụng. Nếu token hết hạn, khởi động lại ứng dụng để có liên kết mới.',
    'Open launch.html in your data folder within two minutes of starting the app. If the token expired, restart the app to create a new link.',
  ],
  menu: ['Mở điều hướng', 'Open navigation'],
  details: ['Chi tiết', 'Details'],
  organize: ['Sắp xếp theo cách bạn nghĩ', 'Organize your way'],
  conceptSaved: [
    'Khái niệm và ghi chú được lưu trên máy.',
    'Concepts and notes saved on your device.',
  ],
  ocrHint: [
    'PDF này chưa có văn bản trích xuất được. Bạn có thể tải bản gốc; OCR chưa có trong P1.',
    'This PDF has no extractable text. You can download the original; OCR is not available in P1.',
  ],
  returnSource: ['Quay lại tài liệu', 'Return to document'],
  rename: ['Đổi tên sổ', 'Rename notebook'],
  unsaved: [
    'Bạn có thay đổi chưa lưu. Rời màn hình này?',
    'You have unsaved changes. Leave this screen?',
  ],
  fileError: ['Tệp chưa được nhập', 'File was not imported'],
  documentsHint: [
    'Đọc, sắp xếp và khám phá từ tài liệu của bạn.',
    'Read, organize and explore your own material.',
  ],
  updated: ['Cập nhật', 'Updated'],
  deleteConfirm: ['Xác nhận xóa', 'Confirm deletion'],
  extracted: ['Đã nhập tài liệu', 'Document imported'],
  modelChecked: ['Đã kiểm tra model', 'Model checked'],
  jobFailed: ['Tác vụ thất bại', 'Job failed'],
  noSelection: [
    'Chọn văn bản trong một đoạn để lưu thuật ngữ cùng nguồn.',
    'Select text within one block to keep a term with its source.',
  ],
  selectedFiles: ['Hàng đợi nhập tệp', 'File import queue'],
  queued: ['Đang chờ', 'Queued'],
  canceled: ['Đã hủy', 'Canceled'],
  importAnother: ['Thêm tài liệu khác', 'Add another document'],
  noSources: ['Chưa có tài liệu trong chủ đề này.', 'This topic has no documents yet.'],
  unclassified: ['Tất cả chủ đề', 'All topics'],
  count: ['tài liệu', 'documents'],
  addToTopic: ['Thêm vào chủ đề', 'Add to topic'],
  activeNotebook: ['Sổ đang mở', 'Current notebook'],
} satisfies Record<string, readonly [string, string]>;
export type CopyKey = keyof typeof copy;
export const translate = (lang: 'vi' | 'en') => (key: CopyKey) => copy[key][lang === 'vi' ? 0 : 1];
export function statusLabel(lang: string, status: string) {
  const labels: Record<string, [string, string]> = {
    queued: ['Đang chờ', 'Queued'],
    running: ['Đang phân tích', 'Running'],
    cancel_requested: ['Đang yêu cầu dừng', 'Cancellation requested'],
    succeeded: ['Hoàn tất', 'Completed'],
    failed: ['Thất bại', 'Failed'],
    canceled: ['Đã hủy', 'Canceled'],
    pending: ['Chờ duyệt', 'Pending'],
    accepted: ['Đã chấp nhận', 'Accepted'],
    rejected: ['Đã từ chối', 'Rejected'],
    stated: ['Nguồn nêu rõ', 'Stated'],
    inferred: ['Suy luận', 'Inferred'],
    user: ['Bạn viết', 'User authored'],
    extracted: ['Trích xuất', 'Extracted'],
    extracting: ['Đang đọc nguồn', 'Reading sources'],
    complete: ['Hoàn tất', 'Complete'],
    partial: ['Chưa bao phủ đầy đủ', 'Partial coverage'],
  };
  return labels[status]?.[lang === 'vi' ? 0 : 1] ?? status;
}

export function edgeName(edge: GraphEdge, lang: string) {
  if (edge.kind === 'suggestion') return lang === 'vi' ? 'Gợi ý liên quan' : 'Suggested connection';
  if (edge.kind === 'aggregate')
    return lang === 'vi'
      ? `${edge.count} liên kết giữa cụm`
      : `${edge.count} connections between groups`;
  if (edge.kind === 'hierarchy') return lang === 'vi' ? 'Cấu trúc chủ đề' : 'Topic hierarchy';
  const state =
    edge.tone === 'accepted'
      ? lang === 'vi'
        ? 'Đã duyệt'
        : 'Reviewed'
      : edge.tone === 'pending'
        ? lang === 'vi'
          ? 'Chờ duyệt'
          : 'Pending review'
        : lang === 'vi'
          ? 'Suy luận'
          : 'Inferred';
  return `${edge.label} · ${state}`;
}
