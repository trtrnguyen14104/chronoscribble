import { markdownText, markdownTree } from './markdown-text.ts';

export interface OutlineSection {
  title: string;
  start: number;
  end: number;
  children: OutlineSection[];
}

export function documentOutline(text: string, kind: string) {
  const sections: OutlineSection[] = [];
  const parents: { level: number; section: OutlineSection }[] = [];
  const add = (level: number, title: string, start: number, end: number) => {
    while (parents.at(-1) && parents.at(-1)!.level >= level) parents.pop();
    const section: OutlineSection = { title, start, end, children: [] };
    (parents.at(-1)?.section.children ?? sections).push(section);
    parents.push({ level, section });
  };

  const tree = markdownTree(text);
  if (kind === 'markdown' || kind === 'pdf') {
    let previous = 0;
    let offset = 0;
    for (const node of tree.children) {
      if (node.type !== 'element' || !/^h[1-6]$/.test(node.tagName)) continue;
      const start = node.position?.start.offset;
      const end = node.position?.end.offset;
      const title = markdownText(node).trim();
      if (start === undefined || end === undefined || !title) continue;
      const sourceStart = offset + Array.from(text.slice(previous, start)).length;
      offset = sourceStart + Array.from(text.slice(start, end)).length;
      previous = end;
      add(Number(node.tagName[1]), title, sourceStart, offset);
    }
    if (kind === 'markdown' || sections.length) return sections;
  }

  // shortcut: infer numbering only when the document has no recognized heading markers.
  const code = tree.children.filter((node) => node.type === 'element' && node.tagName === 'pre');
  let codeIndex = 0;
  let offset = 0;
  let path: number[] = [];
  for (const [index, line] of text.split('\n').entries()) {
    const lineNumber = index + 1;
    const length = Array.from(line).length;
    while ((code[codeIndex]?.position?.end.line ?? Infinity) < lineNumber) codeIndex++;
    const insideCode = lineNumber >= (code[codeIndex]?.position?.start.line ?? Infinity);
    const heading = !insideCode && /^ {0,3}(\d{1,2}(?:\.\d{1,2}){0,5})(\.?)\s+\p{L}/u.exec(line);
    const title = line.trim();
    if (heading && title.length <= 180 && !/[?!]$/.test(title)) {
      const number = heading[1].split('.').map(Number);
      const level = number.length;
      const previous = path[level - 1] ?? 0;
      const matchesParent = number.slice(0, -1).every((part, i) => path[i] === part);
      if (
        (level > 1 || heading[2] === '.') &&
        matchesParent &&
        number[level - 1] === previous + 1
      ) {
        const start = offset + line.indexOf(title);
        add(level, title, start, start + Array.from(title).length);
        path = number;
      }
    }
    offset += length + 1;
  }
  return sections;
}
