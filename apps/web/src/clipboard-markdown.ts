export function clipboardMarkdown(plain: string, html: string) {
  if (!html || /^ {0,3}(?:#{1,6} +\S|`{3,}|~{3,}|\| *:?-{3,})/m.test(plain)) return plain;

  const template = document.createElement('template');
  template.innerHTML = html;
  if (!template.content.querySelector('h1,h2,h3,h4,h5,h6,ul,ol,pre,table,strong,b,em,i'))
    return plain;

  function render(node: Node, depth = 0): string {
    if (node.nodeType === Node.TEXT_NODE) return node.textContent ?? '';
    if (!(node instanceof HTMLElement)) return '';
    const tag = node.tagName;
    if (['SCRIPT', 'STYLE', 'NOSCRIPT', 'TEMPLATE'].includes(tag)) return '';
    if (tag === 'BR') return '\n';
    if (tag === 'PRE') {
      const value = node.textContent?.trimEnd() ?? '';
      const marker = '~'.repeat(
        Math.max(3, ...Array.from(value.matchAll(/~+/g), (match) => match[0].length + 1)),
      );
      return `\n\n${marker}\n${value}\n${marker}\n\n`;
    }
    if (tag === 'TABLE') {
      const rows = Array.from(node.querySelectorAll('tr'), (row) =>
        Array.from(row.querySelectorAll(':scope > th, :scope > td'), (cell) =>
          (cell.textContent ?? '')
            .trim()
            .replace(/\s*\n\s*/g, ' ')
            .replace(/\|/g, '\\|'),
        ),
      );
      const [head] = rows;
      if (!head?.length || rows.some((row) => row.length !== head.length))
        return node.textContent ?? '';
      rows.splice(
        1,
        0,
        head.map(() => '---'),
      );
      return `\n\n${rows.map((row) => `| ${row.join(' | ')} |`).join('\n')}\n\n`;
    }
    if (tag === 'UL' || tag === 'OL') {
      const items = Array.from(node.children).filter((item) => item.tagName === 'LI');
      const lines = items.map((item, index) => {
        const children = Array.from(item.childNodes);
        const lists = children.filter(
          (child) =>
            child instanceof HTMLElement && (child.tagName === 'UL' || child.tagName === 'OL'),
        );
        const label = children
          .filter((child) => !lists.includes(child))
          .map((child) => render(child, depth))
          .join('')
          .trim();
        const prefix = `${' '.repeat(depth * 4)}${tag === 'UL' ? '-' : `${index + 1}.`} `;
        return `${prefix}${label}${lists.map((list) => render(list, depth + 1)).join('')}`;
      });
      return depth ? `\n${lines.join('\n')}` : `\n\n${lines.join('\n')}\n\n`;
    }
    const value = Array.from(node.childNodes, (child) => render(child, depth)).join('');
    if (/^H[1-6]$/.test(tag)) return `\n\n${'#'.repeat(Number(tag[1]))} ${value.trim()}\n\n`;
    if (tag === 'STRONG' || tag === 'B') return value.replace(/\S(?:[\s\S]*\S)?/, '**$&**');
    if (tag === 'EM' || tag === 'I') return value.replace(/\S(?:[\s\S]*\S)?/, '*$&*');
    if (tag === 'CODE') return value.includes('`') ? value : '`' + value + '`';
    return ['P', 'DIV', 'SECTION', 'ARTICLE', 'BLOCKQUOTE'].includes(tag)
      ? `\n\n${value.trim()}\n\n`
      : value;
  }

  return (
    Array.from(template.content.childNodes, (node) => render(node))
      .join('')
      .trim() || plain
  );
}
