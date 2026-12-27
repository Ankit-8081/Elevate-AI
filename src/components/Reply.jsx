import React from 'react';
import Markdown from 'react-markdown';
import remarkGfm from 'remark-gfm';

// Tailwind resets tags, so give the reply's markdown its styles back
const tag = (Tag, className) => ({ node: _node, ...props }) => <Tag className={className} {...props} />;
const styles = {
  p: tag('p', 'mt-2 first:mt-0 whitespace-pre-line'),
  strong: tag('strong', 'text-white font-bold'),
  ul: tag('ul', 'mt-2 list-disc pl-4'),
  ol: tag('ol', 'mt-2 list-decimal pl-4'),
  h1: tag('h1', 'mt-3 text-sm font-bold text-white'),
  h2: tag('h2', 'mt-3 text-sm font-bold text-white'),
  h3: tag('h3', 'mt-3 font-bold text-white'),
  pre: tag('pre', 'mt-2 overflow-x-auto rounded bg-black/40 p-2'),
  a: ({ node: _node, ...props }) => <a className="text-blue-400 underline" target="_blank" rel="noreferrer" {...props} />,
  table: ({ node: _node, ...props }) => <div className="mt-2 overflow-x-auto"><table className="border-collapse" {...props} /></div>,
  th: tag('th', 'border border-white/10 px-2 py-1 text-left text-white'),
  td: tag('td', 'border border-white/10 px-2 py-1 align-top'),
};

export default function Reply({ children }) {
  return <Markdown remarkPlugins={[remarkGfm]} components={styles}>{children}</Markdown>;
}
