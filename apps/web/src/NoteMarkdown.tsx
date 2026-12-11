import Markdown from 'react-markdown';

export function NoteMarkdown({ value, preview = false }: { value: string; preview?: boolean }) {
  return (
    <Markdown
      skipHtml
      disallowedElements={['img']}
      components={{
        a: ({ href, children }) =>
          !preview && href && /^https?:\/\//i.test(href) ? (
            <a href={href} target="_blank" rel="noreferrer noopener">
              {children}
            </a>
          ) : (
            <span>{children}</span>
          ),
      }}
    >
      {value}
    </Markdown>
  );
}
