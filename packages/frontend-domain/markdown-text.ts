import type { Element, Root } from 'hast';
import remarkParse from 'remark-parse';
import remarkRehype from 'remark-rehype';
import { unified } from 'unified';

const parser = unified().use(remarkParse).use(remarkRehype).freeze();

export function markdownTree(markdown: string) {
  return parser.runSync(parser.parse(markdown));
}

export function markdownText(root: Root | Element) {
  const parts: string[] = [];
  function visit(parent: Root | Element) {
    for (const node of parent.children) {
      if (node.type === 'text') {
        parts.push(node.value);
      } else if (node.type === 'element' && node.tagName !== 'img') {
        visit(node);
      }
    }
  }
  visit(root);
  return parts.join('');
}
